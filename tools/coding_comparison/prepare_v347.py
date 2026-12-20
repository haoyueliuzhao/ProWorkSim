"""Freeze ten new Verified issues before any controls. Worktree code, runtime assets in cwd."""

# ruff: noqa: E402 -- trusted scorer uses the isolated launcher's -P.
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import subprocess
import hashlib

HERE = Path(__file__).resolve()
CODE = HERE.parents[2]
DATA = Path.cwd()
sys.path[:0] = [str(HERE.parent), str(CODE / "src"), str(DATA / "tools")]
from run_offline_scorer_v096 import launch_spec
from prepare_v344 import tree
from proworksim_coding.actor import public_task

ART = CODE / "artifacts/local-v347"
PANEL = ART / "panel.json"
RUN = DATA / "runs/coding-baselines-25-20261130"
LABEL = "local-v347-controls"
PRIMARY = {
    3012: "parallel consistency",
    132: "cache invalidation",
    4236: "version comparison",
    4164: "renderer handoff",
    828: "numeric backend compatibility",
    216: "template filter extension",
    180: "documentation visibility",
    2844: "plotting regression",
    552: "equality across types",
    5280: "parser flag propagation",
}
RESERVE = {
    60: "documentation formatting",
    288: "type compatibility",
    768: "input type handling",
    4500: "dimension consistency",
    192: "document references",
    336: "factorization regression",
}


# Zero-based public line references. Preserve the full unmodified issue for every arm.
ANCHORS = {
    3012: (13, 39, 59, 72),
    132: (3, 5, 6),
    4236: (3, 14, 32),
    4164: (31, 34, 45),
    828: (3, 8, 11, 15),
    216: (3, 4, 5),
    180: (8, 16, 19),
    2844: (5, 16, 17),
    552: (3, 7, 9, 20),
    5280: (3, 5, 8, 10),
}


def data_row(n, stratum):
    f = DATA / f"runs/software-benchmark-v064/full-verified-r1/configs/{n}.json"
    raw = f.read_bytes()
    c = json.loads(raw)
    t = c["public_task"]
    spec = c["scorer_request_base"]
    m = json.loads(Path(spec["baseline_mapping"]["path"]).read_bytes())
    if (
        not m["actor_tree_equals_official_tree"]
        or m["dataset_base"] != t["base_commit"]
        or c["hidden_material_in_actor_payload"]
    ):
        raise ValueError("actor mapping mismatch")
    lines = t["problem_statement"].splitlines()
    parts = [lines[k].strip() for k in (0, *ANCHORS.get(n, ()))]
    assert all(parts)
    return dict(
        instance_id=t["instance_id"],
        public_index=n,
        stratum=stratum,
        actor_image=m["actor_image_id"],
        actor_head=m["actor_head"],
        base_tree=m["actor_tree"],
        image_name=spec["image"]["image_id"],
        configuration=dict(path=str(f), sha256=hashlib.sha256(raw).hexdigest()),
        requirements=[dict(id=f"R{i}", exact_public_quote=text) for i, text in enumerate(parts, 1)],
    )


def panel():
    used = {p.name for p in (RUN / "generation").glob("*/*/*")}
    used.update(p.stem for p in (DATA / "artifacts").glob("*/inputs/*.json"))
    used.update(p.name for p in (DATA / "runs").glob("local-v*/generation/*/*"))
    rows = [data_row(n, s) for n, s in (PRIMARY | RESERVE).items()]
    ids = [r["instance_id"] for r in rows]
    if set(ids) & used or len(set(ids)) != len(rows):
        raise ValueError(set(ids) & used)
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as out:
        print(
            json.dumps(
                dict(
                    rows=rows,
                    primary=10,
                    repositories=5,
                    selection="Public issue only; same exclusion sources as v344. Replace failed controls within repository first, then in reserve order without reducing coverage.",
                ),
                indent=2,
                ensure_ascii=False,
            ),
            file=out,
        )
    for i in ids:
        assert public_task(PANEL, i)["public_tests"]
    print(ids)


def scorer():
    from prepare_v335 import install_scorer

    sc = install_scorer()
    sc.ROOT = DATA
    sc.RUN = RUN
    return sc


def controls(primary=10):
    rows = json.loads(PANEL.read_bytes())["rows"]
    logs = RUN / "generation" / LABEL
    logs.mkdir(exist_ok=True)

    def one(r, k):
        iid = r["instance_id"]
        if k == "repo":
            return tree(r)
        result = RUN / "scores" / LABEL / k / iid / "score.json"
        if not result.exists():
            cmd, env = launch_spec([str(HERE), "grade", iid, k])
            with (logs / (k + "-" + iid + ".log")).open("ab") as f:
                subprocess.run(cmd, cwd=DATA, env=env, stdout=f, stderr=f, check=True, timeout=2000)
        return json.loads(result.read_bytes())["resolved"]

    def repo(row):
        return row["instance_id"].split("__")[0]

    batch = rows[:primary]
    reserves = rows[primary:]
    done = []
    while batch:
        with ThreadPoolExecutor(6) as pool:
            jobs = [{k: pool.submit(one, r, k) for k in ("repo", "gold", "empty")} for r in batch]
            for r, job in zip(batch, jobs):
                rec = {"instance_id": r["instance_id"]}
                for k, j in job.items():
                    try:
                        rec[k] = j.result()
                    except Exception as exc:
                        rec[k] = None
                        print(rec["instance_id"], k, str(exc)[:250], flush=True)
                rec["ok"] = bool(rec["repo"]) and rec["gold"] is True and rec["empty"] is False
                done.append(rec)
                print(rec["instance_id"], rec["ok"], flush=True)
                tmp = ART / "controls.tmp"
                tmp.write_text(json.dumps(done, indent=2) + "\n")
                tmp.replace(ART / "controls.json")
                if not rec["repo"] or rec["gold"] is None or rec["empty"] is None:
                    raise RuntimeError("inconclusive control; check logs before substitution")
        failed = [x for x in done[-len(batch) :] if not x["ok"]]
        batch = []
        for x in failed:
            if not reserves:
                raise ValueError("reserve exhausted")
            same = next((r for r in reserves if repo(r) == repo(x)), None)
            if not same and not any(v["ok"] and repo(v) == repo(x) for v in done):
                raise ValueError(f"cannot replace {repo(x)} with another fresh issue")
            r = same or reserves[0]
            reserves.remove(r)
            batch.append(r)
    assert len([v for v in done if v["ok"]]) == primary


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "panel":
        panel()
    elif op == "controls":
        controls()
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in [
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        ]
        scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
