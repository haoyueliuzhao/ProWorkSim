"""Chronological verified split. Historical exclusion and identity checks happen before controls."""

import hashlib
import json
import os
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
import subprocess

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v358 import base, scorer  # noqa: E402
from run_offline_scorer_v096 import launch_spec  # noqa: E402

ART = base.CODE / "artifacts/local-v371"
LABEL = "local-v371-controls"
PANEL = ART / "panel.json"


def read(p):
    return json.loads(p.read_bytes())


def select():
    import design_v355 as d

    d.ROOT, d.RUN = base.DATA, base.DATA / "runs"
    parent = read(ART.parent / "local-v355-design/panel.json")
    prior = set(parent["historical"]) | {x["instance_id"] for x in parent["development"]}
    for p in ART.parent.glob("local-v*/panel.json"):
        if p == PANEL:
            continue
        obj = read(p)
        if isinstance(obj, dict):
            prior.update(
                x["instance_id"]
                for x in obj.get("rows", [])
                if isinstance(x, dict) and "instance_id" in x
            )
    unused, ids = d.selection(prior, return_unused=True)
    held = {
        x["instance_id"]
        for x in read(ART.parent / "local-v368/confirmation-remaining.json")["remaining"]
    }

    # Never export patch content or use outcomes. Reject exact issue and normalized patch repeats.
    def digest(s):
        return hashlib.sha256(s.encode()).hexdigest()

    def signatures(x):
        patch = "\n".join(
            line for line in x["patch"].splitlines() if not line.startswith(("index ", "@@ "))
        )
        return digest(" ".join(x["problem_statement"].split())), digest(patch)

    fp = {
        x["instance_id"]: signatures(x)
        for x in read(
            base.DATA / "artifacts/software-benchmark-v054/source/trusted-evaluation.json"
        )
    }
    fresh = set().union(*unused.values())
    seen = {v for k, row in fp.items() if k not in fresh for v in row}
    candidates = []
    no = []
    for iid in sorted(fresh, key=lambda i: (i not in held, digest("v371/" + i))):
        if seen.intersection(fp[iid]):
            no.append(iid)
            continue
        seen.update(fp[iid])
        candidates.append(iid)
    reserved = [i for i in candidates if i in held]
    print(len(candidates), "eligible", len(reserved), "reserved", no, flush=True)
    assert len(reserved) >= 30 and len(candidates) >= 150
    ordered = sorted(
        reserved,
        key=lambda i: (not i.startswith("django"), i.startswith("sphinx"), digest("final/" + i)),
    )
    g5 = ordered[:29] + [ordered[-1]]
    development = [i for i in candidates if i not in g5]
    groups = {f"G{k + 1}": development[k:120:4] for k in range(4)}
    groups["G5"] = g5
    spare = development[120:]
    assert len(set(sum(groups.values(), []))) == 150
    rows = []
    for group, names in [*groups.items(), ("spare", spare)]:
        for iid in names:
            n = ids[iid]
            base.ANCHORS[n] = ()
            row = base.data_row(n, group)
            lines = read(Path(row["configuration"]["path"]))["public_task"][
                "problem_statement"
            ].splitlines()
            quotes = [
                line.strip()
                for line in lines
                if line.strip()
                and len(line.strip()) <= 400
                and not line.startswith((" ", "\t", "```"))
            ][:3]
            if quotes:
                row["requirements"] = [
                    dict(id=f"R{j + 1}", exact_public_quote=t) for j, t in enumerate(quotes)
                ]
            rows.append(row)
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as f:
        json.dump(
            dict(
                groups=groups, spare=spare, retired=sorted(held - set(g5)), excluded=no, rows=rows
            ),
            f,
            ensure_ascii=False,
            indent=2,
        )
    for row in rows:
        assert base.public_task(PANEL, row["instance_id"])["public_tests"]
    for k, v in groups.items():
        print(k, {r: sum(i.startswith(r) for i in v) for r in unused})


def controls(names):
    data = read(PANEL)
    selected = [row for row in data["rows"] if row["instance_id"] in names]
    assert len(selected) == len(names)
    logs = base.RUN / "generation" / LABEL
    logs.mkdir(exist_ok=True)

    def one(row, kind):
        iid = row["instance_id"]
        if kind == "repo":
            return bool(base.tree(row))
        p = base.RUN / "scores" / LABEL / kind / iid / "score.json"
        if not p.exists():
            cmd, env = launch_spec([str(HERE), "grade", iid, kind])
            with (logs / (iid + "-" + kind + ".log")).open("ab") as f:
                subprocess.run(
                    cmd, cwd=base.DATA, env=env, stdout=f, stderr=f, check=True, timeout=1800
                )
        return read(p)["resolved"]

    def check(row):
        x = {"instance_id": row["instance_id"]}
        for kind in ("repo", "gold", "empty"):
            try:
                x[kind] = one(row, kind)
            except Exception as ex:
                x[kind] = None
                print(row["instance_id"], kind, str(ex)[:130], flush=True)
        x["ok"] = x["repo"] and x["gold"] is True and x["empty"] is False
        return x

    path = ART / "controls.json"
    out = read(path) if path.exists() else {}
    with ThreadPoolExecutor(8) as pool:
        for f in as_completed(
            [pool.submit(check, r) for r in selected if r["instance_id"] not in out]
        ):
            x = f.result()
            print(x, flush=True)
            out[x["instance_id"]] = x
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(out, sort_keys=True, indent=2) + "\n")
            tmp.replace(path)


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "select":
        select()
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in {x["instance_id"] for x in read(PANEL)["rows"]}
        scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
    elif op == "controls":
        d = read(PANEL)
        controls(sum([d["groups"][k] if k in ("G1", "G2") else [k] for k in args], []))
