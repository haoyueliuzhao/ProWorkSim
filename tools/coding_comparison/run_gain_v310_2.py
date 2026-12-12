"""Fresh contemporaneous comparison, same execution and closure rules for all three arms."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_gain_v310_2 as intake
from prepare_gain_v310_2 import V, GEN, DEST, CASH, ARMS, TASKS, SPECS, PLAN, PANEL, old
import run_reassess_v310_1 as gate
from run_reassess_v310_1 import base, r, live, batch

CAP = old.read(DEST / "cash.json")["ceiling"]
PAUSE = GEN / "PAUSE"
K, INITIAL, D = ARMS
scope = old.bind(r.base.scope, BEHAVIORS={i: s[2:] for i, s in SPECS.items()})
packet = old.bind(r.packet, packet0=old.bind(old.packet, DEST=DEST))
start_wire = old.bind(r.start_wire, scope=scope)
opening = old.bind(r.opening, DEST=DEST)
observer = old.bind(
    gate.observer, GEN=GEN, r=SimpleNamespace(observer=old.bind(r.observer, scope=scope))
)


class Account(r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("Gain pilot paused")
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
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)


def workflow(strategy, spec):
    # Install the same World and worker view even for the two frozen arms.
    # The separate viewer has no access to assess/apply through the worker SDK.
    viewer = strategy if strategy.organize else live.Strategy(True)
    return live.workflow(viewer, spec)


def sources():
    return {
        **base.sources(),
        **{
            p.name: old.digest(p)
            for p in (
                Path(__file__),
                Path(intake.__file__),
                Path(gate.__file__),
                Path(gate.revised.__file__),
                Path(__file__).with_name("check_gain_v310_2.py"),
            )
        },
    }


def protocol():
    data = old.read(PANEL)
    checks = old.read(DEST / "checks.json")
    money = old.read(DEST / "cash.json")
    controls = old.read(DEST / "controls.json")
    by_id = {(x["task"], x["control"]): (x.get("result") or {}).get("resolved") for x in controls}
    if any(
        by_id.get((t, c)) is not y for t in TASKS for c, y in [("gold", True), ("empty", False)]
    ):
        raise ValueError("Read controls.json before starting")
    if (
        data["pilot"] != list(TASKS)
        or data["arms"] != ARMS
        or not checks["passed"]
        or checks["sources"] != sources()
        or checks["panel"] != old.digest(PANEL)
    ):
        raise ValueError("Input or SDK drift")
    if (
        money["ledger"] != str(CASH.relative_to(old.ROOT))
        or CAP - money["prior_paid"] != intake.BALANCE
    ):
        raise ValueError("Unbound cash change")
    ref = old.read(base.PLAN)
    return {
        **data,
        "ledger": money["ledger"],
        "cash_ceiling": CAP,
        "cash_binding": old.digest(DEST / "cash.json"),
        "reserve": r.RESERVE,
        "team_tokens": 5_000_000,
        "workers": 18,
        "graders": 3,
        "model": ref["model"],
        "thinking": False,
        "cn": False,
        "technical_guidance": False,
        "sources": sources(),
        "controls": old.digest(DEST / "controls.json"),
        "sdk": old.digest(DEST / "checks.json"),
        "prompts": ref["prompts"],
        "initial_schema": r.policy.START_SCHEMA,
        "packet_hashes": {a["instance_id"]: old.identity(packet(a)) for a in data["rows"]},
        "behavior_scope": {t: scope(t) for t in TASKS},
        "arms_definition": {
            K: "fixed initial pair",
            INITIAL: "shared OSA opening only",
            D: "same OSA opening plus v310.1 fit updates",
        },
        "primary": "Paired correct delivery Dynamic minus K across all planned tasks. Unknown endpoints remain bounded. Secondary Dynamic minus Initial and Initial minus K.",
        "mechanisms": [
            "peer evidence and exact receipt coverage",
            "messages presented",
            "repeated checks",
            "integrated artifacts and included peer patches",
            "decision opportunities and suppression",
            "D0-D7 actions vs realized graph deltas",
            "task-level tokens and CNY per delivery",
        ],
        "accounting": "Shared opening billed only once, logically included per OSA team. Ten yuan admission estimate per task triple; per-request cash and per-team token reservation. Pause blocks new API calls, no automatic resampling.",
        "limits": "Exploratory, one realization per task and arm. No outcome-dependent tuning. No global experience or activation of v311.",
    }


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
    policy=SimpleNamespace(Strategy=live.Strategy, DYNAMIC=D),
    ORG=SimpleNamespace(workflow=workflow),
)
if __name__ == "__main__":
    main()
