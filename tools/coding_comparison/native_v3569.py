"""S/F/D development trials. Admit real S/F/D tasks only after the short in-model smoke test."""

# ruff: noqa: E402
import os
import sys
import fcntl
import time
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v3565 import (
    pilot,
    base,
    read,
    write,
    digest,
    configure,
    serve,
    Local,
    PANEL,
    PLAN as PARENT,
    CODE,
    DATA,
    CACHE,
)
from check_v3569 import execute
from proworksim_coding.partner_policy import FIRST, ACTIVE, SYSTEM, GAPS
from measure_v3569 import measure

VERIFY = "--verification" in sys.argv
GAP_TRIAL = VERIFY or "--work-gap" in sys.argv
FEEDBACK = GAP_TRIAL or "--owner-feedback" in sys.argv
if FEEDBACK:
    from check_v35610 import task, control
    from proworksim_coding.owner_feedback import GUIDE
else:
    from check_v3569 import task, control
PROFILE = "v356r10" if FEEDBACK else "v356r9a"
IPC = DATA / ("runs/v610" if FEEDBACK else "runs/v69a")
ART = CODE / ("artifacts/local-v35610" if FEEDBACK else "artifacts/local-v3569")
if GAP_TRIAL:
    from check_v35611 import task, control
    from proworksim_coding.owner_feedback import GAP_GUIDE

    PROFILE, IPC, ART = "v356r11", DATA / "runs/v611", CODE / "artifacts/local-v35611"
if VERIFY:
    from check_v35611 import GapProbe, fixture, task as previous_task

    PROFILE, IPC, ART = "v356r12", DATA / "runs/v612", CODE / "artifacts/local-v35612"

    def task(iid, group):
        return dict(previous_task(iid, group), run_id=f"{PROFILE}/{group}/{iid}")

    def control(root, group, real):
        return fixture(root, group, real, task_factory=task, probe_class=GapProbe)


PLAN = ART / "protocol.json"
LIFE = 86400
TASKS = [
    "django__django-11880",
    "sympy__sympy-17139",
    "sympy__sympy-18211",
    "sympy__sympy-24562",
    "sphinx-doc__sphinx-7910",
    "matplotlib__matplotlib-25479",
]


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    if VERIFY:
        return freeze_verification()
    b = read(PARENT)
    controls = read(ART / "sdk.json")["rows"]
    if FEEDBACK:
        assert controls[0]["candidate_question"] and controls[0]["decisions"] == [
            "KEEP",
            "REASSIGN",
            "END_B",
        ]
    else:
        assert all(x["submitted"] for x in controls) and controls[-1]["new_question_seen"]
    files = set((CODE / "src/proworksim_coding").glob("*.py")) | {
        PANEL,
        HERE,
        ART / "sdk.json",
        HERE.with_name("check_v3569.py"),
        HERE.with_name("native_v347.py"),
        HERE.with_name("measure_v3569.py"),
        Path(pilot.__file__),
    }
    if FEEDBACK:
        files.update({HERE.with_name("check_v35610.py"), ART / "replay.json"})
    tasks = TASKS.copy()
    if GAP_TRIAL:
        files.update({HERE.with_name("check_v35611.py"), HERE.with_name("replay_v35611.py")})
        tasks.extend(["sympy__sympy-19495", "django__django-11749"])
        evidence = read(ART / "sdk.json")
        assert evidence["empty"] == ["empty_finish_reminder", "owner_seal"]
        assert evidence["public_test"]["tests"] > 0
    assert set(tasks) <= set(b["tasks"]) and len(set(tasks)) == (8 if GAP_TRIAL else 6)
    jobs = [[iid, "SFD"[(j + k) % 3]] for j, iid in enumerate(tasks) for k in range(3)]
    assert len(set(map(tuple, jobs))) == 3 * len(tasks)
    p = {
        k: b[k]
        for k in (
            "model",
            "revision",
            "team_tokens",
            "worker_output",
            "context",
            "dtype",
            "thinking",
            "api",
            "experience",
            "cn",
            "sdk_files",
            "max_cards",
            "delivery_floor",
        )
    }
    p.update(
        jobs=jobs,
        seed=3569,
        profile=PROFILE,
        files={str(q.relative_to(CODE)): digest(q) for q in files},
        arms={
            "S": "Native OpenHands owner only",
            "F": "Native owner and independent investigator",
            "D": "Same as F plus KEEP / REASSIGN / END_B after new public results",
        },
        prompts=dict(first=FIRST, active=ACTIVE, osa=SYSTEM, gaps=GAPS),
        smoke="Scripted fixture, one real owner response after delivery plus real policy choices. No official score; count separately.",
        primary="D vs S correct deliveries, then D vs F. Retain failed cases and all usage. Code and explicit delivery separate. No retrials, training or experience.",
        confirmation="Not admitted. Requires a promising development result. Fresh frozen S/D questions and two seeds before experience.",
    )
    if FEEDBACK:
        prev = read(CODE / "artifacts/local-v3569/protocol.json")
        assert all(
            prev[k] == (p[k][: len(prev[k])] if k == "jobs" else p[k])
            for k in (
                "jobs",
                "seed",
                "model",
                "revision",
                "team_tokens",
                "worker_output",
                "context",
                "dtype",
                "thinking",
                "delivery_floor",
            )
        )
        p["prompts"]["osa"] = SYSTEM + " " + GUIDE
        p["revision_notes"] = (
            "Report and review wait for owner action. First published change to existing product source adds one window while B is active. No extra owner waits. All conditions use the same revised public_test schema."
        )
    if GAP_TRIAL:
        p["prompts"]["osa"] += " " + GAP_GUIDE
        p["revision_notes"] = (
            "Development only. Historic six plus two known risks. One voluntary reminder on empty owner tree when another full request fits. Shared post-SDK public test contract. D receives evidence gaps, no additional decision windows."
        )
        p["audit"] = (
            "Check assignment in B request, new evidence vs pre-decision history, presentation to A, explicit use vs unknown, code and delivered paired wins/losses vs S and F, all tokens. No minimum reassignments."
        )
    write(PLAN, p)
    print(len(jobs), "positions")


def freeze_verification():
    previous = ART.parent / "local-v35611"
    parent = read(previous / "protocol.json")
    sdk = read(ART / "sdk.json")
    assert sdk["pair"]["owner_saw_both"] and sdk["pair"]["osa_saw_conflict"]
    assert len(sdk["rows"]) == 2 and all(r["actual"]["counted"] for r in sdk["rows"])
    assert read(ART / "replay.json")["replayed"] == 22
    assert len(parent["jobs"]) == len(set(map(tuple, parent["jobs"]))) == 24
    assert parent["max_cards"] == 4 and not any(parent[k] for k in ("api", "experience", "cn"))
    assert parent["prompts"]["first"] == FIRST and parent["prompts"]["active"] == ACTIVE
    files = {CODE / n for n in parent["files"] if not n.startswith("artifacts/local-v35611/")}
    files.update(
        {
            previous / "protocol.json",
            previous / "review.json",
            ART / "sdk.json",
            ART / "replay.json",
            HERE.with_name("check_v35612.py"),
            HERE.with_name("replay_v35612.py"),
            HERE.with_name("native_v339.py"),
        }
    )
    parent.update(
        profile=PROFILE,
        files={str(q.relative_to(CODE)): digest(q) for q in sorted(files)},
        prompts=dict(
            first=FIRST, active=ACTIVE, osa=" ".join((SYSTEM, GUIDE, GAP_GUIDE)), gaps=GAPS
        ),
        revision_notes="Same eight development issues, rotation, seed and per-team budget as v356.11. Reset all workspaces. Count zero-case and blocked checks separately, never infer correctness from search. Django implicit test concurrency set to one.",
        comparison="Compare correct delivery, code, and actual usage against v356.11 with its separate S continuation. Also exclude Django-11749 as a sensitivity check. Within the new panel pair D-S and D-F. No experience, confirmation split, or resampling.",
        verification_endpoint="Among public_test run and compare attempts with receipts, one outcome per target (candidate side for compare). Counted means passed or failed with nonzero cases. Report invalid targets, no cases, runner errors, timeouts and missing receipts separately. Record find, rejected arguments and terminal activity separately.",
    )
    write(PLAN, parent)
    print(PROFILE, len(parent["jobs"]), "positions")


def admission(units, *, max_cards=4):
    from native_v347 import tier, reserved

    blocked = reserved() | {u["card"] for u in units.values()}
    if len(blocked) >= max_cards:
        return []
    try:
        raw = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,utilization.gpu,memory.free,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=60,
        )
        choices = []
        for line in raw.splitlines():
            values = [v.strip() for v in line.split(",")]
            if len(values) != 4 or not all(v.isdecimal() for v in values):
                continue
            i, pct, free, total = map(int, values)
            if total >= 80000 and i not in blocked and tier(free) and pct < 90:
                choices.append((pct, -free, i))
        return [i for _, _, i in sorted(choices)]
    except (OSError, subprocess.SubprocessError) as exc:
        pilot.log("capacity_probe_unavailable", reason=str(exc)[:160])
        return []


def capacity(n):
    def counters():
        return list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))

    t = counters()
    time.sleep(3)
    diff = [b - a for a, b in zip(t, counters())]
    idle = (os.cpu_count() or 1) * diff[3] / max(1, sum(diff))
    mem = int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]) / 1024**2
    # Only incremental load is missing from the sample. Each worker has its own 2 CPU/8 GiB cap.
    ok = (
        idle >= 32
        and mem >= 156
        and shutil.disk_usage(DATA).free > 80 * 1024**3
        and shutil.disk_usage(pilot.WORK).free > 100 * 1024**3
    )
    pilot.log("capacity", slots=n, idle_cores=round(idle, 2), available_gib=round(mem, 2), admit=ok)
    return ok


def generate(p, iid, k, slot):
    root = pilot.WORK

    def make(folder, budget):
        m = Local(root / f"runtime-Q-{slot}/inference.sock", folder, budget, p["model"], p["seed"])
        m.fit_history = True
        m.transport_profile = PROFILE
        return m

    # All replicas share one smoke test. No official request may precede it.
    with (root / "probe.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        smoke = root / "probe"
        if not smoke.exists():
            smoke.mkdir()
            m = make(smoke, 240000)
            try:
                result = control(smoke, "D", m)
                write(smoke / "result.json", dict(**result, model_tokens=m.used))
                pilot.log("probe_passed", tokens=m.used, decisions=result["decisions"])
            except Exception:
                (root / "PAUSE").touch()
                pilot.log("probe_failed", tokens=m.used)
                raise
        if not (smoke / "result.json").exists() or (root / "PAUSE").exists():
            raise RuntimeError("not admitted")
    d = root / "generation" / k / iid
    model = make(d, p["team_tokens"])
    start = time.monotonic()
    try:
        term, _ = execute(task(iid, k), "S" if k == "S" else "K", model, d)
        assert term["tokens"] == model.used <= p["team_tokens"]
    finally:
        if d.exists():
            write(
                d / "arm.json",
                dict(group=k, seed=p["seed"], seconds=time.monotonic() - start, logical=model.used),
            )


def main(op, *args):
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("ordinary primary checkout only")
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    for name, h in plan["files"].items():
        if digest(CODE / name) != h:
            raise ValueError(name)
    for name, h in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFE)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(
                plan,
                admission=admission
                if VERIFY
                else lambda u: (
                    admission(u)[:1] if not u or (pilot.WORK / "probe/result.json").exists() else []
                ),
                capacity_check=capacity,
                lifetime=LIFE - 300,
            )
            write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        return
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket path")
        return serve("v353", *args, probe_timeout=60)
    if op == "scorecheck":
        return print(base.scorer().RUN)
    iid, k, slot = args
    if [iid, k] not in plan["jobs"]:
        raise ValueError("outside roster")
    if op == "score":
        return base.scorer().score(iid, k, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    if op == "generate":
        return generate(plan, iid, k, slot)
    raise ValueError(op)


if __name__ == "__main__":
    main(
        *(a for a in sys.argv[1:] if a not in ("--owner-feedback", "--work-gap", "--verification"))
    )
