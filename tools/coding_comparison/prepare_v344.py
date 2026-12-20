"""Freeze the public task order before running isolated scoring controls."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "tools"), str(ROOT / "src")]
from prepare_v339 import RUN
from proworksim_coding.actor import public_task, DOCKER

ART = ROOT / "artifacts/local-v344"
PANEL = ART / "panel.json"
LABEL = "local-v344-controls"
PRIMARY = [1068, 1032, 1092, 1596, 3420, 1044, 0, 1440]
RESERVE = [1080, 2508, 1308, 3012]


def panel():
    used = {p.name for p in (RUN / "generation").glob("*/*/*")}
    used.update(p.stem for p in (ROOT / "artifacts").glob("*/inputs/*.json"))
    used.update(p.name for p in (ROOT / "runs").glob("local-v*/generation/*/*"))
    rows = []
    for n in PRIMARY + RESERVE:
        f = ROOT / f"runs/software-benchmark-v064/full-verified-r1/configs/{n}.json"
        c = json.loads(f.read_bytes())
        t = c["public_task"]
        iid = t["instance_id"]
        spec = c["scorer_request_base"]
        m = json.loads(Path(spec["baseline_mapping"]["path"]).read_bytes())
        assert (
            iid not in used
            and m["actor_tree_equals_official_tree"]
            and m["dataset_base"] == t["base_commit"]
        )
        assert not c["hidden_material_in_actor_payload"]
        # All public text stays available. Paragraph IDs are references, not inferred requirements.
        lines = t["problem_statement"].splitlines()
        parts = [lines[0].strip()]
        for line in lines[1:]:
            s = line.strip()
            if (
                30 <= len(s) <= 400
                and not s.startswith(("#", "http", "- ", "File ", "Traceback"))
                and any(ch.isalpha() for ch in s)
            ):
                parts.append(s)
            if len(parts) >= 5:
                break
        rows.append(
            dict(
                instance_id=iid,
                public_index=n,
                actor_image=m["actor_image_id"],
                actor_head=m["actor_head"],
                base_tree=m["actor_tree"],
                image_name=spec["image"]["image_id"],
                configuration=dict(path=str(f), sha256=hashlib.sha256(f.read_bytes()).hexdigest()),
                requirements=[
                    dict(id=f"R{i}", exact_public_quote=text) for i, text in enumerate(parts, 1)
                ],
            )
        )
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as out:
        print(
            json.dumps(dict(rows=rows, primary=len(PRIMARY)), indent=2, ensure_ascii=False),
            file=out,
        )
    for r in rows:
        assert public_task(PANEL, r["instance_id"])["public_tests"]
        print(r["instance_id"], r["requirements"][0]["exact_public_quote"][:65])


def tree(row):
    # Read only the top-level tracked repository paths. Never inspect the grader image.
    cmd = [
        *DOCKER,
        "run",
        "--rm",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--cpus=1",
        "--memory=2g",
        "--pids-limit=64",
        "--pull=never",
        "--read-only",
        "-w",
        "/testbed",
        "--entrypoint",
        "git",
        row["actor_image"],
        "ls-tree",
        "--name-only",
        row["actor_head"],
    ]
    return subprocess.check_output(cmd, text=True, timeout=60).splitlines()[:70]


def controls():
    from run_offline_scorer_v096 import launch_spec

    logs = RUN / "generation" / LABEL
    logs.mkdir(exist_ok=True)
    cfg = json.loads(PANEL.read_bytes())

    def one(item):
        row, k = item
        iid = row["instance_id"]
        try:
            if k == "repo":
                return tree(row)
            result = RUN / "scores" / LABEL / k / iid / "score.json"
            if not result.exists():
                cmd, env = launch_spec([str(HERE), "grade", iid, k])
                with (logs / (k + "-" + iid + ".log")).open("ab") as out:
                    subprocess.run(cmd, cwd=ROOT, env=env, stdout=out, stderr=out, check=True)
            return json.loads(result.read_bytes())["resolved"]
        except Exception as exc:
            print(iid, k, str(exc)[:120], flush=True)
            return None

    done = []
    cursor = 0
    while cursor < len(cfg["rows"]):
        need = 8 - sum(x["ok"] for x in done)
        if not need:
            break
        batch = cfg["rows"][cursor : cursor + need]
        cursor += len(batch)
        with ThreadPoolExecutor(5) as pool:
            tasks = [
                {k: pool.submit(one, (r, k)) for k in ("repo", "empty", "gold")} for r in batch
            ]
            for row, task in zip(batch, tasks):
                rec = {k: f.result() for k, f in task.items()}
                rec.update(
                    instance_id=row["instance_id"],
                    ok=bool(rec["repo"]) and rec["empty"] is False and rec["gold"] is True,
                )
                done.append(rec)
                print(rec["instance_id"], rec["ok"], flush=True)
                (ART / "controls.json").write_text(json.dumps(done, indent=2) + "\n")
    assert sum(x["ok"] for x in done) == 8


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "panel":
        panel()
    elif op == "controls":
        controls()
    elif op == "grade":
        from prepare_v335 import install_scorer

        iid, k = args
        assert iid in [x["instance_id"] for x in json.loads(PANEL.read_bytes())["rows"]] and k in (
            "gold",
            "empty",
        )
        install_scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
