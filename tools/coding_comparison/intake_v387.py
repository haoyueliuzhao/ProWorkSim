"""Freeze four new development tasks only after isolated reference/empty controls."""

import os, json, subprocess
from concurrent.futures import ThreadPoolExecutor
from intake_v376 import ART as OLD, TASKS, read, pro, fixed, CAL, sha
from quality_v381 import PICKS
from verifier_v376 import grade

ART = OLD.parent / "local-v387"
SETS = ((426, 439), (249, 186), (620, 631), (445, 25))


def intake(n):
    allrows = read(OLD / "catalog.json")["rows"]
    x = allrows[n]
    used = (
        {a["row"] for a in allrows if a["previous"]}
        | {i for c in read(OLD / "cohorts.json")["clusters"] for i in c["stages"].values()}
        | set(CAL + PICKS)
    )
    assert n not in used and not any(
        allrows[i]["issue"] == x["issue"] or allrows[i]["base"] == x["base"] for i in used
    )
    iid = x["iid"]
    folder = TASKS / iid

    def norm(i):
        return sha(
            b"\n".join(
                l
                for l in (TASKS / allrows[i]["iid"] / "solution/gold_patch.diff")
                .read_bytes()
                .splitlines()
                if not l.startswith((b"@@", b"index "))
            )
        )

    if norm(n) in {norm(i) for i in used}:
        return False
    summary = ART / f"control-{n}.json"
    if summary.exists():
        return read(summary)["ok"]
    dest = pro.LOGS / "v387" / iid
    image = pro.image(iid)
    row = dict(
        code=f"N{n}",
        actor_image=image["actor_image"],
        directory=image["directory"],
        bounded_go=True,
        hashes={
            str(f.relative_to(folder)): sha(f.read_bytes())
            for f in sorted(folder.rglob("*"))
            if f.is_file() and "solution" not in f.parts
        },
    )
    assert row["directory"] in ("/app", "/testbed")

    def check(k, patch):
        d = dest / k
        if (d / "result.json").exists():
            return read(d / "result.json")
        return grade(iid, row, patch, d)

    g = check("gold", (folder / "solution/gold_patch.diff").read_bytes())
    row.update(base_tree=g["base_tree"], actor_head=g["actor_head"])
    e = check("empty", b"") if g["resolved"] else {}
    ok = bool(
        g["resolved"]
        and e["parsed"]
        and not e["resolved"]
        and e["fail_to_pass"]["missing"]
        and e["pass_to_pass"]["total"]
        and not e["pass_to_pass"]["missing"]
    )
    fixed(summary, dict(iid=iid, idx=n, row=row, gold=g, empty=e, ok=ok))
    print(n, ok, flush=True)
    return ok


def one(options):
    for n in options:
        try:
            if intake(n):
                return n
        except subprocess.CalledProcessError as e:
            print(n, str(e.stderr)[-230:], flush=True)
    return None


if __name__ == "__main__":
    assert os.getuid()
    os.umask(0o077)
    fixed(
        ART / "intake.json",
        dict(order=list(map(list, SETS)), old=["C07", "C10", "C14", "C29"], seeds=[38701, 38702]),
    )
    with ThreadPoolExecutor(2) as ex:
        print(list(ex.map(one, SETS)))
