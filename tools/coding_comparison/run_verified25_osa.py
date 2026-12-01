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
    def __init__(self, iid, index, *, version=VERSION, method=METHOD, cap_nanoyuan=CAP):
        self.cap = cap_nanoyuan
        self.iid = iid
        self.label = f"{version}/{method}"
        self.slot = (
            f"{version}:{index}:O-DYNAMIC"
            if method == METHOD
            else f"{version}:{method}:{index}:O-DYNAMIC"
        )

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
                (self.label, self.iid),
            ).fetchone()[0]
            cash = db.execute("select coalesce(sum(amount),0) from calls").fetchone()[0]
            if used + upper > LIMIT or cash + 8000 * upper > self.cap:
                raise RuntimeError("Shared budget admission limit")
            db.execute(
                "insert into calls values(?,?,?,'pending',?,?,NULL)",
                (rid, self.label, self.iid, upper, upper * 8000),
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


def generate(
    row, *, version=VERSION, method=METHOD, execution=None, cap_nanoyuan=CAP, experiment=None
):
    import run_prompt_panel_v248_9 as panel
    from types import SimpleNamespace
    from proworksim.software_benchmark_candidates_v054 import read_episode_candidates, checked
    from proworksim.software_benchmark_snapshot_recovery_v061 import export_utf8_patch

    from verified25_osa_timing import EpisodeTiming

    first, repair = panel.first, panel.repair
    timing = EpisodeTiming()
    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": timing.actor(repair.Actor),
            "load_official_content_counter": timing.content_loader(
                first.M.load_official_content_counter
            ),
            "substrate": SimpleNamespace(
                **{
                    **vars(first.M.substrate),
                    "prepare_case": timing.wrap("workspace_prepare", repair.prepare_case),
                }
            ),
        }
    )
    meter = SharedMeter(
        row["instance_id"], row["index"], version=version, method=method, cap_nanoyuan=cap_nanoyuan
    )
    fn = repair.clone_function(
        first.generate,
        {
            **vars(first),
            "M": module,
            "patch": panel.policy,
            "slot": lambda i, a: meter.slot,
            "Execution": execution or first.Execution,
        },
    )
    if experiment is not None:
        fn.__globals__.update(
            patch=experiment.policy,
            slot=lambda i, a: experiment.meter.slot,
            PREFIX=experiment.prefix_limit,
        )
        meter = experiment.meter
    iid = row["instance_id"]
    root = RUN / "generation" / version / method / iid
    out = root / "episode"
    if not out.exists():
        try:
            fn(
                dict(index=row["index"], initial=getattr(experiment, "initial", 2)),
                "COMMON" if experiment and experiment.common else getattr(experiment, "arm", "O-DYNAMIC"),
                out,
                fresh_task=row,
                shared_meter=meter,
                paired=experiment.observer if experiment else None,
            )
        finally:
            timing.save(root / "local-timing.json")
    result = json.loads((out / "result.json").read_text())
    if experiment and experiment.common:
        return result
    if result["status"] != "closed":
        (root / "status.json").write_text(
            json.dumps(result["status"] + ": " + result.get("error", ""))
        )
        return
    pair = read_episode_candidates(json.loads((out / "candidate-lock.json").read_text()))
    baseline = json.loads((out / "actor/initial-tree.json").read_text())
    for endpoint, label in (
        ("terminal_code", method),
        ("last_legal_delivery", method + "-delivery"),
    ):
        folder = RUN / "generation" / version / label / iid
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
    from verified25_osa_queue import HANDOFF, run_queue

    if len(sys.argv) == 2 and sys.argv[1].isdigit():
        index = int(sys.argv[1])
        if HANDOFF.exists() and index in json.loads(HANDOFF.read_text())["indices"]:
            # The original live coordinator skips its synchronous score on a nonzero exit.
            sys.exit(75)
        generate(rows[index])
    elif len(sys.argv) == 3 and sys.argv[1] == "--assigned":
        index = int(sys.argv[2])
        if index not in json.loads(HANDOFF.read_text())["indices"]:
            raise ValueError("Task is outside the upgraded queue")
        generate(rows[index])
    elif len(sys.argv) == 1:
        run_queue(rows)
    else:
        sys.exit("Unexpected queue arguments")
