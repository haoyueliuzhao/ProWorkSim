"""Choose tasks by public issue only. No previous model trace is loaded."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import hashlib
import subprocess
import sys
import os

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "tools")]
ART = ROOT / "artifacts/local-v339"
PANEL = ART / "panel.json"
LABEL = "local-v339-controls"
RUN = ROOT / "runs/coding-baselines-25-20261130"
SPECS = [
    (708, "django__django-11848", "single function", "Recipients of a timestamp"),
    (2412, "django__django-11400", "multiple entry points", "doesn't fall back"),
    (168, "sphinx-doc__sphinx-9602", "module interaction", "When a value"),
    (48, "matplotlib__matplotlib-26113", "boundary and regression", "Different behavior"),
    (156, "sympy__sympy-18763", "alternative investigations", "3*Subs"),
    (1656, "scikit-learn__scikit-learn-14141", "low coordination candidate", "joblib should"),
]


def make_panel():
    used = {p.name for p in (RUN / "generation").glob("*/*/*")}
    used.update(p.stem for p in (ROOT / "artifacts").glob("*/inputs/*.json"))
    rows = []
    for idx, iid, kind, quote in SPECS:
        f = ROOT / f"runs/software-benchmark-v064/full-verified-r1/configs/{idx}.json"
        cfg = json.loads(f.read_bytes())
        task = cfg["public_task"]
        m = json.loads(Path(cfg["scorer_request_base"]["baseline_mapping"]["path"]).read_bytes())
        assert (
            iid == task["instance_id"]
            and iid not in used
            and m["actor_tree_equals_official_tree"]
            and m["dataset_base"] == task["base_commit"]
        )
        assert cfg["public_test_entry"]["admitted"] and not cfg["hidden_material_in_actor_payload"]
        lines = task["problem_statement"].splitlines()
        rows.append(
            dict(
                instance_id=iid,
                stratum=kind,
                actor_image=m["actor_image_id"],
                actor_head=m["actor_head"],
                base_tree=m["actor_tree"],
                image_name=cfg["scorer_request_base"]["image"]["image_id"],
                configuration=dict(path=str(f), sha256=hashlib.sha256(f.read_bytes()).hexdigest()),
                requirements=[
                    dict(id="R1", exact_public_quote=lines[0].strip()),
                    dict(
                        id="R2",
                        exact_public_quote=next(
                            line.strip() for line in lines[1:] if quote in line
                        ),
                    ),
                ],
            )
        )
    with PANEL.open("x") as out:
        print(
            json.dumps(
                dict(rows=rows, diagnostic_K0=[rows[i]["instance_id"] for i in (1, 2, 3, 5)]),
                indent=2,
                ensure_ascii=False,
            ),
            file=out,
        )


def controls():
    from run_offline_scorer_v096 import launch_spec

    logs = RUN / "generation" / LABEL
    logs.mkdir(exist_ok=True)

    def one(job):
        iid, arm = job
        result = RUN / "scores" / LABEL / arm / iid / "score.json"
        if not result.exists():
            cmd, env = launch_spec([str(HERE), "grade", iid, arm])
            with (logs / f"{arm}-{iid}.log").open("ab") as output:
                subprocess.run(cmd, cwd=ROOT, env=env, stdout=output, stderr=output)
        obj = dict(
            task=iid,
            control=arm,
            result=json.loads(result.read_bytes()) if result.exists() else None,
        )
        print(iid, arm, (obj["result"] or {}).get("resolved"), flush=True)
        return obj

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, [(iid, a) for _, iid, _, _ in SPECS for a in ("gold", "empty")]))
    (ART / "controls.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "panel":
        make_panel()
    if sys.argv[1] == "controls":
        controls()
    if sys.argv[1] == "grade":
        from prepare_v335 import install_scorer

        iid, arm = sys.argv[2:]
        assert iid in [s[1] for s in SPECS] and arm in ("gold", "empty")
        install_scorer().score(iid, arm, LABEL, LABEL, frozen_panel=PANEL)
