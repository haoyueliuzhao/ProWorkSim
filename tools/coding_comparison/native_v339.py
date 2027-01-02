"""Native S/K/O pilot and separate K0 diagnostics on a shared local inference pool."""

# ruff: noqa: E402 -- bootstrap worktree imports before loading the runner.
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import sys
import subprocess
import time
import traceback

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
import queue_local_v326 as host
import peer_trial_v326 as resources
from fetch_local_v318 import MODELS, WORK as CACHE
from proworksim_coding.actor import public_task
from proworksim_coding.model import Local
from proworksim_coding.managed import run
from prepare_v339 import ART, PANEL, RUN

PROFILE = "v339"
LABEL = "local-" + PROFILE
UNIT = "proworksim-native-" + PROFILE
WORK = CACHE / LABEL
host.WORK = WORK
resources.FRACTIONS[PROFILE] = 0.44
PLAN = ART / "protocol.json"


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, data):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(p)


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    panel = read(PANEL)
    tasks = [r["instance_id"] for r in panel["rows"]]
    checks = read(ART / "sdk-control.json")
    if (
        len(checks["replay"]) != 12
        or {x["arm"] for x in checks["scripted"] if x["match"] and not x["repeated_attachment"]}
        != {"K", "O"}
        or {x["new_result"] for x in checks["replay"]}
        != {"blocked_then_corrected_fixture", "hidden_and_blocked", "unique_peer"}
    ):
        raise ValueError("SDK check")
    if len(set(tasks)) != 6 or len(set(panel["diagnostic_K0"])) != 4:
        raise ValueError("panel")
    for iid in tasks:
        public_task(PANEL, iid)
        pairs = {
            r["control"]: r["result"]["resolved"]
            for r in read(ART / "controls.json")
            if r["task"] == iid
        }
        if pairs != dict(gold=True, empty=False):
            raise ValueError(iid)
    inputs = [
        HERE,
        PANEL,
        ART / "controls.json",
        ART / "sdk-control.json",
        ROOT / "tools/check_v339.py",
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    inputs.extend(
        HERE.with_name(x + ".py")
        for x in (
            "prepare_v339",
            "queue_local_v326",
            "serve_local_v318",
            "submission_parser_v320",
            "score_verified25",
            "prepare_v335",
            "verified_test_integrity",
            "score_transport_local_v318",
        )
    )
    jobs = [[t, a] for t in tasks for a in ("O", "K", "S")] + [
        [t, "K0"] for t in panel["diagnostic_K0"]
    ]
    write(
        PLAN,
        dict(
            tasks=tasks,
            jobs=jobs,
            main=["S", "K", "O"],
            diagnostics=panel["diagnostic_K0"],
            attempts=1,
            model=MODELS["Q"]["repo"],
            revision=MODELS["Q"]["revision"],
            seed=318,
            thinking=True,
            dtype="bfloat16",
            context=131072,
            gpu_fraction=resources.FRACTIONS[PROFILE],
            kv_bytes=13 * 1024**3,
            team_tokens=5000000,
            worker_output=32768,
            brief_output=4096,
            osa_output=6144,
            experience=False,
            cn=False,
            outcomes=[
                "official code",
                "active finish and official code",
                "total tokens per correct delivery",
                "active finish",
                "evidence use",
                "organization changes",
            ],
            next_stage="manual review of paired outcomes and verified new information, no automatic expansion",
            files={str(p.relative_to(ROOT)): digest(p) for p in inputs},
        ),
    )


def cards():
    raw = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.free,memory.total",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=10,
    )
    eligible = {}
    for line in raw.splitlines():
        fields = [v.strip() for v in line.split(",")]
        if len(fields) != 3 or not all(v.isdecimal() for v in fields):
            continue
        card, free, total = map(int, fields)
        margin = free - host.required_vram(total, resources.FRACTIONS[PROFILE])
        if margin >= 0:
            eligible[card] = margin
    return sorted(eligible, key=lambda c: -eligible[c])


def entry():
    if PROFILE == "v356r12":
        return [str(HERE), "--verification"]
    if PROFILE == "v356r11":
        return [str(HERE), "--work-gap"]
    if PROFILE == "v356r10":
        return [str(HERE), "--owner-feedback"]
    return [str(HERE), PROFILE] if PROFILE in ("v347", "v348") else [str(HERE)]


def launch(*, lifetime=43200, shared_results=None):
    WORK.mkdir(mode=0o700)
    if shared_results is not None:
        # Split schedulers own disjoint jobs, under the same task/score namespace.
        for directory in ("generation", "scores"):
            (WORK / directory).symlink_to((shared_results / directory).resolve(strict=True), target_is_directory=True)
    for alias, dest in [(ROOT / "runs" / LABEL, WORK)] + [
        (RUN / k / LABEL, WORK / k) for k in ("generation", "scores")
    ]:
        dest.mkdir(exist_ok=True)
        if PROFILE=="v347" and alias.is_symlink() and alias.readlink()==dest:
            continue
        alias.symlink_to(dest, target_is_directory=True)
    print(
        host.unit_start(
            UNIT + ".service", ["/usr/bin/python3", *entry(), "queue"], 1800, 96, lifetime
        )
    )


def log(event, **kw):
    with (WORK / "progress.jsonl").open("a") as f:
        f.write(json.dumps(dict(time=time.time(), event=event, **kw)) + "\n")


def execute(job, slot, phase):
    iid, arm = job
    try:
        log(phase, task=iid, arm=arm, slot=slot)
        launch = host.LAUNCH if phase == "score" else ["/usr/bin/python3"]
        with (WORK / f"{iid}-{arm}-{phase}.log").open("xb") as out:
            rc = subprocess.run(
                [*launch, *entry(), phase, iid, arm, str(slot)], stdout=out, stderr=out, cwd=ROOT
            ).returncode
    except Exception:
        log("exception", task=iid, arm=arm, error=traceback.format_exc())
        rc = -1
    log(phase + "_end", task=iid, arm=arm, slot=slot, rc=rc)
    return rc


WARMUP_GRACE = 90  # seconds after a peer becomes ready, not after process creation
JOBS_PER_CARD = 3


def balanced_slots(units, active, pending_count, now):
    """Plan a batch without popping jobs reserved for still-loading replicas."""
    ready = [u["ready_at"] for u in units.values() if u["capacity"]]
    if not ready or not pending_count:
        return []
    first_ready = min(ready)
    limits = {}
    for slot, unit in units.items():
        if unit["capacity"]:
            limits[slot] = unit["capacity"]
        elif now - max(first_ready, unit["start"]) < WARMUP_GRACE:
            # A provisional share expires if startup lags. Actual dispatch always
            # requires confirmed full-context capacity, even after this grace.
            limits[slot] = JOBS_PER_CARD
    loads = {slot: active.get(slot, 0) for slot in limits}
    result = []
    for _ in range(pending_count):
        choices = [s for s in limits if loads[s] < limits[s]]
        if not choices:
            break
        slot = min(choices, key=lambda s: (loads[s], not units[s]["capacity"], s))
        loads[slot] += 1
        if units[slot]["capacity"]:
            result.append(slot)
    return result


def dispatch_ready(units, active, pending, now, pinned=None):
    """Choose destinations before limiting dispatch by the remaining job count."""
    if pinned is None:
        for i in balanced_slots(units, active, len(pending), now):
            yield i, pending.popleft()
        return
    # A short tail can belong to a less idle slot. Scan all real capacity.
    size = sum(max(JOBS_PER_CARD, u["capacity"]) for u in units.values())
    for i in balanced_slots(units, active, size, now):
        if not pending:
            break
        job = next((j for j in pending if pinned.get(j[0]) == i), None)
        if job is None:
            job = next((j for j in pending if j[0] not in pinned), None)
        if job is None:
            continue
        pinned[job[0]] = i
        pending.remove(job)
        yield i, job
    if pending and all(j[0] in pinned and pinned[j[0]] not in units for j in pending):
        raise RuntimeError("Pinned replica unavailable, preserve pending tasks")


def queue(plan, *, decision_summary=None, admission=None, lifetime=43000, capacity_check=None, max_cards=4, additional_jobs=None, pin_tasks=False):
    if not 1 <= max_cards <= 5:
        raise ValueError("unsupported GPU count")
    pending = deque(plan["jobs"])
    if pin_tasks:
        pinned = {}
        assert len(pending) == len(set(map(tuple,pending)))

    busy = {}
    units = {}
    failed = set()
    cooldown = {}
    next_scan = 0

    def release(i):
        u = units.pop(i)
        if u["uid"] and host.invocation(u["name"]) == u["uid"]:
            subprocess.run(["systemctl", "--user", "stop", u["name"]], check=True)
            log("released", slot=i, card=u["card"], uid=u["uid"])

    try:
        with ThreadPoolExecutor(JOBS_PER_CARD * max_cards) as generate, ThreadPoolExecutor(2) as scoring:
            while pending or busy:
                if additional_jobs is not None and not (WORK / "PAUSE").exists():
                    pending.extend(additional_jobs())
                for f, (job, slot) in list(busy.items()):
                    if f.done():
                        if f.result() == 0 and decision_summary is None:
                            scoring.submit(execute, job, slot, "score")
                        del busy[f]
                if (WORK / "PAUSE").exists():
                    pending.clear()
                now = time.monotonic()
                if (
                    now >= next_scan
                    and pending
                    and len(units) < max_cards
                    and (not units or len(pending) >= 3)
                ):
                    next_scan = now + 60
                    available = cards() if admission is None else admission(units)
                    if not units and not available:
                        log("waiting_for_capacity")
                    for card in available:
                        if len(units) >= len(pending):
                            break
                        if now < cooldown.get(card,0) or card in failed or any(u["card"] == card for u in units.values()):
                            continue
                        if len(units) >= max_cards or not (capacity_check or host.host_ok)(len(units) + 1):
                            break
                        i = next(
                            (
                                i
                                for i in range(max_cards)
                                if not (WORK / f"runtime-Q-{i}").exists() and i not in units
                            ),
                            None,
                        )
                        if i is None:
                            break
                        name = f"{UNIT}-q{i}.service"
                        uid = host.unit_start(
                            name,
                            [*host.LAUNCH, *entry(), "serve", str(card), str(i)],
                            600,
                            48,
                            lifetime,
                        )
                        units[i] = dict(name=name, uid=uid, card=card, capacity=0, start=now)
                        log("loading", slot=i, card=card, uid=uid)
                # Inspect every replica before placing any jobs. Pre-existing
                # generations stay with their original inference socket.
                active = {i: 0 for i in units}
                for _, slot in busy.values():
                    if slot in active:
                        active[slot] += 1
                for i, u in list(units.items()):
                    if (not pending or (plan.get("durable386") and pin_tasks and all(j[0] in pinned and pinned[j[0]] != i for j in pending))) and not active[i]:
                        release(i)
                        continue
                    if host.invocation(u["name"]) != u["uid"] or (
                        not u["capacity"] and now - u["start"] > 900
                    ):
                        log("replica_unavailable", slot=i, card=u["card"])
                        if plan.get("durable386") and pin_tasks:
                            for task in [k for k,slot in pinned.items() if slot==i]:
                                del pinned[task]
                                log("unpinned",task=task,slot=i)
                        release(i)
                        runtime=WORK / f"runtime-Q-{i}"
                        if admission is not None and not u["capacity"] and not (runtime/"launch.json").exists():
                            # Capacity changed before a model was launched. No job was assigned.
                            if runtime.is_dir():
                                runtime.rename(WORK/f"prelaunch-{i}-{u['uid']}")
                            cooldown[u["card"]] = now + 120
                        else:
                            failed.add(u["card"])
                        continue
                    if not u["capacity"]:
                        path = WORK / f"runtime-Q-{i}/service.log"
                        text = path.read_text(errors="replace") if path.exists() else ""
                        if "Application startup complete" not in text:
                            continue
                        try:
                            capacity = resources.concurrency([resources.cache_capacity(text)])[0]
                        except (ValueError, RuntimeError) as exc:
                            log("cache_unavailable", slot=i, reason=str(exc))
                            failed.add(u["card"])
                            release(i)
                            continue
                        u["capacity"] = min(JOBS_PER_CARD, capacity)
                        u["ready_at"] = time.monotonic()
                        log("ready", slot=i, capacity=u["capacity"])
                if plan.get("durable386") and pin_tasks and any(not u["capacity"] and now-u["start"]<300 for u in units.values()):
                    # Avoid binding a complete panel to the first replica during staggered startup.
                    time.sleep(4)
                    continue
                for i, job in dispatch_ready(units, active, pending, time.monotonic(), pinned if pin_tasks else None):
                    busy[generate.submit(execute, job, i, "generate")] = (job, i)
                if (
                    pending
                    and not units
                    and all((WORK / f"runtime-Q-{i}").exists() for i in range(max_cards))
                ):
                    raise RuntimeError("replicas exhausted")
                if pending or busy:
                    time.sleep(4 if units else 30)
    finally:
        for i in list(units):
            release(i)
    if decision_summary is not None:
        return decision_summary(plan)
    results = []
    for iid, arm in plan["jobs"]:
        end = WORK / "generation" / arm / iid / "terminal.json"
        score = WORK / "scores" / arm / iid / "score.json"
        t = read(end) if end.exists() else {}
        g = read(score) if score.exists() else {}
        results.append(
            dict(
                task=iid,
                arm=arm,
                terminal=t,
                score=g,
                correct_delivery=(t["finished"] and g["resolved"])
                if t and type(g.get("resolved")) is bool
                else None,
            )
        )
    write(WORK / "summary.json", results)
    log("finished", unknown=sum(x["correct_delivery"] is None for x in results))


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("Ordinary user only")
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
        sys.exit()
    plan = read(PLAN)
    if not all(digest(ROOT / p) == s for p, s in plan["files"].items()):
        raise ValueError("Source differs from frozen plan")
    if op == "admit_empty_queue":
        assert (
            (WORK / "PAUSE").is_file()
            and not list((WORK / "generation").iterdir())
            and not list((WORK / "scores").iterdir())
        )
        history = [
            json.loads(line)["event"] for line in (WORK / "progress.jsonl").read_text().splitlines()
        ]
        assert history[-1] == "finished" and not set(history) & {"generate", "score", "ready"}
        dest = WORK / "cache-preflight"
        dest.mkdir()
        for file in ("summary.json", "progress.jsonl", "PAUSE"):
            (WORK / file).rename(dest / file)
        for runtime in WORK.glob("runtime-Q-*"):
            runtime.rename(dest / runtime.name)
        print(
            host.unit_start(
                UNIT + ".service", ["/usr/bin/python3", str(HERE), "queue"], 1800, 96, 43200
            )
        )
    elif op == "launch":
        launch()
    elif op == "queue":
        queue(plan)
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", args[0], PROFILE, args[1], "shared", kv_bytes=plan["kv_bytes"])
    elif op in ("generate", "score") and args[:2] in plan["jobs"]:
        iid, arm, slot = args
        if op == "score":
            from prepare_v335 import install_scorer

            install_scorer().score(iid, arm, LABEL, LABEL, frozen_panel=PANEL)
        else:
            folder = WORK / "generation" / arm / iid
            model = Local(
                WORK / f"runtime-Q-{slot}/inference.sock",
                folder,
                plan["team_tokens"],
                plan["model"],
                plan["seed"],
            )
            result = run(public_task(PANEL, iid), arm, model, folder)
            write(folder / "terminal.json", result)
    else:
        raise ValueError(op)
