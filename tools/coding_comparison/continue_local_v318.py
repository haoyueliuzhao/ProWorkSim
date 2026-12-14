"""Once-only handoff after the first process observed a now repaired grading failure."""

import json
import os
from pathlib import Path
import subprocess
import time
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_local_v318 as batch
import local_inference_v318 as local


def active(unit):
    return subprocess.run(["systemctl", "--user", "is-active", "-q", unit]).returncode == 0


def available():
    rows = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.free,memory.total,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    cards = []
    for row in rows.splitlines():
        i, free, total, busy = map(int, row.split(", "))
        if free >= total * 0.58 + 6144 and total >= 80000:
            cards.append((busy, -free, i))
    return [i for _, _, i in sorted(cards)]


def ready():
    if batch.PAUSE.exists() or any(active(u) for u in batch.SERVICES):
        return False
    if any((batch.GEN / g).exists() for g in ("G-K", "Q-K")):
        return False
    for group in batch.P["stages"][0]:
        for iid in batch.P["pilot"]:
            d = batch.GEN / group / iid
            if not (d / "endpoints.json").exists():
                return False
            if json.loads((d / "generation-status.json").read_bytes())["status"] != "closed":
                return False
            ends = json.loads((d / "endpoints.json").read_bytes())
            if any(type(ends[k]["resolved"]) is not bool for k in ("code", "delivery")):
                return False
    return True


def start():
    while active("proworksim-v318-local.service"):
        if batch.PAUSE.exists():
            return
        time.sleep(30)
    if not ready():
        print("Single calibration needs review or has already advanced.", flush=True)
        return
    for _ in range(60):
        if batch.PAUSE.exists():
            return
        cards = available()
        if len(cards) >= 2 and batch.capacity():
            break
        time.sleep(30)
    else:
        raise RuntimeError("Insufficient headroom")
    launched = {}
    try:
        for key, unit, gpu in zip("GQ", batch.SERVICES, cards):
            if active(unit):
                raise RuntimeError("Unexpected existing service")
            path = local.WORK / ("runtime-" + key) / "inference.sock"
            if path.is_socket():
                try:
                    local.request(key, "/v1/models")
                except ConnectionRefusedError:
                    path.unlink()
                else:
                    raise RuntimeError("Live socket")
            subprocess.run(
                [
                    "systemd-run",
                    "--user",
                    "--collect",
                    "--unit=" + unit,
                    "--working-directory=" + str(batch.ROOT),
                    "--property=MemoryMax=96G",
                    "--property=CPUQuota=1200%",
                    "--property=TasksMax=1536",
                    "--property=RuntimeMaxSec=86400",
                    "/usr/bin/python3",
                    "tools/run_offline_scorer_v096.py",
                    "tools/coding_comparison/serve_local_v318.py",
                    key,
                    str(gpu),
                ],
                check=True,
            )
            launched[unit] = batch.service_id(unit)
        for key in "GQ":
            for _ in range(120):
                if batch.PAUSE.exists():
                    return
                if not all(active(u) for u in launched):
                    raise RuntimeError("Model startup failed")
                try:
                    data = local.request(key, "/v1/models")["data"]
                    if data[0]["id"] != local.model(key):
                        raise ValueError("Unexpected local model")
                    break
                except OSError:
                    time.sleep(5)
            else:
                raise RuntimeError("Model startup timeout")
        batch.main()
    finally:
        for unit, ident in launched.items():
            if ident and active(unit) and batch.service_id(unit) == ident:
                subprocess.run(["systemctl", "--user", "stop", unit], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    start()
