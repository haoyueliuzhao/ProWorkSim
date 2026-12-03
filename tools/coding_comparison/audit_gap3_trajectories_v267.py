"""Read-only postmortem on the three v267 full-task trajectories and their single-agent references."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tools")]
from proworksim import software_assignment_policy as policy
from proworksim.software_context_builder_v230 import identity
from proworksim.software_evidence_v262 import World as EvidenceWorld
from proworksim.software_public_test_history import root_pytest_nodes
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_organization_world_v211 import EDIT_TOOLS
from proworksim.software_osa_events_v264 import Events
from proworksim.software_osa_decision_v263 import parse as parse_strategy_response
from proworksim.storage import Store
from proworksim.tool_outcomes import ToolRejection
from verified25_provider import RUN

ART = ROOT / "artifacts/osa-gap3-v267"
A, B = "member_001", "member_002"


def read(path):
    return json.loads(path.read_bytes())


def receipt(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=sha256(path.read_bytes()).hexdigest())


def message_contains(wire, phrase):
    """Search incoming text and up to three JSON string-escaping layers; exclude the actor's own replies."""
    if not phrase:
        return False
    variants = {phrase}
    for _ in range(3):
        variants |= {json.dumps(s, ensure_ascii=False)[1:-1] for s in variants}
    return any(
        isinstance(m.get("content"), str) and any(s in m["content"] for s in variants)
        for m in wire["messages"]
        if m["role"] in {"user", "system", "tool"}
    )


def transactions(ep, outcomes):
    """Match paid role/step, the actual provider-bound wire, the reply ID and native tool result."""
    manifests = {}
    for f in (ep / "telemetry").glob("*/*/manifest.json"):
        meta = read(f)
        if meta.get("request_id"):
            manifests[meta["request_id"]] = meta
    cuts = {}
    for folder in sorted((ep / "decisions").glob("*")):
        state = read(folder / "state.json")
        cuts[state["decision_key"]] = (int(folder.name), folder)
    workers = {}
    strategies = defaultdict(dict)
    charges = defaultdict(Counter)
    physical = Counter()
    for area in ("api", "osa-api"):
        for f in (ep / area).glob("*/response.json"):
            response = read(f)
            request = read(f.with_name("request.json"))
            payload = request["payload"]
            wire = payload["wire"]
            rid = payload["request_id"]
            who = payload["member_id"]
            usage = response["usage"]
            if area == "osa-api":
                key, phase = rid.rsplit(":", 2)[-2:]
                step = cuts[key][0]
                assert phase not in strategies[step]
                # A paid text-only reply is part of the trace even when the controller rejects it.
                try:
                    parsed, parse_error = parse_strategy_response(response), None
                except (ValueError, TypeError, KeyError) as error:
                    parsed, parse_error = None, str(error)
                strategies[step][phase] = dict(
                    wire=wire, id=rid, reply=parsed, parse_error=parse_error,
                    response_file=str(f.relative_to(ROOT)),
                )
                role = "osa"
            else:
                m = manifests[rid]
                assert m["shown_wire"] == identity(wire) and m["actor"] == who
                step = int(m["opportunity"].rsplit("-", 1)[1])
                role = payload["usage_id"]
                if role == "agent":
                    out = outcomes[step - 1]
                    assert out["worker_id"] == who and step not in workers
                    d = out.get("decision") or {}
                    ids = [
                        c["id"] for c in response["choices"][0]["message"].get("tool_calls") or []
                    ]
                    if d.get("model_tool_call_id"):
                        assert d["model_tool_call_id"] in ids
                    workers[step] = dict(
                        wire=wire,
                        who=who,
                        id=rid,
                        wire_sha256=m["shown_wire"],
                        tools={
                            t["function"]["name"]: t["function"]["parameters"]
                            for t in wire["tools"]
                        },
                    )
            charges[step][role] += usage["total_tokens"]
            physical[{"agent": "worker", "osa": "osa", "condenser": "history_summary"}[role]] += 1
    return cuts, workers, strategies, charges, physical


def judge_decisions(cuts, workers, strategy_calls, outcomes):
    decisions = []
    for key, (step, folder) in cuts.items():
        state = read(folder / "state.json")
        proposal = read(folder / "proposal.json")
        trace = read(folder / "assessment.json")
        decision = read(folder / "decision.json")
        frames = strategy_calls[step]
        draft_wire = frames["draft"]["wire"]
        packet = json.loads(draft_wire["messages"][-1]["content"])
        req = outcomes[step - 1]["decision"]["arguments"]
        reason_text = (
            req.get("body")
            or req.get("message")
            or (req.get("organization_request") or {}).get("blocker")
        )
        desc = state["project_graph"]["trigger"]
        p = dict(
            step=step,
            status=decision["status"],
            key=key,
            source_tool=outcomes[step - 1]["decision"]["action"],
            trigger=desc["type"],
            trigger_package_field=desc.get("task"),
            request_id=desc.get("request"),
            channel_request_detail_in_project="channel_requests" in packet["project"],
            organization_request_detail_in_project="organization_requests" in packet["project"],
            trigger_body_literal_in_draft=message_contains(draft_wire, reason_text),
            choice_count=len(packet["choices"]),
            candidate_operations=sorted(
                {o["operation"] for c in packet["choices"].values() for o in c["operations"]}
            ),
            phases=[z["phase"] for z in trace],
            attempts=[],
        )
        current = {}
        for stage in trace:
            label = stage["phase"]
            if label not in ("draft", "targeted_repair"):
                continue
            reply = stage["reply"]
            assert frames[label]["reply"] == reply
            current.update(reply)
            choice = current.get("choice")
            chosen = packet["choices"].get(choice)
            reqwire = frames[label]["wire"]
            attempt = dict(
                phase=label,
                choice=choice,
                physical_reply_schema_valid=Draft202012Validator(
                    reqwire["tools"][0]["function"]["parameters"]
                ).is_valid(reply),
            )
            if chosen and "product" in current:
                source = current["product"]["source"]
                first = current["product"]["first_tool"]
                attempt.update(
                    first=first,
                    source=source,
                    kind=current["product"]["kind"],
                    producer=chosen["producer"],
                    source_listed=source in chosen["source_ids"],
                    tool_listed=first in chosen["possible_first_tools"],
                )
            try:
                policy.compile_choice(state, current)
            except (ValueError, KeyError, TypeError) as e:
                attempt.update(accepted_by_compiler=False, reason=str(e).splitlines()[0])
            else:
                attempt["accepted_by_compiler"] = True
            attempt["route"] = choice if choice in {"KEEP", "ABSTAIN"} else "CHANGE"
            p["attempts"].append(attempt)
        p["controller_fallback"] = trace[-1]["phase"] == "controller_abstention"
        if p["controller_fallback"]:
            p["unresolved"] = [x["reason"] for x in trace[-1].get("unresolved") or []]
        if decision["status"] == "KEEP":
            path = proposal["current_path"]
            actor = path["actor"]
            later = [(s, w) for s, w in workers.items() if s > step and w["who"] == actor]
            p["keep"] = dict(
                actor=actor,
                next_action=path["next_action"],
                reevaluate=proposal["reevaluate"]["trigger"],
                subsequent_actor_requests=sorted(s for s, _ in later),
                next_action_present_in=sorted(
                    s for s, w in later if message_contains(w["wire"], path["next_action"])
                ),
                reevaluation_present_in=sorted(
                    s
                    for s, w in later
                    if message_contains(w["wire"], proposal["reevaluate"]["trigger"])
                ),
            )
        if decision["status"] == "CHANGE":
            plan = proposal["product"]
            c = state["candidates"][proposal["choice"]]
            later = sorted((s, w) for s, w in workers.items() if s > step)
            p["change"] = dict(
                producer=c["producer"],
                receiver=c["consumer"],
                source=plan["source"],
                kind=plan["kind"],
                first=plan["first_tool"],
                expected=plan["expected"],
                operations=c["operations"],
                received_order_by={
                    m: next(
                        (
                            s
                            for s, w in later
                            if w["who"] == m
                            and message_contains(w["wire"], "Current work order")
                            and message_contains(w["wire"], key)
                        ),
                        None,
                    )
                    for m in (c["producer"], c["consumer"])
                },
                subsequent_producer_steps=[s for s, w in later if w["who"] == c["producer"]],
                publishable_product_steps=[
                    s
                    for s, w in later
                    if w["who"] == c["producer"]
                    and "work_product" in w["tools"]["send_message"]["properties"]
                ],
            )
        decisions.append(p)
    return sorted(decisions, key=lambda d: d["step"])


def public_tests(ep, timeline, outcomes):
    files = sorted((ep / "public-test-rpc").glob("*/response.json"))
    executions = [step for step in timeline if step.get("test_sequence") is not None]
    assert len(files) == len(executions)
    final_receipts = Store(ep / "prepared/world").load()["projects"]["SOFTWARE27"]["software"][
        "membership_v247"
    ]["contract_v262"]["tests"]
    assert set(final_receipts) == {str(s["test_sequence"]) for s in executions}
    tests = []
    for f, rec in zip(files, executions, strict=True):
        raw = read(f)
        ex = raw["execution"]
        o = outcomes[rec["step"] - 1]
        v = o["response"]["result"]
        stored = v["versioned_test"]
        final = final_receipts[str(stored["test_sequence"])]
        assert (
            ex["actor_id"] == rec["actor"]
            and ex["source_reference"] == stored["source_reference"]
            and ex["input_tree_sha256"] == stored["tree_hash"]
            and final["tree_hash"] == stored["tree_hash"]
        )
        assert ex["hidden_evaluator"] is False
        sessions = (ex.get("test_evidence") or {}).get("sessions") or []
        nodes = root_pytest_nodes(
            dict(
                kind="test",
                executed=v["executed"],
                source_reference=ex["source_reference"],
                public_execution=raw,
            )
        )
        report_ids = [
            t["test_id"] for group in raw["groups"].values() for t in group.get("tests", [])
        ]
        tests.append(
            dict(
                step=rec["step"],
                actor=rec["actor"],
                version=ex["source_reference"],
                tree=ex["input_tree_sha256"],
                selection=stored["selection"],
                status=stored["execution_status"],
                counts=v["counts"],
                sequence=stored["test_sequence"],
                semantic_status=stored["semantic_status"],
                bound_claims=stored["requirement_claims"],
                final_semantic_status=final["semantic_status"],
                final_bound_claims=final["requirement_claims"],
                matches_signer_version=v.get("matches_delivery_candidate"),
                receipt_paths=v["test_receipt"]["paths"],
                outer_test_ids=report_ids,
                root_frameworks=[s["framework"] for s in sessions if s["root"]],
                root_pytest_nodes=len(nodes),
                root_pytest_failed=sum(v == "failed" for v in nodes.values()),
                public_sphinx_original_node=nodes.get(
                    "tests/test_domain_py.py::test_info_field_list"
                ),
                public_sphinx_added_node=nodes.get(
                    "tests/test_domain_py.py::test_info_field_list_with_delimited_type"
                ),
                source=receipt(f),
            )
        )
    return tests


def timeline_for(outcomes, workers, charges):
    result = []
    remaining = 5_000_000
    for n, o in enumerate(outcomes, 1):
        who = o["worker_id"]
        d = o.get("decision") or {}
        args = d.get("arguments") or {}
        resp = o.get("response") or {}
        val = resp.get("result") or {}
        error = resp.get("error") or {}
        action = d.get("action")
        spent = sum(charges[n].values())
        remaining -= spent
        r = dict(
            step=n,
            actor=who,
            status=o["status"],
            tool=action,
            api_tokens=dict(charges[n]),
            remaining_tokens_after=remaining,
        )
        if resp:
            r.update(ok=resp.get("ok"), command=resp.get("command_id"))
        if action:
            r["parameters"] = {
                k: args[k]
                for k in (
                    "task_id",
                    "task_ids",
                    "requirement_id",
                    "view",
                    "patch_id",
                    "path",
                    "recipient",
                    "to_member",
                    "selection",
                    "sequence",
                )
                if k in args
            }
        if (w := workers.get(n)) is not None:
            r.update(request=w["id"], wire_sha256=w["wire_sha256"])
            if action:
                r["matches_shown_schema"] = action in w["tools"] and Draft202012Validator(
                    w["tools"][action]
                ).is_valid(args)
        if error:
            r.update(
                rejection=(error.get("rejection") or {}).get("code") or error.get("code"),
                reason=error.get("message"),
            )
            context = (error.get("rejection") or {}).get("context") or {}
            if "available_paths" in context:
                r["available_paths"] = context["available_paths"]
        if val.get("versioned_test") and action in {"run_tests", "run_patch_review_tests"}:
            r["test_sequence"] = val["versioned_test"]["test_sequence"]
        if action in {"send_message", "handoff_patch"}:
            if val.get("message_sequence"):
                route = "peer_message_delivered"
            elif val.get("handoff_sequence"):
                route = "patch_handed_off"
            elif val.get("channel_request") and val.get("delivered") is False:
                route = "channel_pending"
            elif val.get("strategy_request"):
                route = "request_to_osa"
            else:
                route = "other"
            req = val.get("channel_request") or val.get("strategy_request") or {}
            r["route"] = dict(
                outcome=route,
                sequence=val.get("message_sequence") or val.get("handoff_sequence"),
                id=req.get("id"),
                scopes=req.get("tasks") or ([req["task"]] if req.get("task") else []),
            )
        if val.get("source_reference"):
            r["source_version"] = val["source_reference"]
        if action in {"complete_work", "fix_patch", "submit_integration"} and resp.get("ok"):
            r["closing"] = dict(
                patch=val.get("patch_id"),
                test_sequence=val.get("test_sequence"),
                delivery=val.get("delivery_id"),
            )
        result.append(r)
    return result


def trace_messages(outcomes, workers):
    """Markers distinguish original peer text from a subsequent receiver's own claims about it."""
    result = []
    for step, o in enumerate(outcomes, 1):
        d = o.get("decision") or {}
        if d.get("action") not in ("send_message", "handoff_patch"):
            continue
        a = d["arguments"]
        v = (o.get("response") or {}).get("result") or {}
        peer = a.get("recipient") or a.get("to_member")
        body = a.get("body") or a.get("message")
        if peer not in (A, B) or not body:
            continue
        starts = sorted((n, w) for n, w in workers.items() if n > step and w["who"] == peer)
        marker = body.strip()[:100]
        # Check the independently proposed technical distinction inside the message, not just its preview.
        probes = (
            "my detection reads the scale stored in `Plotter._scales`",
            "I cannot author the sqlite patch",
            "skip whitespace inside (), [], {}.",
        )
        probes_in_message = {
            fragment: next((n for n, w in starts if message_contains(w["wire"], fragment)), None)
            for fragment in probes
            if fragment in body
        }
        first_preview = next(
            ((n, w) for n, w in starts if message_contains(w["wire"], marker)), None
        )
        first_prefix = None
        if first_preview and probes_in_message:
            lo, hi = len(marker), len(body)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if message_contains(first_preview[1]["wire"], body[:mid]):
                    lo = mid
                else:
                    hi = mid - 1
            first_prefix = lo
        result.append(
            dict(
                step=step,
                sender=o["worker_id"],
                recipient=peer,
                body_sha256=sha256(body.encode()).hexdigest(),
                marker=marker,
                receipt=v.get("message_sequence") or v.get("handoff_sequence"),
                channel_pending=bool(v.get("channel_request")),
                body_characters=len(body),
                first_incoming_original_prefix_chars_for_probed_diagnostics=first_prefix,
                recipient_opened_this_message_at=[
                    i
                    for i, later_outcome in enumerate(outcomes[step:], step + 1)
                    if later_outcome["worker_id"] == peer
                    and (later_outcome.get("decision") or {}).get("action") == "read_work_event"
                    and later_outcome["decision"]["arguments"].get("sequence")
                    == v.get("message_sequence")
                    and v.get("message_sequence") is not None
                ],
                first_specific_fragment_in_incoming=probes_in_message,
                first_marker_in_incoming=first_preview[0] if first_preview else None,
                first_full_text_in_incoming=next(
                    (n for n, w in starts if message_contains(w["wire"], body)), None
                ),
            )
        )
    return result


def terminal_django(ep, b, outcomes, timeline):
    w = object.__new__(EvidenceWorld)
    w.store = Store(ep / "prepared/world")
    w.bundle_cache = BundleCache()
    w.state = w.store.load()
    w.review_risks = []
    ready = w._action_delivery_readiness(A, "SOFTWARE27")
    # Step 84 is a peer search. The final signed-work state still has the version completed at step 83.
    assert timeline[82]["tool"] == "complete_work" and timeline[83]["tool"] == "search_file"
    out = dict(
        ready_to_submit=ready["ready_to_submit"],
        gaps=ready["gaps"],
        next_actions=ready["next_actions"],
        fixed=ready["current_fixed_patch_ids"],
        final_validation=ready["final_validation"],
        remaining_after_83=timeline[82]["remaining_tokens_after"],
        charged_at_84=sum(timeline[83]["api_tokens"].values()),
        remaining_after_84=timeline[83]["remaining_tokens_after"],
        refusals={
            m["member"]: {
                k: m["rejected_reservation"][k]
                for k in (
                    "input_token_reservation",
                    "output_token_reservation",
                    "token_reservation",
                )
            }
            for m in b["team_budget"]["model"]["records"].values()
            if m["status"] == "admission_rejected"
        },
    )
    args = {
        **outcomes[51]["decision"]["arguments"],
        "requirement_id": "scope_1",
        "check_path": "tests/backends/tests.py",
    }
    ev = next(e for e in w.state["software_events"] if e["sequence"] == args["test_sequence"])
    files = w._bundle(B, reference=ev["source_reference"])[2]["files"]
    assert args["check_path"] in files
    try:
        w._check_arguments(B, args)
    except ToolRejection as exc:
        out["corrected_path_control"] = dict(
            receipt=args["test_sequence"],
            requirement=args["requirement_id"],
            existing_path=args["check_path"],
            actual_dotted_labels=ev["public_test_selection"]["targets"],
            rejection=exc.rejection["code"],
            available=exc.rejection["context"]["available_paths"],
        )
    else:
        raise ValueError("The recorded Django path mismatch no longer reproduces")
    return out


def gate_control(outcomes, timeline):
    # Reuse only original commands in the quiet, pre-edit Django window; inject one registry condition.
    quiet = [(r["step"], outcomes[r["step"] - 1]) for r in timeline if 8 <= r["step"] <= 14]
    a, b = Events(), Events()
    ref = timeline[3]["source_version"]
    base = {"source": ref, "task": "work_root"}
    original = []
    with_order = []
    for n, o in quiet:
        orig = a.observe(n, o, base)
        alt = b.observe(
            n, o, {**base, "unmet_order": {"step": 8, "key": "synthetic-control", "source": ref}}
        )
        if orig:
            original.append((n, orig["type"]))
        if alt:
            with_order.append((n, alt["type"]))
    return dict(
        steps=[s for s, _ in quiet],
        without_recorded_order=original,
        with_synthetic_unfulfilled_order=with_order,
    )


def single_reference(task, path):
    """Locate the original public probe and observed output, never a statement by the model alone."""
    anchors = {
        "mwaskom__seaborn-3069": (
            'p = so.Plot(df, x="a", y="y").plot()',
            "x grid visible: False",
            "ylim inverted: (2.5, -0.5)",
        ),
        "django__django-11138": (
            "timezones.tests.ForcedTimeZoneDatabaseTests db_functions.datetime --parallel 1",
            "Ran 76 tests in",
            "OK (skipped=3)",
        ),
        "sphinx-doc__sphinx-9230": (
            "tests/test_domain_py.py::test_domain_py_field_list -q 2>&1 | tail -4",
            "Observation",
            "1 passed, 7 warnings in 0.34s",
        ),
    }
    log = (path / "worker.log").read_text(errors="replace").splitlines()
    found = []
    for i, line in enumerate(log):
        if anchors[task][0] not in line:
            continue
        end = min(i + 100, len(log))
        middle = next((j for j in range(i + 1, end) if anchors[task][1] in log[j]), None)
        if middle is None:
            continue
        last = next((j for j in range(middle + 1, end) if anchors[task][2] in log[j]), None)
        if last is not None:
            found.append((i, middle, last))
    if not found:
        raise ValueError(f"Missing consecutive OpenHands probe and observation for {task}")
    last = found[-1][-1]
    first = min(start for start, _, end in found if end == last)
    evidence = {
        "mwaskom__seaborn-3069": (
            "xlim (-0.5, 2.5)",
            "x grid visible: False",
            "ylim inverted: (2.5, -0.5)",
        ),
        "django__django-11138": ("Ran 76 tests in", "OK (skipped=3)"),
        "sphinx-doc__sphinx-9230": ("1 passed, 7 warnings in 0.34s",),
    }
    observations = {}
    for fragment in evidence[task]:
        match = next(n for n in range(first, last + 1) if fragment in log[n])
        observations[fragment] = match + 1
    patch = read(path / "prediction.json")["model_patch"]
    return dict(
        command_line=first + 1,
        observation_lines=observations,
        changed_files=re.findall(r"^diff --git a/[^\n]+ b/(.+)$", patch, re.MULTILINE),
    )


def case(row, config):
    ep = ROOT / row["episode"]
    b = read(ep / "boundary.json")
    outcomes = b["outcomes"]
    cuts, workers, osa, charges, physical = transactions(ep, outcomes)
    timeline = timeline_for(outcomes, workers, charges)
    assert sum(sum(k.values()) for k in charges.values()) == row["usage"]["usage"]["total_tokens"]
    tasks = config["requirements"]
    issue = read(Path(config["configuration"]["path"]))["public_task"]["problem_statement"]
    public_tests_rows = public_tests(ep, timeline, outcomes)
    roles = {}
    for actor in (A, B):
        offered = [(s, w["tools"]) for s, w in workers.items() if w["who"] == actor]
        roles[actor] = dict(
            worker_requests=len(offered),
            actual_worker_tokens=sum(
                r["api_tokens"].get("agent", 0) for r in timeline if r["actor"] == actor
            ),
            edit_visible=sum(bool(EDIT_TOOLS & ts.keys()) for _, ts in offered),
            begin_work_visible=sum("begin_work" in ts for _, ts in offered),
            fix_patch_visible=sum("fix_patch" in ts for _, ts in offered),
            strategy_request_visible=sum(
                "organization_request" in ts["send_message"]["properties"] for _, ts in offered
            ),
            work_product_visible=sum(
                "work_product" in ts["send_message"]["properties"] for _, ts in offered
            ),
            public_test_interfaces=sorted(
                {
                    tuple(ts["run_tests"]["properties"]["selection"]["properties"]["kind"]["enum"])
                    for _, ts in offered
                    if "run_tests" in ts
                }
            ),
            actual_edits=sum(
                r.get("ok") is True and r["tool"] in EDIT_TOOLS
                for r in timeline
                if r["actor"] == actor
            ),
            actual_integrations=sum(
                r.get("ok") is True and r["tool"] == "integrate_patch"
                for r in timeline
                if r["actor"] == actor
            ),
        )
    route_counts = Counter(r["route"]["outcome"] for r in timeline if "route" in r)
    edits = Counter(
        (r["parameters"]["path"])
        for r in timeline
        if r.get("ok") and r["tool"] in EDIT_TOOLS and r["parameters"].get("path")
    )
    old = RUN / "generation/r3/OpenHands-Single" / row["task"]
    facts = dict(
        task=row["task"],
        opportunities=len(timeline),
        worker_requests=len(workers),
        physical_requests=dict(sorted(physical.items())),
        roles=roles,
        receipt_counts=route_counts,
        changed_paths=edits,
        requirements=dict(
            ids=[s["id"] for s in tasks],
            quoted_lengths=[len(s["exact_public_quote"]) for s in tasks],
            exactly_issue_title_and_body=[s["exact_public_quote"].strip() for s in tasks]
            == [s.strip() for s in issue.split("\n", 1)],
            review_risks=config.get("review_risks", []),
        ),
        decisions=judge_decisions(cuts, workers, osa, outcomes),
        messages=trace_messages(outcomes, workers),
        tests=public_tests_rows,
        timeline=timeline,
        historical_openhands=single_reference(row["task"], old),
        source_receipts=[
            receipt(f)
            for f in (
                ep / "boundary.json",
                ep / "assignment-ledger.json",
                ep / "result.json",
                ep.parent / "locked.patch",
                old / "prediction.json",
                old / "worker.log",
            )
        ],
    )
    assert sum(facts["physical_requests"].values()) == row["usage"]["usage"]["calls"]
    if row["task"] == "django__django-11138":
        facts["terminal"] = terminal_django(ep, b, outcomes, timeline)
        facts["stall_control"] = gate_control(outcomes, timeline)
    return facts


def main():
    rows = read(ART / "results.json")["rows"]
    configs = {r["instance_id"]: r for r in read(ART / "protocol.json")["rows"]}
    facts = [case(r, configs[r["task"]]) for r in rows]
    audit = dict(
        method="Offline native actions, matching physical request/response and published-candidate records. Numbers of opportunities, worker requests, controller decisions and physical API calls are distinct. Prior evidence copied into multiple requests is not multiple discoveries. No paid API, regenerated candidate, grader invocation or production change.",
        source=receipt(ART / "results.json"),
        replay_sources=[
            receipt(ROOT / "src" / "proworksim" / filename)
            for filename in (
                "software_assignment_contract.py",
                "software_assignment_policy.py",
                "software_evidence_v262.py",
                "software_osa_events_v264.py",
                "software_workflow_v261.py",
                "software_organization_patch_v247.py",
            )
        ],
        cases=facts,
    )
    (ART / "trajectory-audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        [(r["task"], r["opportunities"], r["worker_requests"], len(r["decisions"])) for r in facts]
    )


if __name__ == "__main__":
    main()
