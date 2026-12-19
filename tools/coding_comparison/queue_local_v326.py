"""Wait for sufficient free VRAM before the fixed-pair trial. Only start and release owned user units."""

import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
import sys

import peer_trial_v326 as repeat

REVISED = __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in repeat.FRACTIONS
VERSION = sys.argv[1] if REVISED else "v326"
ROOT = Path(__file__).resolve().parents[2]
CODE = Path(__file__).resolve().parent
WORK = repeat.folder(VERSION) if REVISED else Path("/data1/proworksim-zhuxinrui/local318/v326")
GEN = WORK / "generation"
PY = "/usr/bin/python3"
LAUNCH = [PY, "tools/run_offline_scorer_v096.py"]
CHECK = ROOT / f"artifacts/local-{VERSION}/preregistration.json"


QWEN_FRACTION = repeat.FRACTIONS[VERSION] if REVISED else 0.58
HEADROOM_MIB = 6144


def required_vram(total_mib, fraction=QWEN_FRACTION):
    return math.ceil(total_mib * fraction) + HEADROOM_MIB


def eligible_devices(rows):
    # Only free memory influences device selection. Rank by remaining margin.
    candidates = {}
    for line in rows.splitlines():
        fields = [s.strip() for s in line.split(",")]
        if len(fields) != 3 or not all(s.isdecimal() for s in fields):
            continue
        idx, free, total = map(int, fields)
        if required_vram(total) <= free <= total:
            candidates[idx] = free - required_vram(total)
    return sorted(candidates, key=lambda idx: (-candidates[idx], idx))


def idle(rows, apps):
    busy = {s.strip() for s in apps.splitlines()}
    candidates = set()
    for line in rows.splitlines():
        idx, uid, free, total, percent = [s.strip() for s in line.split(",")]
        if (
            uid not in busy
            and percent.isdecimal()
            and int(percent) <= 3
            and int(free) >= max(60000, 0.95 * int(total))
        ):
            candidates.add(int(idx))
    return candidates


def idle_sample():
    def query(arg):
        return subprocess.check_output(
            ["nvidia-smi", arg, "--format=csv,noheader,nounits"], text=True, timeout=10
        )

    return idle(
        query("--query-gpu=index,uuid,memory.free,memory.total,utilization.gpu"),
        query("--query-compute-apps=gpu_uuid"),
    )


def sample(shared=False):
    if not shared:
        return sorted(idle_sample())
    rows = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.free,memory.total",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=10,
    )
    return eligible_devices(rows)


def host_ok(count):
    mem = int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]) / 1024**2
    cpus = os.cpu_count() or 1
    # v330 coordinator is capped at 16 cores. Allow 16 for grades, 8 spare,
    # and 9 per replica (six for inference and three for public tests).
    load_ceiling = cpus - (40 + 9 * count) if VERSION in ("v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else 0.5 * cpus
    return (
        mem > 160 + 80 * count
        and os.getloadavg()[0] < load_ceiling
        and shutil.disk_usage(WORK).free > 190 * 1024**3
        and shutil.disk_usage(ROOT).free > 100 * 1024**3
    )


def phase(status, **info):
    data = dict(status=status, time=time.time(), **info)
    with (WORK / "events.jsonl").open("a") as f:
        f.write(json.dumps(data) + "\n")
    print(data, flush=True)


def wait_for_cards(shared=False):
    # A configuration amendment does not reset the original waiting period.
    first = WORK / "events.jsonl"
    start = time.time()
    if first.exists():
        with first.open() as events:
            line = next(events, "")
            if line:
                start = json.loads(line)["time"]
    deadline = time.monotonic() + max(0, 24 * 3600 - (time.time() - start))
    history = []
    last = None
    while time.monotonic() < deadline and not (GEN / "PAUSE").exists():
        try:
            current = sample(shared)
            history = (history + [set(current)])[-3:]
            ready = (
                current[:4]
                if shared
                else (sorted(set.intersection(*history))[:4] if len(history) == 3 else [])
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            history = []
            ready = []
        while ready and not host_ok(len(ready)):
            ready.pop()
        if ready:
            return ready
        now = int(time.monotonic() / 300)
        if now != last:
            phase(
                "waiting_for_capacity" if shared else "waiting_for_unoccupied_gpu",
                shared=shared,
                samples=len(history),
            )
            last = now
        time.sleep(30)
    return []


def invocation(unit):
    return subprocess.check_output(
        ["systemctl", "--user", "show", unit, "-p", "InvocationID", "--value"], text=True
    ).strip()


def unit_start(unit, args, cpu, mem, life):
    subprocess.run(
        [
            "systemd-run",
            "--user",
            "--collect",
            "--unit=" + unit,
            "--working-directory=" + str(ROOT),
            "-p",
            "CPUQuota=" + str(cpu) + "%",
            "-p",
            "MemoryMax=" + str(mem) + "G",
            "-p",
            "MemorySwapMax=0",
            "-p",
            "Nice=8",
            "-p",
            "RuntimeMaxSec=" + str(life),
            "-p",
            "TimeoutStopSec=90",
            *args,
        ],
        check=True,
    )
    uid = invocation(unit)
    if not uid:
        raise RuntimeError("No owned user service identity")
    return uid


def main(shared=False):
    if os.getuid() == 0 or not CHECK.is_file():
        raise RuntimeError("Expected ordinary user and frozen plan")
    if any(GEN.glob("*/*/started.json")):
        raise RuntimeError("Do not rerun model attempts")
    while True:
        cards = wait_for_cards(shared)
        if VERSION in ("v328", "v328r2"):
            cards = cards[:3]
        if not cards:
            phase("paused_or_wait_expired")
            return
        subprocess.run(
            [*LAUNCH, str(CODE / f"run_local_{VERSION}.py"), "verify", str(len(cards))], check=True
        )
        if run_if_available(cards, shared):
            return
        # Lost the slot during verification. Recheck capacity, keeping
        # the original deadline and lock. Never retry after starting a replica.
        time.sleep(30)


def run_if_available(candidates, shared=False):
    started = {}
    cards = []
    monitor = None
    try:
        for card in candidates:
            if (GEN / "PAUSE").exists():
                phase("paused_before_dispatch")
                return True
            try:
                free = sample(shared)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                phase("capacity_probe_unavailable", reason=type(exc).__name__)
                break
            if not host_ok(len(cards) + 1 if VERSION in ("v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else 1):
                phase("host_capacity_changed")
                break
            if card not in free:
                phase("card_no_longer_eligible", card=card)
                continue
            i = len(cards)
            name = f"proworksim-{VERSION}-q{i}.service"
            started[name] = unit_start(
                name,
                [
                    *LAUNCH,
                    str(CODE / "serve_local_v318.py"),
                    "Q",
                    str(card),
                    VERSION,
                    str(i),
                    "shared" if shared else "idle",
                ],
                600,
                48,
                28800,
            )
            cards.append(card)
        if not cards:
            phase("capacity_changed_before_launch", candidates=candidates)
            return False
        phase("loading", cards=cards, shared=shared)
        slots = list(range(len(cards)))
        for _ in range(180):
            if (GEN / "PAUSE").exists():
                return True
            for idx in slots.copy():
                unit = f"proworksim-{VERSION}-q{idx}.service"
                if invocation(unit) != started[unit]:
                    if VERSION not in ("v333r1", "v333r3", "v333r4", "v333r5"):
                        raise RuntimeError("Replica exited")
                    phase("excluded_before_dispatch", card=cards[idx], slot=idx)
                    slots.remove(idx)
                    del started[unit]
            if not slots:
                raise RuntimeError("No live replica before dispatch")
            logs = [WORK / f"runtime-Q-{i}" / "service.log" for i in slots]
            if all(
                p.is_file() and "Application startup complete" in p.read_text(errors="replace")
                for p in logs
            ):
                break
            time.sleep(4)
        else:
            raise RuntimeError("Model warm-up timed out")
        if VERSION in ("v333r1", "v333r3", "v333r4", "v333r5"):
            # Only logical indices are used for task allocation and inference receipts.
            # The socket and service indices are physical. Do not rename a live endpoint.
            cards = [cards[i] for i in slots]
            (WORK / "replica-map.json").write_text(json.dumps(slots))
            phase("admitted_replicas", physical_slots=slots, cards=cards)
        if REVISED:
            sizes = [repeat.cache_capacity(p.read_text(errors="replace")) for p in logs]
            lanes = repeat.concurrency(sizes)
            (WORK / "capacity.json").write_text(json.dumps(sizes))
            phase("capacity_verified", cache_tokens=sizes, workers=lanes)
        phase("checking_thinking", cards=cards)
        subprocess.run(
            [
                *LAUNCH,
                str(CODE / "check_thinking_v326.py"),
                *([VERSION] if REVISED else []),
                "live",
                str(len(cards)),
            ],
            check=True,
        )
        subprocess.run(
            [*LAUNCH, str(CODE / f"run_local_{VERSION}.py"), "setup", str(len(cards))], check=True
        )
        monitor = subprocess.Popen([PY, str(CODE / "monitor_local_v324.py"), VERSION])
        phase("running", cards=cards)
        with (WORK / "batch.log").open("ab") as log:
            subprocess.run(
                [PY, str(CODE / "batch_local_v318.py"), VERSION],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        phase("batch_closed", summary=str(GEN / "summary.json"))
        return True
    finally:
        if monitor and monitor.poll() is None:
            monitor.terminate()
        if monitor:
            monitor.wait()
        for unit, uid in started.items():
            if invocation(unit) == uid:
                subprocess.run(["systemctl", "--user", "stop", unit], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    if REVISED:
        sys.argv.pop(1)
        WORK.mkdir(mode=0o700, exist_ok=True)
        GEN.mkdir(mode=0o700, exist_ok=True)
    with (WORK / "launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] not in ([], ["--idle"], ["--shared"]):
            raise SystemExit("Unknown admission policy")
        main(shared=sys.argv[1:] == ["--shared"])
