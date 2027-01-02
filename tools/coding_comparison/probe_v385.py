"""Reproduce old import failures using only initial and candidate trees."""

from native_v385 import RUN, ART, read, pro, fixed
from proworksim_coding.import_probe import module_names, probe, compare
from concurrent.futures import ThreadPoolExecutor
import subprocess

OUT = ART.parent / "local-v385r"


def affected():
    result = {}
    plan = read(ART / "pilot.json")
    for iid, arm in plan["jobs"]:
        d = RUN / "generation" / arm / iid
        t = read(d / "terminal.json")
        score = read(RUN / "scores" / arm / iid / "score.json")
        if score["parsed"] and t["finished"]:
            continue
        row = plan["pro"][iid]
        result[row["code"] + "-" + arm.split("-")[0]] = (iid, arm, d, t, row)
    assert len(result) == 6
    return result


def run(key):
    iid, arm, d, t, row = affected()[key]
    patch = read(d / "prediction.json")["model_patch"].encode()
    task = pro.public(iid, row)
    modules = module_names(l[6:] for l in patch.decode().splitlines() if l.startswith("+++ b/"))
    if not modules:
        return
    old = probe(task, task["base_tree"], b"", modules)
    new = probe(task, t["tree"], patch, modules)
    print(key, old, new, compare(old, new), flush=True)
    return dict(base=old, candidate=new, checks=compare(old, new))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as w:
        keys = list(affected())
        try:
            results = dict(zip(keys, w.map(run, keys), strict=True))
        except subprocess.CalledProcessError as exc:
            print(exc.stderr[-460:])
            raise
    fixed(OUT / "combined-probe.json", results)
