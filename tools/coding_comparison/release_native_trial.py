"""Release replicas as soon as all their assigned generators exit. Grades use only CPU."""

import json
import os
import subprocess
import time
from launch_native_trial import WORK, ART, host, log


def rows(p):
    return [
        json.loads(line)
        for line in p.read_bytes().splitlines(keepends=True)
        if line.endswith(b"\n")
    ]


def release():
    if not os.getuid():
        raise RuntimeError("Ordinary user service only")
    arms = set(json.loads((ART / "protocol.json").read_bytes())["arms"])
    owned = {
        str(r["slot"]): r["uid"] for r in rows(WORK / "resources.jsonl") if r["event"] == "loading"
    }
    while owned and not (WORK / "summary.json").exists():
        events = rows(WORK / "progress.jsonl")
        started = {e["arm"]: e["slot"] for e in events if e["phase"] == "generate"}
        ended = {e["arm"] for e in events if e["phase"] == "generate_end"}
        if set(started) == arms:
            for slot in list(owned):
                assigned = {a for a in arms if started[a] == slot}
                if assigned and assigned <= ended:
                    uid = owned.pop(slot)
                    unit = f"proworksim-native-n1-q{slot}.service"
                    if uid and host.invocation(unit) == uid:
                        subprocess.run(["systemctl", "--user", "stop", unit], check=True)
                        log("released_after_generation", slot=int(slot), uid=uid)
        if owned:
            time.sleep(15)


if __name__ == "__main__":
    release()
