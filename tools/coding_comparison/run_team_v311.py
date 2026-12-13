"""One task block at a time for admission, parallel workers and isolated grading."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_team_v311 as intake
from prepare_team_v311 import V, ARMS, TASKS, GEN, DEST, PANEL, PLAN, STAGE, CASH, MONEY, old
import run_gain_v310_2 as last
from run_gain_v310_2 import gate, r, batch
from proworksim import software_team_value_v311 as team

CAP = old.read(MONEY)["ceiling"]
PAUSE = GEN / "PAUSE"
scope = old.bind(r.base.scope, BEHAVIORS={i: s[2:] for i, s in intake.SPECS.items()})
packet = old.bind(r.packet, packet0=old.bind(old.packet, DEST=DEST))
start_wire = old.bind(r.start_wire, scope=scope, policy=team)
multi_open = old.bind(r.opening, DEST=DEST, policy=team)
multi_observer = old.bind(
    gate.observer,
    GEN=GEN,
    r=SimpleNamespace(observer=old.bind(r.observer, scope=scope)),
    live=SimpleNamespace(Fit=last.live.Fit, DYNAMIC="D"),
)


def opening(root, row, arm, pk, account, bank):
    if arm == "S":
        return dict(status="single", graph=None, tokens=0)
    return multi_open(root, row, arm, pk, account, bank)


def observer(trail, pk, seed, arm):
    if arm != "S":
        return multi_observer(trail, pk, seed, arm)
    parent = r.base.prior.team.observer(trail, pk, seed, arm)

    class Solo(parent):
        def observe(self, outcome, facts):
            action = (outcome.get("decision") or {}).get("action")
            if (
                action in ("run_tests", "submit_integration", "record_public_check")
                or self.w.protocol()["terminal"]
            ):
                r.pilot.former.stream.append(
                    trail_root / "verification.jsonl",
                    dict(
                        opportunity=trail.rt.opportunities,
                        action=action,
                        summary=r.ORG.current(self.w, scope(pk["task"])),
                    ),
                )
            return {}

    trail_root = GEN / arm / pk["task"] / "episode"
    return Solo


class Account(r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("Paused before reservation")
        return super().reserve(slot, rid, upper)


def runtime(strategy, spec):
    strategy.solo = sys.argv[-1] == "S"
    layer = r.base.runtime(strategy, spec)
    original = layer.stream.runtime_generate

    def generate(trail, **kw):
        fn, raw = original(trail, **kw)
        incumbent = fn.__globals__["policy"]

        def state(w, rt, facts, arm):
            s = incumbent.public_state(w, rt, facts, arm)
            s["exit_risks"] = {m: team.exit_risks(w, m) for m in s["execution_access"]}
            return team.extend_state(w, rt, s, arm)

        mod = SimpleNamespace(**{**vars(incumbent), "public_state": state})
        return old.bind(fn, policy=mod), raw

    stream = SimpleNamespace(**{**vars(layer.stream), "runtime_generate": generate})
    return SimpleNamespace(**{**vars(layer), "stream": stream})


plan_task = old.bind(
    r.plan_task,
    GEN=GEN,
    DEST=DEST,
    V=V,
    Account=Account,
    CAP=CAP,
    packet=packet,
    start_wire=start_wire,
    policy=team,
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


def sources():
    return {
        **last.sources(),
        **{
            p.name: old.digest(p)
            for p in (
                Path(__file__),
                Path(intake.__file__),
                Path(team.__file__),
                Path(team.single.__file__),
                Path(__file__).with_name("check_team_v311.py"),
                Path(team.pair.__file__),
                Path(team.pair.v306.__file__),
                Path(team.prior.opening.__file__),
                Path(team.native.__file__),
                Path(team.live.finish.__file__),
            )
        },
    }


def protocol():
    data = old.read(PANEL)
    checks = old.read(DEST / "checks.json")
    controls = old.read(DEST / "controls.json")
    m = old.read(MONEY)
    if m["ceiling"] != m["prior_paid"] + intake.BALANCE or m["ledger"] != str(
        CASH.relative_to(old.ROOT)
    ):
        raise ValueError("cash binding")
    results = {(x["task"], x["control"]): (x.get("result") or {}).get("resolved") for x in controls}
    if any(
        results.get((i, c)) is not v for i in TASKS for c, v in (("gold", True), ("empty", False))
    ):
        raise ValueError("Controls not qualified")
    if (
        not checks["passed"]
        or checks["panel"] != old.digest(PANEL)
        or checks["sources"] != sources()
        or data["pilot"] != list(TASKS)
        or data["arms"] != ARMS
    ):
        raise ValueError("Preflight or source mismatch")
    return dict(
        **data,
        ledger=m["ledger"],
        cash_ceiling=CAP,
        cash_binding=old.digest(MONEY),
        team_tokens=5_000_000,
        reserve=r.RESERVE,
        workers=24,
        graders=3,
        model="deepseek-flash",
        thinking=False,
        cn=False,
        technical_guidance=False,
        online_retrieval=False,
        sources=sources(),
        controls=old.digest(DEST / "controls.json"),
        sdk=old.digest(DEST / "checks.json"),
        prompts=dict(
            opening=team.START,
            mid=team.UPDATE,
            worker=team.WORKER,
            diagnosis=team.DIAGNOSE,
            common=team.pair.COMMON,
            implementation=team.IMPLEMENT,
            summary=team.pair.SUMMARY,
            view=team.pair.CONTEXT,
            solo=team.pair.v306.SOLO,
            verification=team.shared.prior.VERIFY,
            share=team.shared.prior.SHARE,
        ),
        initial_schema=team.START_SCHEMA,
        behavior_scope={i: scope(i) for i in TASKS},
        packet_hashes={x["instance_id"]: old.identity(packet(x)) for x in data["rows"]},
        primary="paired correct delivery I-K, K-S and I-S"
        if STAGE == "311"
        else "paired correct delivery D-I using a shared opening",
        measures=[
            "code",
            "submission",
            "correct delivery",
            "logical tokens",
            "cash per delivery",
            "actions by producer",
            "exact version checks",
            "peer products and signed adoption",
            "duplicate checks",
        ],
        limits="One draw. Retain KEEP, fallback and unknowns. L2 novelty and L3 improvement need review. No memory. No pooled arms.",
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
    policy=team,
    ORG=team,
    base=SimpleNamespace(runtime=runtime),
)

if __name__ == "__main__":
    main()
