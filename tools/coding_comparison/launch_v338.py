"""Allocate only this trial's local Qwen replicas and clean them up by invocation ID."""

import os
from pathlib import Path
import json
import time
import sys
import subprocess

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import queue_local_v326 as host
import peer_trial_v326 as resources

PROFILE = "v338"
LABEL = "local-" + PROFILE
WORK = Path("/data1/proworksim-zhuxinrui/local318") / LABEL
ART = host.ROOT / "artifacts" / LABEL
BASE = host.ROOT / "runs/coding-baselines-25-20261130"
TRIAL = HERE.with_name("native_v338.py")
resources.FRACTIONS[PROFILE] = 0.55
host.WORK = WORK


def log(event, **details):
    with (WORK / "resources.jsonl").open("a") as f:
        print(json.dumps(dict(time=time.time(), event=event, **details)), file=f)


def launch():
    WORK.mkdir(mode=0o700)
    for alias, dest in [(host.ROOT / "runs" / LABEL, WORK)] + [
        (BASE / k / LABEL, WORK / k) for k in ("generation", "scores")
    ]:
        dest.mkdir(exist_ok=True)
        alias.symlink_to(dest, target_is_directory=True)
    print(
        host.unit_start(
            "proworksim-native-v338.service",
            ["/usr/bin/python3", str(HERE), "queue"],
            1800,
            96,
            43200,
        )
    )


def queue():
    units = {}
    try:
        if (WORK / "resources.jsonl").exists():
            raise RuntimeError("Trial already started")
        for card in host.sample(True):
            idx = len(units)
            if idx >= 4 or not host.host_ok(idx + 1):
                break
            name = f"proworksim-native-v338-q{idx}.service"
            uid = host.unit_start(
                name, [*host.LAUNCH, str(HERE), "serve", str(card), str(idx)], 600, 48, 43000
            )
            units[idx] = (name, uid)
            log("loading", slot=idx, card=card, uid=uid)
        if not units:
            raise RuntimeError("no eligible GPU")
        slots = {}
        for _ in range(225):
            pending = False
            for i, (unit, uid) in units.items():
                if i in slots or host.invocation(unit) != uid:
                    continue
                path = WORK / f"runtime-Q-{i}/service.log"
                text = path.read_text(errors="replace") if path.exists() else ""
                if "Application startup complete" in text:
                    try:
                        slots[i] = resources.concurrency([resources.cache_capacity(text)])[0]
                    except (RuntimeError, ValueError) as exc:
                        log("cache_unavailable", slot=i, reason=str(exc))
                else:
                    pending = True
            if not pending:
                break
            time.sleep(4)
        if not slots:
            raise RuntimeError("no usable replicas")
        log("ready", slots=slots)
        for _ in range(200):
            if (WORK / "PAUSE").exists():
                return
            if (ART / "protocol.json").is_file():
                break
            time.sleep(3)
        else:
            raise RuntimeError("protocol not frozen")
        with (WORK / "queue.log").open("xb") as out:
            child = subprocess.Popen(
                ["/usr/bin/python3", str(TRIAL), "queue", json.dumps(slots)], stdout=out, stderr=out
            )
            while child.poll() is None:
                for i, (name, uid) in list(units.items()):
                    if (WORK / f"idle-{i}").is_file() and uid and host.invocation(name) == uid:
                        subprocess.run(["systemctl", "--user", "stop", name], check=True)
                        log("released", slot=i, uid=uid)
                        del units[i]
                time.sleep(5)
            rc = child.returncode
        log("finished", rc=rc)
        if rc:
            raise RuntimeError("See queue log")
    finally:
        for i, (name, uid) in units.items():
            if uid and host.invocation(name) == uid:
                subprocess.run(["systemctl", "--user", "stop", name], check=True)
                log("released", slot=i, uid=uid)


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("Use an ordinary user")
    if sys.argv[1] == "launch":
        launch()
    elif sys.argv[1] == "queue":
        queue()
    elif sys.argv[1] == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", sys.argv[2], PROFILE, sys.argv[3], "shared")
