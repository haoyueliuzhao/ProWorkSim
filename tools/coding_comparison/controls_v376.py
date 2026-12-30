"""Bounded controls. Each task has its own result. Never start any model from this process."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys, os, shutil, time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from intake_v376 import RAW, ART, gate, pro, read


def one(i):
    dest = ART / "controls" / (RAW[i]["instance_id"] + ".json")
    for attempt in range(3):
        if shutil.disk_usage(pro.base.DATA).free < 150 * 1024**3:
            print("disk reserve", i, flush=True)
            return False
        if dest.exists():
            old = read(dest)
            if "error" not in old:
                return old["ok"]
            diag = ART / "technical"
            diag.mkdir(exist_ok=True)
            dest.rename(diag / f"{i}-{time.time_ns()}.json")
            time.sleep(7)
        result = gate(i, "G1-" + str(attempt))
        if not result.get("error"):
            return result["ok"]
    return False


if __name__ == "__main__":
    os.umask(0o077)
    names = [c["stages"]["G1"] for c in read(ART / "allocation.json")["clusters"]]
    if sys.argv[1:]:
        names = list(map(int, sys.argv[1:]))
        assert all(
            n in [x["row"] for x in read(ART / "catalog.json")["rows"] if not x["previous"]]
            for n in names
        )
    with ThreadPoolExecutor(4) as pool:
        print("ready", sum(pool.map(one, names)), len(names), flush=True)
