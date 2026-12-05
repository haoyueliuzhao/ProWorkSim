"""Common immutable contracts, offline experience migration and native evidence replay."""

from collections import Counter
from copy import deepcopy
import json
import mmap
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_campaign as campaign
from adaptation_campaign import ROOT, RUN, digest, identity, read, rel, save
from proworksim import software_conditional_experience as memory
from proworksim import software_organization_design as design
from proworksim import software_organization_evidence as evidence

V = "osa-conditional-organization-v280"
ART = ROOT / "artifacts" / V
GEN = RUN / "generation" / V
OLD = campaign.ART
PILOT = OLD / "pilot-r1"
LIBRARY = ART / "experience"
CONTRACTS = ART / "contracts.json"


def lines(p):
    return [json.loads(v) for v in p.read_bytes().splitlines()] if p.is_file() else []


def freeze():
    if CONTRACTS.exists():
        return read(CONTRACTS)
    start = campaign.account()
    if start["pending"]:
        raise ValueError("Previous physical requests still in flight")
    preserved = read(PILOT / "protocol.json")["protected"]
    doc = ROOT / "docs/experiments/osa-conditional-organization-v280-protocol.md"
    p = dict(
        prior=read(PILOT / "results.json")["ledger"],
        opening_account=start,
        authorized_remaining=200_000_000_000,
        ceiling=start["paid"] + 200_000_000_000,
        protected=preserved,
        spending_ceiling=start["paid"] + 200_000_000_000 - preserved,
        design=rel(doc),
        design_sha256=digest(doc),
        organization="One owner of each public obligation; explicit support, target acquisition and reassessment",
        experience="OpeningExperience, ResponseExperience, Counterexample; append-only versions, evidence-specific tri-state outcomes, no increase in actionable topologies",
        anomaly="Public event anchors, scope and version, alternate normal explanation, falsifier, independent review. ADA cannot change the organization.",
        trajectory="Original source-linked action opportunities, per-case status, message delivery versus exact presentation versus cited use, before and after plans, recipient prior knowledge, native membership and resource receipts",
        stage_order=[
            "v280 engineering",
            "v281 decision trial; v282 offline preparation",
            "v282 discovery and independent verification",
            "v283 paired decisions",
            "v284 paired pilot",
        ],
        funding="One physical account across new stages. Historical spending stays intact; independent stage limits, no double counting shared calls.",
        training=False,
        cn_update=False,
    )
    save(CONTRACTS, p)
    return p


def counterfactual(o):
    assignment = o.get("assignment") or {}
    return dict(
        formed=assignment.get("formed"),
        adopted=assignment.get("adopted"),
        verified=assignment.get("verified"),
        delivered=any(
            x.get("delivered_at") or x.get("handoffs") for x in assignment.get("products", [])
        )
        if assignment.get("products")
        else None,
        correct_delivery=o["outcome"].get("delivery"),
    )


def build_library():
    if (ART / "library.json").exists():
        index = read(ART / "library.json")
        memory.load(LIBRARY, index["revision"])
        return index
    records = []
    for stage, name in (("opening", "mapping"), ("response", "response")):
        old = read(OLD / "libraries/topologies" / (name + ".json"))
        for rid, r in old["rules"].items():
            facts = []
            contexts = []
            for o in r["observations"]:
                sf = ROOT / o["source"]
                cf = ROOT / (o["public_packet"] if stage == "opening" else o["context"])
                state = read(cf)
                values = memory.context(stage, state)
                if values not in contexts:
                    contexts.append(values)
                src = dict(
                    task=o["task"],
                    repository=o["repository"],
                    source=rel(sf),
                    sha256=digest(sf),
                    state=rel(cf),
                    state_sha256=digest(cf),
                )
                before = o.get("before", state.get("organization_graph"))
                decision = read(sf)
                after = o.get("after") or dict(
                    version=decision.get("version_after"), hash=decision.get("after")
                )
                assignment = o.get("assignment") or {}
                facts.append(
                    dict(
                        source=src,
                        context=values,
                        prior_graph=identity(before),
                        after_graph=after
                        if isinstance(after, dict) and set(after) <= {"version", "hash"}
                        else identity(after),
                        operations=o["topology"],
                        expected_product=assignment.get("expected"),
                        producer=assignment.get("producer"),
                        recipient=assignment.get("recipient"),
                        available_counterfactual_choices=list(state.get("candidates", {})),
                        raw_outcome=o["outcome"],
                        observed_outcome=counterfactual(o),
                    )
                )
            union = {k: sorted({v for c in contexts for v in c[k]}) for k in memory.AXES}
            ops = r["operations"]
            required = [dict(axis="resources", fact="funded_second")] if ops else []
            unavailable = dict.fromkeys(
                ("formed", "delivered", "adopted", "verified", "correct_delivery")
            )
            record = dict(
                id=rid,
                kind=memory.STAGES[stage],
                active=True,
                situation=union,
                contexts=contexts,
                required=required,
                excluded=[],
                intervention=dict(operations=ops or ["KEEP"]),
                expected_product=None,
                observations=facts,
                outcome=unavailable,
                effect="Unknown",
                advice=r["advice"],
                boundary=r["boundary"],
                evidence=dict(level="E2", sources=[f["source"] for f in facts]),
            )
            records.append(record)
            negatives = [
                f
                for f in facts
                if f["observed_outcome"]["correct_delivery"] is False
                or f["observed_outcome"]["formed"] is False
            ]
            if negatives:
                records.append(
                    dict(
                        **{
                            **record,
                            "id": identity([rid, "counterexamples"])[:20],
                            "kind": "Counterexample",
                            "against": rid,
                            "observations": negatives,
                            "evidence": dict(level="E1", sources=[f["source"] for f in negatives]),
                            "boundary": "A historical execution with this topology ended without a correct delivery or a recorded product. Check whether evidence, an accessible target and an independent contribution exist here. The cause and alternative outcome remain unknown.",
                        }
                    )
                )
    ver = memory.seal(LIBRARY, records)
    restored = memory.load(LIBRARY, ver)
    if not all(restored[r["id"]] == r for r in records):
        raise ValueError("Experience readback mismatch")
    index = dict(
        revision=ver,
        types=dict(Counter(v["kind"] for v in records)),
        effect=dict(Counter(v["effect"] for v in records)),
        source_versions=read(OLD / "libraries/topologies/freeze.json")["versions"],
        source_scope="discovery repositories only; counterexamples are source-bound observations, not unfavorable effects",
    )
    save(ART / "library.json", index)
    return index


def software_events(path):
    # Read only the top-level event array; versioned file snapshots in the same JSON can be very large.
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        start = re.compile(rb'^  "software_events"\s*:\s*\[', re.M).search(mm)
        if not start:
            raise ValueError("Missing original project event array")
        stop = re.compile(rb"^  \]", re.M).search(mm, start.end())
        if not stop:
            raise ValueError("Unterminated project event array")
        return json.loads(mm[start.end() - 1 : stop.end()])


def replay(ep):
    raw = read(ep / "boundary.json")
    outcomes = raw["outcomes"]
    if raw["opportunities"] != len(outcomes):
        raise ValueError("Incomplete opportunity history")
    projected = [evidence.project_action(v, i) for i, v in enumerate(outcomes, 1)]
    by_tool = {
        (e["actor"], e["origin"]["tool_call_id"]): e["step"]
        for e in projected
        if e["origin"]["tool_call_id"]
    }
    bound = set()
    requests = []
    incoming = {}
    for f in sorted((ep / "api").glob("*/response.json")):
        pay = read(f.with_name("request.json"))["payload"]
        tc = read(f)["choices"][0]["message"].get("tool_calls") or []
        steps = [
            by_tool[(pay["member_id"], t["id"])]
            for t in tc
            if (pay["member_id"], t["id"]) in by_tool
        ]
        if steps:
            bound.update(steps)
            requests.append(dict(**pay, step=min(steps)))
        for m in pay["wire"]["messages"]:
            if (
                m["role"] == "user"
                and isinstance(m.get("content"), str)
                and "public_case_receipt" in m["content"]
            ):
                from hashlib import sha256

                incoming.setdefault(
                    (pay["member_id"], sha256(m["content"].encode()).hexdigest()), []
                ).append(pay["request_id"])
    named = {e["step"] for e in projected if e["tool"] != "no_tool"}
    if named - bound:
        raise ValueError(f"{ep}: named action without its model reply")
    events = software_events(ep / "prepared/world/control/state.json")
    cut = read(ep / "trajectory-start.json")["cut"]
    prev = identity(["archive-entry", cut, events[cut - 1]["sequence"] if cut else 0])
    links = lines(ep / "event-links.jsonl")
    if [x["index"] for x in links] != list(range(cut, len(events))):
        raise ValueError("Missing original event links")
    for x in links:
        ev = events[x["index"]]
        sig = identity(ev)
        prev = identity([prev, sig])
        if (sig, prev) != (x["sha256"], x["chain"]):
            raise ValueError("Changed project event")
    prior = None
    versions = []
    for h in lines(ep / "graph-history.jsonl"):
        if h["predecessor"] != prior:
            raise ValueError("Broken graph predecessor")
        for k, ref in h["refs"].items():
            ob = read(ep / "graph-objects" / (ref + ".json"))
            if ob["kind"] != k or identity(ob["data"]) != ref:
                raise ValueError("Graph identity mismatch")
        prior = h["refs"]
        if not versions or h["version"] != versions[-1]:
            versions.append(h["version"])
    opening = read(ep / "opening-contract.json")["receipt"]
    opening_versions = [
        opening["before"]["version"],
        *[x["graph"]["version"] for x in opening["history"]],
    ]
    chains = evidence.message_chains(outcomes, requests)
    request_steps = {v["request_id"]: v["step"] for v in requests}
    before = []
    for f in sorted((ep / "decisions").glob("*/state.json")):
        state = read(f)
        action = read(f.with_name("decision.json"))
        step = action["opportunity"]
        knowledge = evidence.before_decision(projected[:step], state)
        for actor, record in knowledge["members"].items():
            record["message_evidence_actually_presented"] = [
                v["sequence"]
                for v in chains
                if v["recipient"] == actor
                and any(request_steps[r] <= step for r in v["exact_paid_presentations"])
            ]
        before.append(
            dict(
                key=state["decision_key"],
                source=rel(f),
                source_sha256=digest(f),
                decision_receipt=digest(f.with_name("decision.json")),
                knowledge=knowledge,
                status=action["status"],
                new_version=action.get("version_after"),
                transition_versions=list(
                    range(action["version_before"] + 1, action["version_after"] + 1)
                )
                if action.get("version_after") is not None
                else [],
            )
        )
    complete = set(versions) | set(opening_versions)
    for dec in before:
        if dec["transition_versions"] and not all(
            v in complete for v in dec["transition_versions"]
        ):
            # Dynamic operation receipts include the actual ordered native operations; intermediate
            # states are only certified when the runtime persisted their graph objects.
            dec["intermediate_snapshots"] = "not_all_stored"
    delivered = []
    for r in lines(ep / "case-receipt-audit.jsonl"):
        if r["status"] != "routed":
            continue
        presented = [
            dict(member=v["member"], requests=incoming.get((v["member"], v["sha256"]), []))
            for v in r["messages"]
        ]
        delivered.append(
            dict(
                id=r["summary"]["id"],
                tree=r["summary"]["tree"],
                group=r["summary"]["group"],
                presented=presented,
            )
        )
    stream = lines(ep / "actor/case-stream.jsonl")
    inbox = lines(ep / "case-inbox.jsonl")
    anchors = {(r["member"], r["call"], r["tree"], r["seq"]): r for r in stream}
    for row in inbox:
        source = anchors[(row["member"], row["call"], row["tree"], row["seq"])]
        if any(row[k] != source[k] for k in ("head", "status", "node", "source", "observed")):
            raise ValueError("Unbound public case observation")
    return dict(
        root=rel(ep),
        boundary_sha256=digest(ep / "boundary.json"),
        opportunities=len(projected),
        model_bound_named_actions=len(bound),
        project_events=len(links),
        project_chain=prev,
        three_graph_replay=True,
        committed_graph_versions=versions,
        opening_operation_versions=opening_versions,
        opens_and_decisions=before,
        refusals=[e for e in projected if e["status"] == "refused"],
        cases=len(inbox),
        case_original=dict(
            source=rel(ep / "actor/case-stream.jsonl"),
            sha256=digest(ep / "actor/case-stream.jsonl") if stream else None,
            published_sha256=digest(ep / "case-inbox.jsonl") if inbox else None,
            statuses=Counter(v["status"] for v in inbox),
        ),
        case_delivery=delivered,
        messages=chains,
        action_sources=[
            dict(id=e["id"], actor=e["actor"], tool=e["tool"], origin=e["origin"])
            for e in projected
        ],
    )


def sdk_and_gate():
    import tempfile
    import check_membership_v247 as fixture
    import run_managed_coding as managed
    from proworksim.software_fixed_organization_clone_v131 import clone_function
    from proworksim.software_graph_execution_v230 import CALL_BOUND
    from run_dynamic_panel_v248 import Signals
    import run_adaptation_pilot_v279 as pilot

    def control(w, rt, folder):
        obs = managed.Observer(None, "coverage", "O2")
        req = [dict(id=x, exact_public_quote=x) for x in w.dynamic()["work"]["work_root"]["scope"]]
        obs.attach(
            w,
            rt,
            dict(instance_id="control", requirements=req),
            folder,
            Signals(),
            dict(instance_id="control", problem_statement="upstream then downstream"),
        )
        pk = dict(
            task="control",
            issue="upstream then downstream",
            base_commit="fixture",
            obligations=req,
            code=[],
            relations=[],
            confirmed_prerequisites=[
                dict(id="D1", upstream_obligation=req[0]["id"], downstream_obligation=req[1]["id"])
            ],
            candidate_member=dict(eligible=True),
            team_tokens=5_000_000,
        )
        p = design.simple(pk)
        p["ownership"][req[1]["id"]] = "P2"
        q = deepcopy(p["packages"][0])
        q.update(id="P2", owner=design.native.B)
        p["packages"].append(q)
        p["dependencies"] = [
            dict(
                upstream="P1",
                downstream="P2",
                kind="must_wait",
                evidence="D1",
                unlock_or_coordinate_when="The upstream product is available",
            )
        ]
        p["packages"][0]["contributors"] = [
            dict(
                member=design.native.C,
                role="diagnose",
                purpose="Provide independent source diagnosis to the owner",
            )
        ]
        p.update(
            first_turns=[design.native.C],
            join=dict(
                distinct_work="Independent diagnosis",
                recipient=design.native.A,
                exit_after="Owner receives the finding",
            ),
        )
        w.freeze_worker_graph()
        a = design.activate(w, rt, pk, p)
        if design.activate(w, rt, pk, p) != a:
            raise ValueError("Opening not idempotent")
        for m, brief in a["briefs"].items():
            rt.policies[m].conversation.send_message(json.dumps(brief))
        rt.select_next()
        out = rt.step()
        if (
            out["worker_id"] != design.native.C
            or not out["response"]["ok"]
            or a["receipt"]["newcomer"]["reserved_tokens"] != CALL_BOUND
        ):
            raise ValueError("Missing funded real SDK action")
        return dict(receipt=a, first_action=evidence.project_action(out, 1), provider_calls=0)

    with tempfile.TemporaryDirectory() as tmp:
        sdk = clone_function(
            fixture.exercise, {**vars(fixture), "install": pilot.stream.managed.workflow.install}
        )(
            Path(tmp),
            graph_control=control,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=managed.workflow.Execution,
        )
    save(ART / "sdk.json", sdk)
    return sdk


if __name__ == "__main__":
    command = sys.argv[1]
    freeze()
    if command == "library":
        print(build_library()["types"])
    elif command == "sdk":
        sdk_and_gate()
    elif command == "replay":
        for row in read(PILOT / "results.json")["rows"]:
            result = replay(ROOT / row["source"] / "episode")
            save(ART / "replay" / row["arm"] / (row["task"] + ".json"), result)
