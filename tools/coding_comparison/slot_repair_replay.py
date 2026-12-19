"""One independent user-owned Qwen replica. The concurrent eight-task queue is read-only."""
# ruff: noqa: E402 -- private Python starts with -I, so bootstrap the project imports.

import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import queue_local_v326 as queue
import peer_trial_v326 as profile

VERSION = "v333r5-replay"
WORK = Path("/data1/proworksim-zhuxinrui/local318") / ("local-" + VERSION)
UNIT = "proworksim-" + VERSION + "-q0.service"
PARENT = queue.ROOT / "runs/local-v333r5"
LOG = WORK / "runtime-Q-0/service.log"


def start():
    assert os.getuid() != 0
    WORK.mkdir(mode=0o700, exist_ok=True)
    if any(WORK.iterdir()):
        raise RuntimeError("Replay directory already in use")
    queue.WORK = WORK
    queue.VERSION = "v333r5"
    assigned = {
        int(json.loads(p.read_bytes())["gpu"]) for p in PARENT.glob("runtime-Q-*/launch.json")
    }
    parent = json.loads((queue.ROOT / "artifacts/local-v333r5/protocol.json").read_bytes())
    if len(parent["physical_slots"]) > 3:
        raise ValueError("No remaining replica slot")
    fresh = [i for i in queue.sample(True) if i not in assigned]
    if not fresh or not queue.host_ok(4):
        raise RuntimeError("Capacity unavailable")
    uid = queue.unit_start(UNIT, [*queue.LAUNCH, str(HERE), "serve", str(fresh[0])], 600, 48, 3600)
    (WORK / "service.json").write_text(
        json.dumps(dict(unit=UNIT, identity=uid, card=fresh[0], start=time.time()))
    )
    print(uid, fresh[0], flush=True)


def stop():
    data = json.loads((WORK / "service.json").read_bytes())
    if data["unit"] != UNIT or not data["identity"] or queue.invocation(UNIT) != data["identity"]:
        raise RuntimeError("Not this replica")
    subprocess.run(["systemctl", "--user", "stop", UNIT], check=True)
    print("Released", data["card"])


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["start"]:
        start()
    elif sys.argv[1:] == ["stop"]:
        stop()
    elif sys.argv[1] == "serve":
        import serve_local_v318

        profile.FRACTIONS[VERSION] = profile.FRACTIONS["v333r5"]
        profile.WORK = WORK
        assert profile.folder(VERSION) == WORK
        serve_local_v318.main("Q", sys.argv[2], VERSION, "0", "shared")
    else:
        raise SystemExit("start or stop")
