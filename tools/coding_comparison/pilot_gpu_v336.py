"""Isolated local inference units for small v336/337 runs."""

import os
import subprocess
import sys
import time
import json
import fcntl
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import queue_local_v326 as host  # noqa: E402
import peer_trial_v326 as gpu  # noqa: E402

ROOT = host.ROOT
SELF = Path(__file__).resolve()
BASE = Path("/data1/proworksim-zhuxinrui/local318")


def invoke(key, args, log):
    with log.open("ab") as f:
        return subprocess.run(
            [*host.LAUNCH, str(SELF.with_name("run_local_" + key + ".py")), *map(str, args)],
            env={k:v for k,v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV")},
            stdout=f,
            stderr=f,
        ).returncode


def main():
    os.umask(0o077)
    key, op, *args = sys.argv[1:]
    if key not in ("v336", "v337") or not os.getuid():
        raise ValueError(key)
    work = BASE / ("local-" + key)
    gpu.WORK = host.WORK = work
    gpu.FRACTIONS[key] = 0.5
    host.VERSION = "v333r5"
    host.QWEN_FRACTION = 0.5

    def log(event, **kw):
        with (work / "gpu.jsonl").open("a") as f:
            f.write(json.dumps(dict(time=time.time(), event=event, **kw)) + "\n")

    if op == "serve":
        import serve_local_v318

        return serve_local_v318.main("Q", args[0], key, args[1], "shared")
    if op == "launch":
        work.mkdir(mode=0o700, exist_ok=True)
        link = ROOT / "runs" / work.name
        if not link.is_symlink():
            link.symlink_to(work, target_is_directory=True)
        if link.resolve() != work:
            raise RuntimeError("Wrong target")
        print(
            host.unit_start(
                f"proworksim-{key}-queue.service",
                ["/usr/bin/python3", str(SELF), key, "queue"],
                1900,
                96,
                43200,
            )
        )
        return
    assert op == "queue"
    units = {}
    with (BASE / "local-336-337.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            if (work / "gpu.jsonl").exists():
                raise RuntimeError("Existing attempt")
            for card in host.sample(True):
                if len(units) >= 2 or not host.host_ok(len(units) + 1):
                    break
                idx = len(units)
                name = f"proworksim-{key}-q{idx}.service"
                uid = host.unit_start(
                    name,
                    [*host.LAUNCH, str(SELF), key, "serve", str(card), str(idx)],
                    600,
                    48,
                    43100,
                )
                units[idx] = (name, uid)
                log("loading", card=card, slot=idx, uid=uid)
            if not units:
                raise RuntimeError("No VRAM")
            slots = {}
            for _ in range(240):
                waiting = False
                for i, (unit, uid) in units.items():
                    if i in slots or host.invocation(unit) != uid:
                        continue
                    p = work / f"runtime-Q-{i}/service.log"
                    txt = p.read_text(errors="replace") if p.exists() else ""
                    if "Application startup complete" in txt:
                        slots[i] = gpu.concurrency([gpu.cache_capacity(txt)])[0]
                    else:
                        waiting = True
                if not waiting or (work / "PAUSE").exists():
                    break
                time.sleep(4)
            if not slots:
                raise RuntimeError("No ready model")
            log("ready", slots=slots)
            for _ in range(240):
                if (work / "PAUSE").exists():
                    return
                if (ROOT / "artifacts" / work.name / "protocol.json").exists():
                    break
                time.sleep(3)
            else:
                raise RuntimeError("Unsealed run")
            rc = invoke(key, ["queue", json.dumps(slots)], work / "batch.log")
            log("finished", rc=rc)
            if rc:
                raise RuntimeError("See batch.log")
        finally:
            for i, (name, uid) in units.items():
                if uid and host.invocation(name) == uid:
                    subprocess.run(["systemctl", "--user", "stop", name], check=True)
                    log("released", slot=i, uid=uid)


if __name__ == "__main__":
    main()
