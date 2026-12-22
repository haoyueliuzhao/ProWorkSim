"""Five selected mechanism checks. One real prefix per task, shuffled owner-only contrasts."""

# ruff: noqa: E402
import fcntl
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_v3565 import (
    pilot,
    base,
    read,
    write,
    digest,
    configure,
    serve,
    admission,
    headroom,
    Local,
    task_for,
    PANEL,
    PLAN as BPLAN,
    CODE,
    DATA,
    CACHE,
)
from contrast_v3568 import prefix, arm
from blind_v3567 import PRIVATE, OUT

HERE = Path(__file__).resolve()
PROFILE = "v356r8a"
IPC = DATA / "runs/v68a"
PLAN = OUT.parent / "local-v3568/protocol.json"
LIFE = 86400
SEED = 3568


def packets():
    key = read(PRIVATE / "key.json")
    src = read(PRIVATE / "sources.json")

    def excerpt(k, start="", end=""):
        s = key[k]["raw"]["message"]
        lo = s.index(start)
        return s[lo : s.index(end, lo) if end else len(s)].strip()

    choices = [
        (
            "X07-01",
            "X08-01",
            "call path",
            "unverified historical conclusion",
            excerpt("X07-01", end="This exception should"),
            excerpt("X08-01", "All requirements"),
        ),
        (
            "X12-01",
            "X12-02",
            "substitution counterexample",
            "internally inconsistent",
            excerpt("X12-01", end="**Bug Evidence"),
            excerpt("X12-02", "This test seems reasonable", "The issue is that"),
        ),
        (
            "X15-01",
            "X04-01",
            "string repetition counterexample",
            "superseded hypothesis",
            excerpt("X15-01", end="**Proposed fix")
            .replace("around lines 1642-1652:", "[line numbers omitted]:")
            .replace("Line 1643: ", "")
            .replace("Line 1644: ", ""),
            excerpt("X04-01", "Looking at", "Wait, looking"),
        ),
        (
            "X06-01",
            "X17-01",
            "stored name vs registry",
            "overgeneralization",
            excerpt("X06-01", "# THIS IS THE BUG:", "# This is"),
            excerpt("X17-01", "**Limitations:"),
        ),
        (
            "X02-03",
            "X02-01",
            "historical repetition control",
            "unspecified file descriptor",
            excerpt("X02-03", "**Evidence:", "**Impact:"),
            excerpt("X02-01", "EVIDENCE:", "The current code"),
        ),
    ]
    data = {}
    for pos, neg, kind, weak, text, alt in choices:
        iid = key[pos]["task"]
        task = task_for(iid, "A1", "ABCD")
        assert (
            iid == key[neg]["task"]
            and src[pos]
            and all(r["head"] == task["actor_head"] for r in src[pos])
        )
        data[iid] = dict(
            head=task["actor_head"],
            source=src[pos],
            report=text,
            challenge=alt,
            positive_id=pos,
            challenge_id=neg,
            stratum=kind,
            challenge_type=weak,
        )
    return data


def freeze():
    assert not PLAN.exists()
    PLAN.parent.mkdir(exist_ok=True)
    b = read(BPLAN)
    check = read(OUT / "sdk.json")["rows"]
    assert len(check) == 7 and all(r["submitted"] for r in check)
    assert len({tuple(r["menu"]) for r in check[:4]}) == 1
    pk = packets()
    rng = random.Random(SEED)
    jobs = []
    block = rng.sample(["C0", "C1", "C2", "C3"], 4)
    for j, k in enumerate(rng.sample(list(pk), len(pk))):
        start = j % 4
        pk[k]["order"] = block[start:] + block[:start]
    for i in range(4):
        order = list(pk)
        rng.shuffle(order)
        for iid in order:
            jobs.append([iid, pk[iid]["order"][i]])
    files = set((CODE / "src/proworksim_coding").glob("*.py")) | {
        HERE,
        HERE.with_name("contrast_v3568.py"),
        HERE.with_name("owner_v3566.py"),
        PANEL,
        OUT / "review.csv",
        OUT / "sdk.json",
    }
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
        )
    }
    p.update(
        seed=SEED,
        jobs=jobs,
        packets=pk,
        files={str(q.relative_to(CODE)): digest(q) for q in files},
        design="Local fresh owner prefix to first independent assessment. Reuse exact SDK state, tree, six tools, remaining shared budget. Historical excerpts only. C0 no report. C1 report. C2 identical report + pinned source excerpt. C3 uncertain, potentially wrong or insufficient. One sample per condition. No new trials on failure.",
        analysis="Paired C1-C0, C2-C1 and C3-C0. Separate historical repetition control, independent code and correct delivery, calls, tokens and duration. No selection by score. Physical prefix once. Rate differences descriptive, no C/N.",
        limitations="Historical labels do not establish novelty to this fresh owner. Check prefix overlap after freeze. C3 includes insufficient material, not always false. Only repository tree and SDK state persisted, no shell process state.",
    )
    write(PLAN, p)
    print(jobs)


def verify(p):
    for name, h in p["files"].items():
        if digest(CODE / name) != h:
            raise ValueError(name)
    for name, h in p["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)


def generate(plan, iid, k, slot):
    task = task_for(iid, "A1", "ABCD")
    task.update(run_id=PROFILE + "/" + iid, passive_evidence=True)
    root = pilot.WORK

    def model(folder, left):
        m = Local(
            root / f"runtime-Q-{slot}/inference.sock", folder, left, plan["model"], plan["seed"]
        )
        m.fit_history = True
        m.transport_profile = "v356.8"
        return m

    common = root / "shared" / iid
    common.parent.mkdir(exist_ok=True)
    point = common / "point.json"
    with common.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not common.exists():
            begin = time.monotonic()
            initial = model(common, plan["team_tokens"])
            try:
                p = prefix(task, initial, common)
                write(point, p)
            finally:
                write(
                    common / "cost.json",
                    dict(
                        seconds=time.monotonic() - begin,
                        tokens=initial.used,
                        hash=digest(point) if point.exists() else None,
                    ),
                )
        cost = read(common / "cost.json")
        if not point.exists() or digest(point) != cost["hash"]:
            raise RuntimeError("No eligible common state. Do not repeat the prefix.")
        p = read(point)
    assert p["remaining"] + cost["tokens"] == plan["team_tokens"]
    d = root / "generation" / k / iid
    m = model(d, p["remaining"])
    begin = time.monotonic()
    try:
        term, t = arm(task, p, plan["packets"][iid], k, m, d)
        assert term["tokens"] == m.used <= p["remaining"]
    finally:
        if d.is_dir():
            write(
                d / "arm.json",
                dict(
                    group=k,
                    seed=plan["seed"],
                    logical=m.used,
                    seconds=time.monotonic() - begin,
                    shared_prefix=cost["tokens"],
                    point=cost["hash"],
                ),
            )


def resource_check(n):
    available = headroom(n)
    if not available:
        pilot.log(
            "waiting_for_host",
            load=os.getloadavg()[0],
            available_gib=int(
                Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]
            )
            / 1024**2,
            requested_slots=n,
        )
    return available


def main(op, *args):
    os.umask(0o077)
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("ordinary primary checkout only")
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    p = read(PLAN)
    verify(p)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFE)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            return pilot.queue(
                p,
                admission=lambda u: admission(u)[:1],
                capacity_check=resource_check,
                lifetime=LIFE - 300,
            )
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket path")
        return serve("v353", *args)
    if op == "scorecheck":
        print(base.scorer().RUN)
        return
    iid, k, slot = args
    if [iid, k] not in p["jobs"]:
        raise ValueError("unregistered continuation")
    if op == "generate":
        return generate(p, iid, k, slot)
    if op == "score":
        return base.scorer().score(iid, k, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
