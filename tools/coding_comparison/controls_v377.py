"""Run only pre-generation controls for disjoint Pro V2 transfer tasks."""

import sys, os, time, shutil
from concurrent.futures import ThreadPoolExecutor
from freeze_v376 import ART, RAW, control, read, pro
from intake_v376 import gate
from verifier_v376 import bounded


def run(i):
    iid = RAW[i]["instance_id"]
    go = RAW[i]["repo_language"] == "go"
    f = ART / ("go" if go else "controls") / (iid + ".json")
    for attempt in range(3):
        if shutil.disk_usage(pro.base.DATA).free < 150 * 1024**3:
            print("reserve", i, flush=True)
            return False
        try:
            if f.exists() and "error" in read(f):
                log = pro.LOGS / "v377" / "technical"
                log.mkdir(exist_ok=True, parents=True)
                f.rename(log / (str(i) + "-" + str(time.time_ns()) + ".json"))
            if not f.exists():
                if go:
                    bounded(i)
                else:
                    gate(i, "G2-" + str(attempt))
            if "error" not in read(f):
                x = control(i)
                print("result", i, x["ok"], x.get("gold"), x.get("empty"), flush=True)
                return x["ok"]
        except Exception as exc:
            print("exception", i, type(exc).__name__, str(exc)[:180], flush=True)
        time.sleep(8)
    return False


if __name__ == "__main__":
    os.umask(0o077)
    clusters = read(ART / "cohorts.json")["clusters"]
    rows = read(ART / "catalog.json")["rows"]
    names = [int(x) for x in sys.argv[1:]] or [c["stages"]["G2"] for c in clusters]
    reserved = {n for c in clusters for k, n in c["stages"].items() if k != "G2"}
    assert all(not rows[i]["previous"] and i not in reserved for i in names)
    with ThreadPoolExecutor(5) as executor:
        print("qualified", sum(executor.map(run, names)), len(names))
