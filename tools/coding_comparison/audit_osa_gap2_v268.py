"""Reconcile both v268 failures with their actual worker/OSA wires and public receipts."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from jsonschema import Draft202012Validator, ValidationError
from audit_gap3_trajectories_v267 import A, B, message_contains, receipt, transactions
from run_osa_gap3_v268 import ART, ROOT, previous
from proworksim import software_assignment_policy as policy, software_work_scope as scope
from proworksim.software_organization_world_v211 import EDIT_TOOLS

read = previous.read


def compilation(state, answer):
    try:
        policy.compile_choice(state, answer)
    except (ValidationError, ValueError, KeyError, TypeError) as error:
        return error.message if isinstance(error, ValidationError) else str(error)
    return "accepted"


def inspect_decision(folder, frames):
    state, trace, result = [
        read(folder / name) for name in ("state.json", "assessment.json", "decision.json")
    ]
    for entry in trace:
        if entry["phase"] == "controller_abstention":
            continue
        frame = frames[entry["phase"]]
        if frame["reply"] != entry.get("reply") or frame["parse_error"] != entry.get("error"):
            raise ValueError("Recorded provider decision differs from controller input")
    draft = frames["draft"]
    answer = draft["reply"]
    packet = json.loads(draft["wire"]["messages"][-1]["content"])
    schema = draft["wire"]["tools"][0]["function"]["parameters"]
    choice = (answer or {}).get("choice")
    out = dict(
        step=int(folder.name),
        tokens_before_decision=state["resources"]["available_tokens"],
        initial=result["initial_choice"],
        disposition=result["status"],
        fallback=result["fallback_stage"],
        fallback_findings=result["fallback_findings"],
        menu_size=len(packet["choices"]),
        scope_choices=[
            key
            for key, c in packet["choices"].items()
            if any(op["operation"] == "SCOPE_WORK" for op in c["operations"])
        ],
        draft_parse_error=draft["parse_error"],
        initial_missing_cost_or_product=(
            sorted({"cost", "product"} - answer.keys()) if choice in state["candidates"] else []
        ),
        draft_schema_valid=Draft202012Validator(schema).is_valid(answer),
        draft_controller_check=compilation(state, answer) if answer is not None else None,
        raw_phases={phase: frame["response_file"] for phase, frame in frames.items()},
        state_receipt=receipt(folder / "state.json"),
    )
    change = state["candidates"].get(choice)
    repair = frames.get("targeted_repair")
    if change and repair and result["fallback_stage"] == "repair_validation":
        repaired = {**answer, **repair["reply"]}
        product = repaired.get("product")
        if product and product["receiver"] != change["consumer"]:
            corrected = {**repaired, "product": {**product, "receiver": change["consumer"]}}
            out["receiver_control"] = dict(
                producer=change["producer"],
                consumer=change["consumer"],
                emitted=product["receiver"],
                original=compilation(state, repaired),
                change_only_receiver=compilation(state, corrected),
            )
    critic = frames.get("critic")
    if not critic:
        return out
    spec = critic["wire"]["tools"][0]["function"]["parameters"]
    verdict = critic["reply"]
    fields = spec["properties"]["findings"]["items"]["properties"]["field"]["enum"]
    invalid = [f["field"] for f in verdict["findings"] if f["field"] not in fields]
    out["critic"] = dict(findings=verdict["findings"], invalid_field_names=invalid)
    if invalid and set(invalid) <= {"first_action", "receiver"}:
        normalized = deepcopy(verdict)
        for f in normalized["findings"]:
            if f["field"] in invalid:
                f["field"] = "product"
        out["critic"]["same_findings_top_level_field_valid"] = Draft202012Validator(spec).is_valid(
            normalized
        )
    if choice in out["scope_choices"]:
        cp = json.loads(critic["wire"]["messages"][-1]["content"])["state"]
        c = cp["choices"][choice]
        selected = state["candidates"][choice]
        target = state["project_graph"]["candidate_validation"]["tree_hash"]
        worker = state["execution_access"][selected["producer"]]
        basis = cp["final_test_access_by_producer"][selected["producer"]]
        # Apply the actual source/tool and remaining-opportunity checks at that cut.
        policy.usable(
            state, selected, {"kind": "validation", "source": target, "first_tool": "run_tests"}
        )
        allowed = any(
            target in item["sources"] and "run_tests" in item["tools"] for item in c["first_steps"]
        )
        out["scope_access"] = dict(
            critic_and_draft_choices_match=c == packet["choices"][choice],
            advertised_can_test=basis["can_test_in_own_workspace"],
            worker_workspace=worker["workspace"],
            target_workspace=basis["version"],
            same_contents=bool(target) and worker["workspace_tree"] == target,
            target_tree=target,
            first_steps_offers_exact_tree_test=allowed,
            controller_accepts_test=True,
            granted_if_selected=c["test_access"]["new_file_scopes"],
        )
    return out


def message_at(outcomes, workers, step):
    original = outcomes[step - 1]
    args = original["decision"]["arguments"]
    body = args["body"]
    next_step = next(
        i for i in sorted(workers) if i > step and workers[i]["who"] == args["recipient"]
    )
    return dict(
        sent=step,
        received_sequence=original["response"]["result"]["message_sequence"],
        recipient=args["recipient"],
        next_request=next_step,
        entire_message_in_next_input=message_contains(workers[next_step]["wire"], body),
        body_sha256=sha256(body.encode()).hexdigest(),
        body=body,
    )


def seaborn_receipts(ep, outcomes):
    attempts = [
        (i, o)
        for i, o in enumerate(outcomes, 1)
        if (o.get("decision") or {}).get("action") == "run_tests"
    ]
    steps = [i for i, o in attempts if o["response"]["ok"]]
    refused = [
        dict(
            step=i,
            selection=o["decision"]["arguments"]["selection"],
            reason=o["response"]["error"]["message"],
        )
        for i, o in attempts
        if not o["response"]["ok"]
    ]
    reports, sides = [], {}
    for step, path in zip(
        steps, sorted((ep / "public-test-rpc").glob("*/response.json")), strict=True
    ):
        outer = read(path)
        ex = outer["execution"]
        native = outcomes[step - 1]["response"]["result"]
        assert ex["source_reference"] == native["source_reference"]
        stdout = outer["groups"]["public_repository_tests"]["output"]
        if sha256(stdout.encode()).hexdigest() != ex["stdout_sha256"]:
            raise ValueError("Incomplete recorded stdout")
        (root,) = [
            s for s in ex["test_evidence"]["sessions"] if s["root"] and not s.get("parent_run_id")
        ] or [{}]
        calls = {
            r["nodeid"]: r["outcome"] for r in root.get("test_reports", []) if r["phase"] == "call"
        }
        failed = {k for k, v in calls.items() if v == "failed"}
        detail = {}
        if failed:
            # Map pytest's named traceback sections to the journal. A section is not a causal diagnosis.
            for label, block in re.findall(
                r"^_{3,} ([^\n]+?) _{3,}\n([\s\S]*?)(?=^_{3,} |^={3,} |\Z)", stdout, flags=re.M
            ):
                (node,) = [n for n in failed if n.split("::", 1)[-1].replace("::", ".") == label]
                errors = [line[1:].strip() for line in block.splitlines() if line.startswith("E ")]
                detail[node] = next(line for line in errors if line)
            if detail.keys() != failed:
                raise ValueError("Missing named pytest failure details")
        sides[native["report_event"]["sequence"]] = dict(step=step, failed=detail, calls=calls)
        reports.append(
            dict(
                step=step,
                actor=ex["actor_id"],
                selection=ex["public_test_selection"],
                source=ex["source_reference"],
                counts=ex["counts"],
                receipt=receipt(path),
                first_failure_lines=dict(Counter(detail.values())),
            )
        )
    compared = []
    for folder in sorted((ep / "decisions").iterdir()):
        pair = read(folder / "state.json")["project_graph"].get("test_outcome_comparison")
        if not pair:
            continue
        node = pair["public_pytest_node"]
        earlier, later = [sides[pair[k]["sequence"]] for k in ("earlier", "later")]
        compared.append(
            dict(
                decision=int(folder.name),
                node=node,
                older_step=earlier["step"],
                newer_step=later["step"],
                older_failure=earlier["failed"][node],
                newer_failure=later["failed"][node],
                graph_basis=pair["basis"],
            )
        )
    by_step = {s["step"]: s for s in sides.values()}
    same = (
        by_step[70]["calls"] == by_step[71]["calls"]
        and by_step[70]["failed"] == by_step[71]["failed"]
    )
    return dict(
        tests=reports,
        refused_tests=refused,
        graph_comparisons=compared,
        v9_and_peer_v1_scaling_identical=same,
        v7_and_peer_v1_scales_cases_identical=by_step[43]["calls"] == by_step[83]["calls"],
    )


def django_evidence(ep, outcomes, workers, strategy):
    state = read(ep / "decisions/0028/state.json")
    work = state["organization_graph"]["work"]
    base = read(ep / "actor/initial-tree.json")
    # Only the three read methods used by file_request; use the recorded owner and real baseline.
    view = SimpleNamespace(
        dynamic=lambda: {"work": work},
        _task=work.__getitem__,
        _bundle=lambda owner, baseline: (None, None, base),
    )
    req = outcomes[27]["response"]["result"]["strategy_request"]
    text = req["needed_change"]
    assert text.startswith("Grant ")
    original = scope.file_request(view, req)
    renamed = scope.file_request(view, {**req, "needed_change": "Assign " + text[len("Grant ") :]})
    worker, paths = renamed
    explicit = scope.file_request(view, {**req, "file_scope": {"worker": worker, "paths": paths}})
    replay = read(ART / "django-public-replay.json")["runs"]
    before, after = replay[:2]
    assert before["selection"] == after["selection"]
    binding = outcomes[57]["response"]["result"]
    last = read(ep / "decisions/0060/assessment.json")[0]["reply"]["current_path"]
    wire = strategy[60]["draft"]["wire"]
    packet = json.loads(wire["messages"][-1]["content"])
    public_text = wire["messages"][-1]["content"]
    fragments = ["django/db/backends/sqlite3/base.py", "UDF", "unfixed", "discriminating"]
    return dict(
        file_request_at_28=dict(
            text=text,
            original=original,
            verb_only=renamed,
            structured_scope=explicit,
            baseline_tree=base["tree"]["tree_sha256"],
        ),
        peer_warning=message_at(outcomes, workers, 42),
        osa_draft_at_60=dict(
            project_fields=list(packet["project"]),
            public_packet_has_text={t: t.lower() in public_text.lower() for t in fragments},
            peer_message_in_full=message_contains(
                wire, outcomes[41]["decision"]["arguments"]["body"]
            ),
        ),
        same_named_outcomes_at_40_and_51=before["replay_named_cases"]
        == after["replay_named_cases"],
        identical_suite_size=len(before["replay_named_cases"]),
        actual_public_binding_at_58={
            k: binding[k]
            for k in ("requirement_id", "public_input", "expected_result", "semantic_coverage")
        },
        semantic_status_at_60=read(ep / "decisions/0060/state.json")["project_graph"][
            "candidate_validation"
        ]["semantic_status"],
        advice_at_60=last,
        advice_presented_at_62=message_contains(workers[62]["wire"], last["next_action"]),
        next_owner_tools=dict(
            edit=sorted(EDIT_TOOLS & set(workers[62]["tools"])),
            can_reopen="reopen_work" in workers[62]["tools"],
        ),
        owner_actions_after_warning=[
            dict(step=n, action=d["action"], path=d["arguments"].get("path"))
            for n, o in enumerate(outcomes, 1)
            if n > 42 and o["worker_id"] == A and (d := o.get("decision"))
        ],
    )


def audit(row):
    ep = ROOT / row["episode"]
    b = read(ep / "boundary.json")
    outcomes = b["outcomes"]
    cuts, workers, strategy, charges, physical = transactions(ep, outcomes)
    cost = sum(v.total() for v in charges.values())
    assert (cost, physical.total()) == (
        row["usage"]["usage"]["total_tokens"],
        row["usage"]["usage"]["calls"],
    )
    decisions = [inspect_decision(folder, strategy[step]) for step, folder in sorted(cuts.values())]
    peer = [w for w in workers.values() if w["who"] == B]
    data = dict(
        task=row["task"],
        score=row["endpoints"]["code"]["resolved"],
        status=row["termination"],
        official_receipt=row["official_code"]["path"],
        patch_receipt=receipt(ep.parent / "locked.patch"),
        trace_receipt=receipt(ep / "boundary.json"),
        total_tokens=cost,
        calls=physical,
        role_tokens=row["usage"]["role_tokens"],
        formal_work_products=row["products"],
        peer_opportunities=len(peer),
        peer_requests_with_edit=sum(bool(EDIT_TOOLS & set(w["tools"])) for w in peer),
        initial_outcomes=dict(Counter(d["initial"] for d in decisions)),
        dispositions=dict(Counter(d["disposition"] for d in decisions)),
        decisions=decisions,
    )
    if "seaborn" in row["task"]:
        rejected = [
            {
                k: r["rejected_reservation"][k]
                for k in (
                    "input_token_reservation",
                    "output_token_reservation",
                    "token_reservation",
                )
            }
            | {"worker": r["member"]}
            for r in b["team_budget"]["model"]["records"].values()
            if r["status"] == "admission_rejected"
        ]
        data.update(
            seaborn_receipts(ep, outcomes),
            peer_design=message_at(outcomes, workers, 18),
            ending=dict(
                tokens_left=5_000_000 - cost,
                step83=dict(charges[83]),
                step84=dict(charges[84]),
                rejected=rejected,
            ),
        )
    else:
        data.update(django_evidence(ep, outcomes, workers, strategy), tokens_left=5_000_000 - cost)
    return data


if __name__ == "__main__":
    results = read(ART / "results.json")
    failures = [r for r in results["rows"] if r["endpoints"]["code"]["resolved"] is False]
    if {r["task"] for r in failures} != {"mwaskom__seaborn-3069", "django__django-11138"}:
        raise ValueError("Unexpected panel")
    previous.save(
        ART / "failure-trajectory-audit.json",
        dict(
            model_calls=0,
            official_scores_changed=0,
            source=receipt(ART / "results.json"),
            cases=[audit(r) for r in failures],
        ),
    )
