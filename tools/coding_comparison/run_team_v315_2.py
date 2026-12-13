"""New-run entry point. No v315 generation, scoring or cash identities are reused."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v315 as base
from proworksim import software_decision_fields_v315_2 as mid

old = base.old
V = "osa-team-v315-2"
GEN = base.GEN.with_name(V)
DEST = base.DEST.with_name(V)
PLAN = DEST / "protocol.json"
CHECK = DEST / "format-checks.json"
PAUSE = GEN / "PAUSE"
policy = SimpleNamespace(**{**vars(base.policy), "Strategy": mid.Strategy, "UPDATE": mid.UPDATE})
multi_observer = old.bind(base.multi_observer, GEN=GEN)
observer = old.bind(base.observer, GEN=GEN, multi_observer=multi_observer)
opening = old.bind(base.opening, multi_open=old.bind(base.multi_open, DEST=DEST))
invoke = old.bind(base.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(base.execute, GEN=GEN, invoke=invoke)
grade = old.bind(base.grade, GEN=GEN, invoke=invoke)


class Account(base.r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("Paused before request")
        return super().reserve(slot, rid, upper)


def sources():
    return {
        **base.sources(),
        **{
            p.name: old.digest(p)
            for p in (
                Path(__file__),
                Path(mid.__file__),
                Path(mid.__file__).with_name("software_decision_fields_v315_1.py"),
                Path(__file__).with_name("check_decisions_v315_2.py"),
            )
        },
    }


def protocol(budget):
    gate = old.read(CHECK)
    if gate["sources"] != sources() or not gate["passed"]:
        raise ValueError("Run the decision interface checks on this revision")
    p = base.protocol()
    p.update(version=V, checks=old.digest(CHECK), sources=sources(), **budget)
    p["prompts"].update(mid=mid.UPDATE, confirmation=mid.CONFIRM)
    p["decision_contract"] = dict(
        fields=list(mid.FIELDS),
        max_attempts=2,
        repair="pin recognized fields or label a new decision",
    )
    return p


def runner(p):
    cap = p["cash_ceiling"]
    planner = old.bind(
        base.plan_task, GEN=GEN, DEST=DEST, V=V, Account=Account, CAP=cap, policy=policy
    )
    admit = old.bind(base.admitted, GEN=GEN, DEST=DEST, CAP=cap, PAUSED=PAUSE, plan_task=planner)
    return old.bind(
        base.main,
        __file__=__file__,
        protocol=lambda: p,
        GEN=GEN,
        DEST=DEST,
        V=V,
        PLAN=PLAN,
        PAUSED=PAUSE,
        execute=execute,
        grade=grade,
        invoke=invoke,
        admitted=admit,
        opening=opening,
        observer=observer,
        Account=Account,
        policy=policy,
        ORG=policy,
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["freeze"]:
        if len(sys.argv) != 3 or not sys.argv[2].isdigit() or int(sys.argv[2]) <= 0:
            raise SystemExit("freeze requires the approved available amount in whole yuan")
        start, held = base.windows.ledger()
        if held:
            raise RuntimeError("Outstanding reservations")
        amount = int(sys.argv[2]) * 10**9
        p = protocol(
            dict(opening_nanoyuan=start, available_nanoyuan=amount, cash_ceiling=start + amount)
        )
        old.freeze_file(PLAN, p)
    else:
        frozen = old.read(PLAN)
        p = protocol(
            {k: frozen[k] for k in ("opening_nanoyuan", "available_nanoyuan", "cash_ceiling")}
        )
        if sys.argv[1:] == ["go"]:
            (GEN / "logs").mkdir(exist_ok=True, parents=True)
        runner(p)()
