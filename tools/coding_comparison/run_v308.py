"""v308: identical shared graph, with live evidence-driven OSA only in C."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_fixed_v307 as batch
import opening_v308 as planner
from prepare_v308 import V, TASKS, ARMS, GEN, DEST, PLAN, PANEL, CASH, old, pilot, prior
from proworksim import software_coordination_v308 as mod

CAP = 200_000_000_000
RESERVE = 10_000_000_000
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)


def protocol():
    plan = old.read(PANEL)
    sdk = old.read(DEST / "sdk.json")
    if (
        sdk["panel"] != old.digest(PANEL)
        or sdk["module"] != old.digest(Path(mod.__file__))
        or sdk["opening"] != old.digest(Path(planner.__file__))
        or not sdk["identical_graph"]
    ):
        raise ValueError("Unverified SDK or controller")
    checks = {
        (x["task"], x["control"]): (x["result"] or {}).get("resolved")
        for x in old.read(DEST / "controls.json")
    }
    if (
        plan["pilot"] != list(TASKS)
        or plan["arms"] != ARMS
        or any(
            checks.get((i, a)) is not flag
            for i in TASKS
            for a, flag in [("empty", False), ("gold", True)]
        )
    ):
        raise ValueError("Unqualified panel")
    return dict(
        **plan,
        ledger=str(CASH.relative_to(old.ROOT)),
        cash_ceiling=CAP,
        reserve=RESERVE,
        team_tokens=5000000,
        workers=9,
        graders=3,
        shared_planners=3,
        model="deepseek-flash",
        thinking=False,
        sources=dict(
            sdk=sdk["module"],
            planner=sdk["opening"],
            runner=old.digest(Path(__file__)),
            pair=old.digest(Path(mod.pair.__file__)),
        ),
        conditions=dict(
            A="shared assignment, common Worker, T1, no midtask OSA",
            B="shared assignment, complementary Worker, evidence view, no midtask OSA",
            C="B plus event-driven coordination with KEEP/ABSTAIN or approved D0-D7 operations",
        ),
        accounting="One paid opening per task, deduct its measured tokens from each arm. Count cash only once. Include all C coordination charges.",
        prompts=dict(
            opening=planner.OPEN,
            common=mod.pair.COMMON,
            implementation=mod.pair.BUILD,
            diagnosis=mod.DIAGNOSE,
            verification=mod.VERIFY,
            confirmation=mod.CONFIRM,
            sharing=mod.SHARE,
            context=mod.pair.CONTEXT,
            summary=mod.pair.SUMMARY,
            coordination=mod.COORDINATE,
        ),
        opening_spec=planner.SPEC,
        history_retrieval=False,
        cn=False,
        primary="Per task and condition: unique valid independent evidence with verified influence on later action / unique valid independent evidence. No evidence => undefined. Manual content adjudication before claims.",
        rubric="Deduplicate behavior+input+source+outcome. Require verifiable public support. Earlier independent discovery and later uptake are separate. Match addressed input and subsequent changed action or documented disposition. Preserve uncertain cases separately. Neither delivery nor merge alone proves influence.",
        secondary=[
            "distinct discoveries before owner",
            "public obligations checked on final version",
            "change to actual worker action and product",
            "repeated action costs",
            "correct official code",
            "correct delivery",
            "actual usage and elapsed time",
        ],
        paired_unit="task, C minus B primary, B minus A secondary. One attempt per arm; no imputation or automatic retries.",
    )


def opening(root, row, arm, pk, account, bank):
    rec = old.read(DEST / "openings" / (row["instance_id"] + ".json"))
    if (
        bank
        or rec["graph_hash"] != old.identity(rec["graph"])
        or planner.compile_graph(pk, rec["fields"]) != rec["graph"]
    ):
        raise ValueError("Unregistered shared opening")
    return dict(graph=rec["graph"], tokens=rec["tokens"], status="shared_" + rec["status"])


def observe(trail, pk, seed, arm):
    parent = prior.team.observer(trail, pk, seed, "F" if arm == "C" else "K")
    return mod.coordinate(parent, pilot.former.stream.append, seed["graph"])


def mid(wire, phase, state, ask, log):
    if phase != "draft":
        return ask(wire, phase)
    return pilot.disposition_wire(mod.amend(wire, state), phase, state, ask, log)


def admit(p):
    selected = old.bind(
        batch.admit, GEN=GEN, CASH=CASH, TASKS=TASKS, ARMS=ARMS, RESERVE=RESERVE, CAP=CAP
    )(p)
    eligible = planner.plan_all([r for r in p["rows"] if r["instance_id"] in selected])
    return [i for i in selected if i in eligible]


def main():
    part, *args = sys.argv[1:]
    p = protocol()
    if part == "freeze":
        return old.freeze_file(PLAN, p)
    if p != old.read(PLAN):
        raise ValueError("Protocol changed")
    if part == "go":
        return old.bind(
            batch.go,
            GEN=GEN,
            DEST=DEST,
            CASH=CASH,
            TASKS=TASKS,
            ARMS=ARMS,
            admit=admit,
            execute=execute,
            grade=grade,
        )(p)
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError("Outside panel")

    def row_for(t):
        return next(x for x in p["rows"] if x["instance_id"] == t)

    if part == "worker" and arm in ARMS:
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            TEAM=p["team_tokens"],
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            eligible_opening=old.bind(old.packet, DEST=DEST),
            opening_seed=opening,
            make_observer=observe,
            disposition_wire=mid,
        )(
            iid,
            arm,
            workflow_module=mod.workflow(arm),
            experience=False,
            dynamic_override=arm == "C",
        )
    elif part == "score":
        old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    elif part == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(part)


if __name__ == "__main__":
    main()
