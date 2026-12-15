"""Sample test CPU and return each v324 GPU as its last assigned team finishes."""

import json
import subprocess
import time
from pathlib import Path

import monitor_local_v323 as cpu

ROOT = Path(__file__).resolve().parents[2]
WORK = cpu.ROOT.with_name("v324")
GEN = WORK / "generation"


def service_id(name):
    return subprocess.check_output(
        ["systemctl", "--user", "show", "-p", "InvocationID", "--value", name], text=True
    ).strip()


def main():
    plan = json.loads((ROOT / "artifacts/local-v324/protocol.json").read_bytes())
    assert plan["version"] == "osa-local-v324" and GEN.is_dir()
    cpu.GEN = GEN
    units = {}
    for idx in range(plan["replicas_per_model"]):
        unit = f"proworksim-v324-q{idx}.service"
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
