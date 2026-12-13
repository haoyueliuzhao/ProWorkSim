"""Full S/K/I/D comparison on the v312 public development panel, with shared I/D openings."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_windows_v314 as windows
from run_windows_v314 import old, CASH, TASKS, BASE, SOURCE
from proworksim import software_team_v315 as worker

prev = windows.prev
r = prev.r
ctx = worker.context
V = "osa-team-v315"
GEN = windows.GEN.with_name(V)
DEST = windows.DEST.with_name(V)
PLAN = DEST / "protocol.json"
CHECK = DEST / "checks.json"
PAUSE = GEN / "PAUSE"
ARMS = list("SKID")
OPENING = 614_211_966_080
CAP = OPENING + 220_000_000_000


# Input checks use the public packet from v312 only. No earlier generated outputs.
def scope(i):
    return SOURCE["behavior_scope"][i]


packet = old.bind(r.packet, packet0=old.bind(old.packet, DEST=BASE, INPUTS=BASE / "inputs"))
policy = SimpleNamespace(
    **{
        **vars(ctx.previous),
        "START": ctx.START,
        "START_SCHEMA": ctx.START_SCHEMA,
        "construct": ctx.construct,
        "Strategy": ctx.Strategy,
        "workflow": worker.workflow,
    }
)
start_wire = old.bind(r.start_wire, scope=scope, policy=policy)
multi_open = old.bind(r.opening, DEST=DEST, policy=policy)
opening = old.bind(prev.opening, multi_open=multi_open)
multi_observer = old.bind(
    prev.multi_observer, GEN=GEN, r=SimpleNamespace(observer=old.bind(r.observer, scope=scope))
)
observer = old.bind(prev.observer, GEN=GEN, scope=scope, multi_observer=multi_observer)


def runtime(strategy, spec):
    layer = prev.runtime(strategy, spec)
    underlying = layer.stream.runtime_generate

    def generate(trail, **kwargs):
        fn, raw = underlying(trail, **kwargs)
        native = fn.__globals__["runtime"]
        first = SimpleNamespace(**{**vars(native.first), "INSTRUCTION": ctx.CORE})
        active = SimpleNamespace(**{**vars(native), "first": first})
        return old.bind(fn, runtime=active), raw

    stream = SimpleNamespace(**{**vars(layer.stream), "runtime_generate": generate})
    return SimpleNamespace(**{**vars(layer), "stream": stream})


class Account(r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("v315 paused")
        return super().reserve(slot, rid, upper)


plan_task = old.bind(
    r.plan_task,
    GEN=GEN,
    DEST=DEST,
    V=V,
    Account=Account,
    CAP=CAP,
    packet=packet,
    start_wire=start_wire,
    policy=policy,
)
admitted = old.bind(
    r.admitted,
    GEN=GEN,
    DEST=DEST,
    CAP=CAP,
    ARMS=ARMS,
    TASKS=TASKS,
    PAUSED=PAUSE,
    plan_task=plan_task,
)
invoke = old.bind(prev.batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(prev.batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(prev.batch.grade, GEN=GEN, invoke=invoke)


def sources():
    return {
        **prev.sources(),
        **{
            p.name: old.digest(p)
            for p in (
                Path(__file__),
                Path(worker.__file__),
                Path(ctx.__file__),
                Path(windows.__file__),
                Path(__file__).with_name("check_team_v315.py"),
                Path(__file__).with_name("score_verified25.py"),
            )
        },
    }


def protocol():
    gate = old.read(CHECK)
    if not gate["passed"] or gate["sources"] != sources():
        raise ValueError("Unverified SDK revision")
    controls = old.read(BASE / "controls.json")
    if {(x["task"], x["control"], x["result"]["resolved"]) for x in controls} != {
        (i, c, c == "gold") for i in TASKS for c in ("gold", "empty")
    }:
        raise ValueError("Panel controls")
    return dict(
        version=V,
        rows=SOURCE["rows"],
        pilot=TASKS,
        arms=ARMS,
        public_source=old.digest(BASE / "protocol.json"),
        behavior_scope=SOURCE["behavior_scope"],
        controls=old.digest(BASE / "controls.json"),
        checks=old.digest(CHECK),
        sources=sources(),
        ledger=str(CASH.relative_to(old.ROOT)),
        opening_nanoyuan=OPENING,
        available_nanoyuan=CAP - OPENING,
        cash_ceiling=CAP,
        reserve=r.RESERVE,
        team_tokens=5000000,
        model="deepseek-flash",
        thinking=False,
        workers=24,
        graders=4,
        design=dict(
            S="Single signer",
            K="Fixed pair",
            I="OSA opening only",
            D="Same OSA opening with organization adaptation",
        ),
        primary="Task paired correct official delivery D-I, then I-K and K-S. Code and submission separate. Unknowns kept.",
        costs="One shared I/D opening charged once physically, debited from both team limits. Admission estimate CNY 10 per four-arm block, strict shared ceiling.",
        limits="Repeated development panel. All groups start from baseline, not v314 branches. No experience, technical advice, C/N or retries.",
        prompts=dict(
            core=ctx.CORE,
            team=ctx.COMPLEMENT,
            single=worker.SOLO,
            checks=worker.CHECK,
            close=worker.CLOSE,
            summary=ctx.SUMMARY,
            opening=ctx.START,
            mid=ctx.UPDATE,
        ),
        initial_schema=ctx.START_SCHEMA,
    )


main = old.bind(
    r.main,
    __file__=__file__,
    protocol=protocol,
    GEN=GEN,
    DEST=DEST,
    V=V,
    PLAN=PLAN,
    TASKS=TASKS,
    ARMS=ARMS,
    PAUSED=PAUSE,
    execute=execute,
    grade=grade,
    invoke=invoke,
    admitted=admitted,
    packet=packet,
    opening=opening,
    scope=scope,
    observer=observer,
    Account=Account,
    policy=policy,
    ORG=policy,
    base=SimpleNamespace(runtime=runtime),
)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"] and windows.ledger() != (OPENING, 0):
        raise ValueError("Shared ledger changed before freeze")
    main()
