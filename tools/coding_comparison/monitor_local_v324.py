"""Sample test CPU and return each v324 GPU as its last assigned team finishes."""

import json
import subprocess
import sys
import time
from pathlib import Path

import monitor_local_v323 as cpu
import peer_trial_v326 as repeat

ROOT = Path(__file__).resolve().parents[2]

VERSION = (
    sys.argv[1]
    if sys.argv[1:] in (["v326"], [repeat.VERSION], ["v327"], ["v328"], ["v328r2"], ["v330"], ["v330r2"], ["v331"], ["v333"], ["v333r1"], ["v333r3"], ["v333r4"], ["v333r5"])
    else "v324"
)
WORK = repeat.folder(VERSION) if VERSION in repeat.FRACTIONS else cpu.ROOT.with_name(VERSION)
GEN = WORK / "generation"


def service_id(name):
    return subprocess.check_output(
        ["systemctl", "--user", "show", "-p", "InvocationID", "--value", name], text=True
    ).strip()


def main():
    plan = json.loads((ROOT / f"artifacts/local-{VERSION}/protocol.json").read_bytes())
    assert plan["version"] == f"osa-local-{VERSION}" and GEN.is_dir()
    cpu.GEN = GEN
    units = {}
    for idx in range(plan["replicas_per_model"]):
        unit = f"proworksim-{VERSION}-q{repeat.physical_slot(VERSION, idx)}.service"
        paths = [
            GEN / arm / task / "generation-status.json"
            for task in plan["pilot"]
            if plan["task_replica"][task] == idx
            for arm in plan["routes"]
        ]
        identity = service_id(unit)
        if paths and identity:
            units[unit] = (identity, paths)
    with (WORK / "test-cpu-samples.jsonl").open("a") as output:
        while units and not (GEN / "summary.json").exists():
            for record in cpu.probe():
                output.write(json.dumps(record) + "\n")
            output.flush()
            for unit, (identity, paths) in list(units.items()):
                if all(p.is_file() for p in paths):
                    if service_id(unit) == identity:
                        print(time.time(), "Generation finished for", unit, flush=True)
                        subprocess.run(
                            ["systemctl", "--user", "stop", "--no-block", unit], check=True
                        )
                    del units[unit]
            time.sleep(3)


if __name__ == "__main__":
    main()
