"""K / OSA-Initial / OSA-Dynamic on an independent six-task panel."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_adaptive_v309 import V, GEN, DEST, PANEL, PLAN, ARMS, TASKS, old, pilot, CASH
import run_v309 as base
import run_v309_r1 as transport
from initial_budget_v266 import Meter, usage
from proworksim import software_adaptive_team_v309 as policy
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload

CAP = 300_000_000_000
RESERVE = 10_000_000_000
PAUSED = GEN / "PAUSE"
batch = base.batch
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)
packet0 = old.bind(old.packet, DEST=DEST)
ORG = policy.shared
BEHAVIOR = {
    TASKS[0]: (
        "autodoc automodule members",
        ("__all__ = []", "no exported entries"),
        (
            "module with documented definitions and empty export list",
            "do not fall back to listing all members",
        ),
    ),
    TASKS[1]: (
        "QuerySet.ordered",
        ("model with Meta.ordering and no grouping", "report the actual default ordering"),
        ("annotated group without ORDER BY", "do not claim SQL ordering"),
    ),
    TASKS[2]: (
        "FITS Card round trip",
        ("quoted value containing two adjacent quotes", "preserve value after serialization"),
        (
            "public example at different lengths",
            "preserve the quote count across length boundaries",
        ),
    ),
    TASKS[3]: (
        "xarray index copying",
        ("Dataset.copy(deep=True) on unicode index", "preserve unicode dtype"),
        ("DataArray and Python copy variants", "avoid accidental object conversion"),
    ),
    TASKS[4]: (
        "capfd.readouterr",
        ("a printed carriage return", "preserve carriage return"),
        ("captured output ending in carriage return", "no conversion into line feed"),
    ),
    TASKS[5]: (
        "strip_accents_unicode",
        ("precomposed accented input", "remove accents"),
        ("equivalent decomposed form", "produce the same unaccented output"),
    ),
}
scope = old.bind(base.scope, BEHAVIORS=BEHAVIOR)


class Account(Meter):
    def reserve(self, slot, rid, upper):
        if PAUSED.exists():
            raise RuntimeError("Adaptive pilot paused before request")
        return super().reserve(slot, rid, upper)


def packet(row):
    pk = packet0(row)
    return {
        **pk,
        "candidate_member": {
            **pk["candidate_member"],
            "eligible": True,
            "conditions": "A distinct third duty, live registry and funded opportunity are required.",
        },
    }


def start_wire(pk):
    return ORG.request(
        policy.START,
        dict(
            project=dict(issue=pk["issue"], public_sources=pk["code"], behaviors=scope(pk["task"])),
            obligations=pk["obligations"],
            organization=dict(
                fixed_signer=policy.SIGNER,
                starting_members=[policy.SIGNER, policy.PEER],
                optional=pk["candidate_member"],
                duty_catalog=policy.DUTIES,
                third_catalog=policy.OPTIONAL,
                first="Initial scheduling preference; no dependency is implied.",
            ),
            resources=dict(team_tokens=pk["team_tokens"], third_reserve=policy.CALL_BOUND),
        ),
        policy.START_SCHEMA,
        "activate_organization",
    )


def plan_task(row):
    iid = row["instance_id"]
    target = DEST / "openings" / (iid + ".json")
    if target.exists():
        return old.read(target)
    pk = packet(row)
    base_graph = base.graph(pk)
    client = pilot.former.choice.DecisionClient.__new__(pilot.former.choice.DecisionClient)
    client.folder = GEN / "shared" / iid / "opening-api"
    client.folder.mkdir(parents=True, exist_ok=True)
    client.row = row
    client.arm = V + "-shared-opening"
    client.ledger = CASH
    client.meter = Account(row, client.arm, 100_000, path=CASH, cash_limit=CAP, version=V)
    wire = start_wire(pk)
    errors = []
    for phase in ["draft", "repair"]:
        validate_payload(wire, {"activate_organization"}, "agent")
        response = client.ask(wire, phase)
        try:
            (call,) = response["choices"][0]["message"]["tool_calls"]
            if call["function"]["name"] != "activate_organization":
                raise ValueError("Wrong function")
            selection = ORG._strict_json(call["function"]["arguments"])
            graph = policy.construct(pk, base_graph, selection)
            break
        except (KeyError, ValueError, TypeError, ORG.ValidationError, IndexError) as err:
            errors.append(str(err)[:220])
            wire["messages"].append(
                dict(
                    role="user",
                    content="Return a complete valid choice via the tool. " + errors[-1],
                )
            )
    else:
        graph = base_graph
        selection = None
    billed = usage(iid, client.arm, path=CASH)["settled"]
    record = dict(
        task=iid,
        status=["valid", "repaired", "fallback"][len(errors)],
        selection=selection,
        errors=errors,
        graph=graph,
        graph_hash=old.identity(graph),
        tokens=billed["tokens"],
        nanoyuan=billed["nanoyuan"],
        input_hash=old.identity(pk),
    )
    old.freeze_file(target, record)
    return record


def opening(root, row, arm, pk, account, bank):
    if bank:
        raise ValueError("No experience")
    if arm == policy.FIXED:
        return dict(status="fixed", tokens=0, graph=base.graph(pk))
    rec = old.read(DEST / "openings" / (row["instance_id"] + ".json"))
    expected = (
        policy.construct(pk, base.graph(pk), rec["selection"])
        if rec["selection"]
        else base.graph(pk)
    )
    if (
        rec["input_hash"] != old.identity(pk)
        or rec["graph"] != expected
        or rec["graph_hash"] != old.identity(expected)
    ):
        raise ValueError("Unbound opening")
    return dict(status=rec["status"], tokens=rec["tokens"], graph=rec["graph"])


def observer(trail, pk, seed, arm):
    dynamic = arm == policy.DYNAMIC
    # Existing observers supply public facts, never a separate call or route.
    parent = pilot.former.native_observer(trail, pk, seed, "OSA-ID" if dynamic else "K", [])
    spec = scope(pk["task"])
    append = pilot.former.stream.append

    class Observer(parent):
        def attach(self, *args):
            self.fit = policy.Fit()
            self.cues = []
            super().attach(*args)

        def fold(self, event):
            if event:
                self.cues.append(event)
            return {}

        def observe(self, outcome, facts):
            self.cues = []
            super().observe(outcome, facts)
            w = self.w
            n = self.rt.opportunities
            audit = w.audit_state()
            findings = audit.get("peer_findings", {})
            item = ORG.prior.evidence(outcome, n, findings)
            action = (outcome.get("decision") or {}).get("action")
            if (
                item
                or action in ("record_public_check", "submit_integration", "complete_work")
                or w.protocol()["terminal"]
            ):
                append(
                    self.native_out / "verification.jsonl",
                    dict(opportunity=n, action=action, summary=ORG.current(w, spec)),
                )
            if w.protocol()["terminal"]:
                return {}
            if facts and facts.get("incident"):
                self.cues.append(dict(type="incident", incident=facts["incident"]))
            if facts and facts.get("work_event"):
                self.cues.append(dict(type="work_event", work_event=facts["work_event"]))
            pending = [
                k
                for k, r in w.control().get("channel_requests", {}).items()
                if r.get("status") == "pending"
            ]
            pending += [
                k for k, r in audit.get("requests", {}).items() if r.get("status") == "pending"
            ]
            opened = [k for k, r in findings.items() if r.get("status") == "open"]
            graph = ORG.native.snapshot(w)
            signal = (
                dict(
                    type="public_update",
                    reason=sorted(set(str(c.get("type")) for c in self.cues)),
                    sources=self.cues,
                )
                if self.cues
                else None
            )
            fit = self.fit.update(graph, n, outcome, item, signal, pending, opened)
            append(
                self.native_out / "fit.jsonl",
                dict(
                    step=n,
                    refs=trail.latest,
                    version=graph["version"],
                    new_observation=item,
                    opportunity=fit,
                    enabled=dynamic,
                ),
            )
            if not dynamic or not fit:
                return {}
            return dict(coverage=self.envelope("organization_fit"), trigger=fit, event_id=fit["id"])

        def feedback(self, facts, receipt, proposal):
            super().feedback(facts, receipt, proposal)
            self.fit.feedback(proposal, receipt)

    return Observer


def check_sources():
    return {
        f.name: old.digest(f)
        for f in [
            Path(__file__),
            Path(__file__).with_name("prepare_adaptive_v309.py"),
            Path(__file__).with_name("check_adaptive_v309.py"),
            Path(policy.__file__),
            Path(ORG.__file__),
            Path(ORG.prior.__file__),
            Path(ORG.native.__file__),
            Path(base.__file__),
            Path(transport.__file__),
            Path(pilot.__file__),
            Path(batch.__file__),
        ]
    }


def protocol():
    data = old.read(PANEL)
    sdk = old.read(DEST / "sdk.json")
    controls = {
        (x["task"], x["control"]): (x["result"] or {}).get("resolved")
        for x in old.read(DEST / "controls.json")
    }
    if any(
        controls.get((i, k)) is not v for i in TASKS for k, v in [("gold", True), ("empty", False)]
    ):
        raise ValueError("Control failure")
    sources = check_sources()
    if (
        sdk["sources"] != sources
        or not sdk["passed"]
        or sdk["panel"] != old.digest(PANEL)
        or ARMS != policy.ARMS
    ):
        raise ValueError("SDK or panel drift")
    return dict(
        **data,
        ledger=str(CASH.relative_to(old.ROOT)),
        cash_ceiling=CAP,
        reserve=RESERVE,
        team_tokens=5_000_000,
        workers=16,
        graders=3,
        model="deepseek-flash",
        thinking=False,
        technical_guidance=False,
        cn=False,
        sources=sources,
        controls=old.digest(DEST / "controls.json"),
        sdk=old.digest(DEST / "sdk.json"),
        roles={k: list(v) for k, v in policy.DUTIES.items()},
        arms_definition=dict(
            zip(
                ARMS,
                [
                    "Fixed pair",
                    "One OSA opening, frozen",
                    "Identical OSA opening; reassess organizational fit",
                ],
            )
        ),
        prompts=dict(
            opening=policy.START,
            mid=policy.UPDATE,
            worker=ORG.WORKER,
            common=ORG.prior.pair.COMMON,
            view=ORG.prior.pair.CONTEXT,
            diagnosis=ORG.prior.DIAGNOSE,
            verification=ORG.prior.VERIFY,
            confirmation=ORG.prior.CONFIRM,
            share=ORG.prior.SHARE,
            implement=ORG.prior.pair.BUILD,
        ),
        behavior_scope={i: scope(i) for i in TASKS},
        initial_schema=policy.START_SCHEMA,
        packet_hashes={r["instance_id"]: old.identity(packet(r)) for r in data["rows"]},
        accounting="Same cumulative CNY 300 ledger; CNY 10 admission estimate per triple. One opening charge per task, logical debit in both OSA arms. K pays no opening. Never reuse the paused factorial.",
        outcomes=[
            "legal delivery and resolved (primary)",
            "official code",
            "logical tokens and physical cash",
            "graph decisions vs activation vs resulting products vs use",
        ],
        paired=[
            "OSA-Dynamic minus OSA-Initial (primary)",
            "OSA-Initial minus K",
            "OSA-Dynamic minus K",
        ],
        limits="Six new development tasks. No outcome-based selection or regeneration. Keep unchanged graphs. Technical interruptions separate with binary bounds.",
    )


def admitted(p):
    tasks = old.bind(
        batch.admit, GEN=GEN, CASH=CASH, TASKS=TASKS, ARMS=ARMS, RESERVE=RESERVE, CAP=CAP
    )(p)
    if PAUSED.exists():
        return []
    with ThreadPoolExecutor(6) as pool:
        work = {
            r["instance_id"]: pool.submit(plan_task, r)
            for r in p["rows"]
            if r["instance_id"] in tasks
        }
    errors = {k: repr(f.exception())[:300] for k, f in work.items() if f.exception()}
    if errors:
        old.save(GEN / "opening-errors.json", errors)
    return [i for i in tasks if i not in errors]


def main():
    cmd, *args = sys.argv[1:]
    p = protocol()
    if cmd == "freeze":
        return old.freeze_file(PLAN, p)
    if p != old.read(PLAN):
        raise ValueError("Protocol changed")
    if cmd == "go":

        def dispatch(i, a):
            if PAUSED.exists():
                return "paused_before_launch"
            return execute(i, a)

        def score_ready(i, a):
            if PAUSED.exists():
                return "paused_before_score"
            return grade(i, a)

        return old.bind(
            batch.go,
            GEN=GEN,
            DEST=DEST,
            CASH=CASH,
            TASKS=TASKS,
            ARMS=ARMS,
            admit=admitted,
            execute=dispatch,
            grade=score_ready,
        )(p)
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError("Outside pilot")

    def row_for(i):
        return next(x for x in p["rows"] if x["instance_id"] == i)

    if cmd == "worker" and arm in ARMS:
        if PAUSED.exists():
            return
        team = policy.Strategy(arm == policy.DYNAMIC)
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
            Meter=Account,
            former=base.runtime(team, spec),
            disposition_wire=lambda wire, phase, state, ask, log: transport.send(ask, wire, phase),
        )
        return branch(
            iid,
            arm,
            workflow_module=ORG.workflow(team, spec),
            experience=False,
            dynamic_override=team.organize,
        )
    if cmd == "score":
        return old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    if cmd == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(cmd)


if __name__ == "__main__":
    main()
