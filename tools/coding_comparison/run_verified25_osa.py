"""Run P2.2 dynamic OSA from the original public issue and lock both endpoints."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from verified25_provider import CAP, LIMIT, ROOT, RUN

PLAN = ROOT / "artifacts/coding-baselines-25-20261130/osa-retest.json"
METHOD = "OSA-P2.2"
VERSION = "r3"


class SharedMeter:
    def __init__(self, iid, index):
        self.iid = iid
        self.slot = f"r3:{index}:O-DYNAMIC"

    def admit(self, slot, limit):
        if slot != self.slot or limit != LIMIT:
            raise ValueError("Wrong OSA task or token ceiling")

    def close(self, slot):
        if slot != self.slot:
            raise ValueError("Wrong OSA slot")

    def reserve(self, slot, rid, upper):
        self.admit(slot, LIMIT)
        with sqlite3.connect(RUN / "cash.sqlite", timeout=60) as db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute(
                "select coalesce(sum(tokens),0) from calls where method=? and task=?",
                (f"r3/{METHOD}", self.iid),
            ).fetchone()[0]
            cash = db.execute("select coalesce(sum(amount),0) from calls").fetchone()[0]
            if used + upper > LIMIT or cash + 8000 * upper > CAP:
                raise RuntimeError("Shared budget admission limit")
            db.execute(
                "insert into calls values(?,?,?,'pending',?,?,NULL)",
                (rid, f"r3/{METHOD}", self.iid, upper, upper * 8000),
            )

    def settle(self, rid, body):
        from proworksim.software_benchmark_deepseek_contract_v105 import normalize_usage

        usage = normalize_usage(body)
        with sqlite3.connect(RUN / "cash.sqlite", timeout=60) as db:
            cursor = db.execute(
                "update calls set status='settled',tokens=?,amount=?,usage=? where id=? and status='pending'",
                (
                    usage["total_tokens"],
                    usage["peak_cost_nanoyuan"],
                    json.dumps(body["usage"]),
                    rid,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Unknown or already settled reservation")
        return usage

    def http_error(self, rid):
        with sqlite3.connect(RUN / "cash.sqlite", timeout=60) as db:
            db.execute(
                "update calls set status='http_error',tokens=0,amount=0 where id=? and status='pending'",
                (rid,),
            )


def generate(row):
    import run_prompt_panel_v248_9 as panel
    from types import SimpleNamespace
    from proworksim.software_benchmark_candidates_v054 import read_episode_candidates, checked
    from proworksim.software_benchmark_snapshot_recovery_v061 import export_utf8_patch

    first, repair = panel.first, panel.repair
    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": repair.Actor,
            "substrate": SimpleNamespace(
                **{**vars(first.M.substrate), "prepare_case": repair.prepare_case}
            ),
        }
    )
    fn = repair.clone_function(
        first.generate,
        {**vars(first), "M": module, "patch": panel.policy, "slot": lambda i, a: f"r3:{i}:{a}"},
    )
    iid = row["instance_id"]
    root = RUN / "generation" / VERSION / METHOD / iid
    out = root / "episode"
    if not out.exists():
        fn(
            dict(index=row["index"], initial=2),
            "O-DYNAMIC",
            out,
            fresh_task=row,
            shared_meter=SharedMeter(iid, row["index"]),
        )
    result = json.loads((out / "result.json").read_text())
    if result["status"] != "closed":
        (root / "status.json").write_text(
            json.dumps(result["status"] + ": " + result.get("error", ""))
        )
        return
    pair = read_episode_candidates(json.loads((out / "candidate-lock.json").read_text()))
    baseline = json.loads((out / "actor/initial-tree.json").read_text())
    for endpoint, label in (
        ("terminal_code", METHOD),
        ("last_legal_delivery", METHOD + "-delivery"),
    ):
        folder = RUN / "generation" / VERSION / label / iid
        folder.mkdir(parents=True, exist_ok=True)
        patch = ""
        if pair[endpoint] is None and endpoint == "terminal_code":
            raise ValueError("Missing terminal code lock")
        if pair[endpoint] is not None:
            with TemporaryDirectory(dir=folder) as tmp:
                path = Path(tmp) / "locked.patch"
                receipt = export_utf8_patch(
                    baseline, pair[endpoint], path, policy=baseline["file_policy"]
                )
                if (
                    receipt["candidate_tree_sha256"]
                    != json.loads(checked(pair["lock"][endpoint]).read_text())["tree_sha256"]
                ):
                    raise ValueError("Candidate identity mismatch")
                patch = path.read_bytes().decode("utf-8")
                path.replace(folder / "locked.patch")
        (folder / "prediction.json").write_text(
            json.dumps(dict(instance_id=iid, model_name_or_path=label, model_patch=patch))
        )
        (folder / "status.json").write_text(
            json.dumps("candidate_locked" if pair[endpoint] else "no_legal_delivery")
        )


if __name__ == "__main__":
    rows = json.loads(PLAN.read_text())["rows"]
    if len(sys.argv) == 2:
        generate(rows[int(sys.argv[1])])
    else:
        from concurrent.futures import ThreadPoolExecutor
        import subprocess
        from run_verified25_retest import score

        def run(row):
            iid = row["instance_id"]
            base = RUN / "generation" / VERSION / METHOD / iid
            base.mkdir(parents=True, exist_ok=True)
            with (base / "launcher.log").open("ab") as stream:
                subprocess.run(
                    [
                        ROOT / ".venv/bin/python",
                        ROOT / "tools/run_offline_scorer_v096.py",
                        __file__,
                        str(row["index"]),
                    ],
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    check=True,
                )
            for label in (METHOD, METHOD + "-delivery"):
                score(RUN / "generation" / VERSION / label / iid / "prediction.json")

        def isolated(row):
            try:
                run(row)
            except Exception as exc:
                print(row["instance_id"], repr(exc), flush=True)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(isolated, rows))
