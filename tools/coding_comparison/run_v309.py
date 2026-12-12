"""One frozen pair and identical Worker/receipt contract across two independently gated factors."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_v309 import V, DEST, GEN, PANEL, PLAN, TASKS, ARMS, old, pilot, prior, previous
from proworksim import software_factorial_v309 as mod
import run_fixed_v307 as batch

CASH = previous.CASH
CAP = 300_000_000_000
RESERVE = 10_000_000_000
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)
packet = old.bind(old.packet, DEST=DEST)
# Public issue-derived scope, frozen before the first new model request.
BEHAVIORS = {
    TASKS[0]: (
        "SkyCoord subclass property",
        ("c.prop", "AttributeError names random_attr"),
        ("c.random_attr", "AttributeError names random_attr"),
    ),
    TASKS[1]: (
        "LassoLarsIC.fit",
        ("constructor copy_X=False; fit omits copy_X", "respect constructor choice"),
        ("explicit fit copy_X", "respect explicit choice"),
    ),
    TASKS[2]: (
        "Dataset stack then unstack",
        ("single dimension, variables a and b", "restore variables and values"),
        ("same roundtrip, coordinate x", "restore dimension and coordinate"),
    ),
    TASKS[3]: (
        "autodoc_typehints=description",
        ("JSONObject parameter annotation", "preserve configured alias in description"),
        ("JSONObject return annotation", "preserve configured return alias"),
    ),
    TASKS[4]: (
        "unused-import in type comments",
        ("abc.ABC in a type comment", "no unused import warning for abc"),
        ("ABC in a type comment", "no unused import warning for ABC"),
    ),
    TASKS[5]: (
        "pytest --setup-show",
        ("bytes parameter under -bb", "no BytesWarning at fixture setup"),
        ("same invocation", "parametrized test executes without display error"),
    ),
}


def scope(iid):
    entry, *pairs = BEHAVIORS[iid]
    return {
        f"P{i}": dict(
            entry=entry,
            input=x,
            expected=y,
            requirements=["R1", "R2"] if i == 1 else ["R1"],
            basis="public issue operationalization, not an official oracle",
        )
        for i, (x, y) in enumerate(pairs, 1)
    }


def graph(pk):
    plan = previous.prev.graph(pk)
    plan["packages"][1].update(
        product="diagnosis: independent evidence about an unresolved public behavior",
        verify_behavior="Share a source-bound result with member_001 or report the access gap. Avoid duplicate work.",
    )
    pilot.opening.compile_plan(pk, plan)
    return plan


def opening(root, row, arm, pk, account, bank):
    plan = graph(pk)
    if bank or old.identity(plan) != account["graphs"][row["instance_id"]]:
        raise ValueError("Changed opening")
    return dict(graph=plan, tokens=0, status="fixed_pair")


def observer(trail, pk, seed, arm):
    parent = prior.team.observer(trail, pk, seed, "K" if arm == "A" else "F")
    base = mod.prior.coordinate(parent, pilot.former.stream.append, seed["graph"])
    spec = scope(pk["task"])

    class Observer(base):
        def observe(self, outcome, facts):
            visible = super().observe(outcome, facts)
            action = (outcome.get("decision") or {}).get("action")
            if (
                action
                in (
                    "run_tests",
                    "run_patch_review_tests",
                    "record_public_check",
                    "submit_integration",
                    "fix_patch",
                    "adopt_evidence",
                    "integrate_patch",
                )
                or self.w.protocol()["terminal"]
            ):
                pilot.former.stream.append(
                    self.native_out / "verification.jsonl",
                    dict(
                        opportunity=self.rt.opportunities,
                        action=action,
                        summary=mod.current(self.w, spec),
                    ),
                )
            return visible

    return Observer


def runtime(factors, spec):
    stream = pilot.former.stream

    def generate(trail, **kw):
        fn, raw = stream.runtime_generate(trail, **kw)
        native = fn.__globals__["policy"]

        def state(w, rt, facts, arm):
            x = native.public_state(w, rt, facts, arm)
            x["project_graph"]["public_coverage"] = dict(
                mod.brief(mod.current(w, spec)), public_scope=spec
            )
            return x

        def provenance(trace, candidates):
            if not factors.organize:
                return dict(
                    initial_choice="disabled",
                    disposition_source="guidance_only",
                    fallback_stage=None,
                    fallback_findings=None,
                )
            return mod.native.decision_provenance(trace, candidates)

        policy = SimpleNamespace(
            **{
                **vars(native),
                "public_state": state,
                "assess": factors.assess,
                "apply": factors.apply,
                "decision_provenance": provenance,
            }
        )
        return old.bind(fn, policy=policy), raw

    layer = SimpleNamespace(**{**vars(stream), "runtime_generate": generate})
    return SimpleNamespace(**{**vars(pilot.former), "stream": layer})


def source_hashes():
    return {
        f.name: old.digest(f)
        for f in [
            Path(__file__),
            Path(__file__).with_name("check_v309.py"),
            Path(mod.__file__),
            Path(mod.prior.__file__),
            Path(mod.native.__file__),
            Path(pilot.__file__),
            Path(batch.__file__),
            Path(previous.__file__).with_name("prepare_v309.py"),
        ]
    }


def protocol():
    data = old.read(PANEL)
    sdk = old.read(DEST / "sdk.json")
    controls = old.read(DEST / "controls.json")
    checks = {(c["task"], c["control"]): (c["result"] or {}).get("resolved") for c in controls}
    graphs = {r["instance_id"]: old.identity(graph(packet(r))) for r in data["rows"]}
    if any(
        checks.get((t, k)) is not expect
        for t in TASKS
        for k, expect in [("gold", True), ("empty", False)]
    ):
        raise ValueError("Failed environment")
    sources = source_hashes()
    if not (
        sdk["sources"] == sources
        and sdk["graphs"] == graphs
        and sdk["passed"]
        and list(TASKS) == data["pilot"]
        and ARMS == list(mod.ARMS)
    ):
        raise ValueError("Panel or controls changed")
    return dict(
        **data,
        graphs=graphs,
        ledger=str(CASH.relative_to(old.ROOT)),
        cash_ceiling=CAP,
        reserve=RESERVE,
        workers=16,
        graders=3,
        team_tokens=5_000_000,
        budget="Add 100 CNY to v306 ledger. 10 CNY dispatch estimate per four-arm block, atomic cumulative cap 300 CNY.",
        model="deepseek-flash",
        thinking=False,
        history_retrieval=False,
        cn=False,
        sources=sources,
        sdk_digest=old.digest(DEST / "sdk.json"),
        controls_digest=old.digest(DEST / "controls.json"),
        factors={k: dict(guidance=v[0], organization=v[1]) for k, v in mod.ARMS.items()},
        public_behaviors={k: scope(k) for k in TASKS},
        instructions=dict(
            organization=mod.ORGANIZE,
            guidance=mod.GUIDE,
            worker=mod.WORKER,
            common=mod.prior.pair.COMMON,
            diagnosis=mod.prior.DIAGNOSE,
            verification=mod.prior.VERIFY,
            sharing=mod.prior.SHARE,
            build=mod.prior.pair.BUILD,
            view=mod.prior.pair.CONTEXT,
        ),
        endpoints=[
            "official code",
            "correct legal delivery",
            "settled usage",
            "cost per correct delivery",
            "matched guidance",
            "graph mutations",
            "same-version coverage",
            "evidence adoption and novelty require semantic review",
        ],
        paired_effects={
            "guidance": "((B-A)+(D-C))/2",
            "organization": "((C-A)+(D-B))/2",
            "interaction": "D-C-B+A",
        },
        limits="Six development tasks. One attempt each. Keep all slots and nonchanges. Interrupted scores diagnostic only. Bounds for missing binary outcomes. No retries of paid attempts.",
    )


def main():
    part, *args = sys.argv[1:]
    p = protocol()
    if part == "freeze":
        return old.freeze_file(PLAN, p)
    if p != old.read(PLAN):
        raise ValueError("Protocol changed")
    if part == "go":
        admit = old.bind(
            batch.admit, GEN=GEN, CASH=CASH, TASKS=TASKS, ARMS=ARMS, RESERVE=RESERVE, CAP=CAP
        )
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

    def row_for(i):
        return next(x for x in p["rows"] if x["instance_id"] == i)

    if part == "worker" and arm in ARMS:
        f = mod.Factors(arm)
        spec = scope(iid)
        branch = old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            TEAM=p["team_tokens"],
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            eligible_opening=packet,
            opening_seed=opening,
            make_observer=observer,
            former=runtime(f, spec),
            disposition_wire=lambda wire, phase, state, ask, log: ask(wire, phase),
        )
        return branch(
            iid,
            arm,
            workflow_module=mod.workflow(f, spec),
            experience=False,
            dynamic_override=arm != "A",
        )
    if part == "score":
        return old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    if part == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(part)


if __name__ == "__main__":
    main()
