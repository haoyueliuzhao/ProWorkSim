"""Read-only reconstruction of opening validation and submission opportunities on the v297 panel."""

from copy import deepcopy
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import ValidationError
from prepare_experience25_v295 import ROOT, DEST as OLD, GEN as OLD_GEN, opening, read
from prepare_initial_panel_v266 import save

BATCH = "osa-original25-online-v297"
GEN = OLD_GEN.parent / BATCH / "OE"
DEST = ROOT / "artifacts" / BATCH
SIGNER = opening.A


def ref(path):
    return str(path.relative_to(ROOT))


def check(packet, plan):
    try:
        opening.compile_proposal(packet, plan)
    except (ValueError, ValidationError, KeyError, TypeError) as exc:
        return opening.repair_hint(exc)
    return None


def audit_opening(root, packet):
    saved = read(root / "opening.json")
    stages = []
    for stage in saved["raw"]["phases"]:
        (file,) = (root / "opening-api" / stage).glob("api/*/response.json")
        wire = read(file.with_name("request.json"))["payload"]["wire"]
        body = json.loads(wire["messages"][-1]["content"])
        feedback = body.get("native_validation_error")
        if stage == "repair":
            assert feedback == stages[-1]["error"]
        assert body.get("original", body)["public_state"] == packet
        result = read(file)
        choice = result["choices"][0]
        (call,) = choice["message"]["tool_calls"]
        assert call["function"]["name"] == "submit_initial_graph"
        plan = None
        try:
            plan = json.loads(call["function"]["arguments"])
            error = check(packet, plan)
        except json.JSONDecodeError as exc:
            error = opening.repair_hint(exc)
        row = dict(
            stage=stage,
            file=ref(file),
            error=error,
            received_feedback=feedback,
            finish=choice["finish_reason"],
            output_tokens=result["usage"]["completion_tokens"],
            max_output=wire["max_tokens"],
        )
        if plan is None:
            raw_file = file.with_name("http_response.raw")
            raw = read(raw_file)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            physical = read(file.with_name("http_request.raw"))
            assert raw == call["function"]["arguments"]
            row.update(raw_file=ref(raw_file), argument_tail=raw[-20:], stop=physical.get("stop"))
        if plan is not None:
            waits = [e for e in plan.get("relations", []) if e.get("kind") == "must_wait"]
            row.update(
                packages=[
                    {
                        k: q.get(k)
                        for k in (
                            "id",
                            "owner",
                            "reviewer",
                            "support",
                            "accountable_for",
                            "requirement_refs",
                        )
                    }
                    for q in plan["packages"]
                ],
                waits=waits,
                reason_length=len(plan.get("reason", "")),
            )
            if error == "Blocking dependencies require confirmed public evidence":
                alt = deepcopy(plan)
                for edge in alt["relations"]:
                    if edge["kind"] == "must_wait":
                        edge["kind"] = "coordinate"
                row["coordination_only_error"] = check(packet, alt)
        stages.append(row)
    assert (stages[-1]["error"] is None) == (saved["status"] == "model_valid")
    return dict(
        status=saved["status"], confirmed=len(packet["confirmed_prerequisites"]), phases=stages
    )


def public_windows(root):
    """Count only physical signer requests with an explicit current readiness in the last observation."""
    rows = []
    attempted = []
    for f in (root / "episode/api").glob("*/request.json"):
        d = read(f)
        q = d["payload"]
        w = q["wire"]
        if q.get("member_id") != SIGNER or not w.get("tools"):
            continue
        answer = read(f.with_name("response.json"))["choices"][0]["message"]
        for call in answer.get("tool_calls", []):
            if call["function"]["name"] == "submit_integration":
                attempted.append(
                    dict(request=q["request_id"], file=ref(f.with_name("response.json")))
                )
        try:
            packet = json.loads(w["messages"][-1]["content"])
        except (ValueError, TypeError):
            continue
        if not isinstance(packet, dict):
            continue
        obs = packet.get("observation") or (packet.get("observation_delta") or {}).get(
            "changed", {}
        )
        ready = obs.get("delivery_readiness")
        if not isinstance(ready, dict) or "ready_to_submit" not in ready:
            continue
        menu = {t["function"]["name"] for t in w["tools"]}
        actions = [c["function"]["name"] for c in answer.get("tool_calls", [])]
        final_ref = (ready.get("final_identity") or {}).get("source_reference")
        rows.append(
            dict(
                request=q["request_id"],
                file=ref(f),
                time=d["time"],
                source=final_ref,
                ready=ready["ready_to_submit"],
                explicit=ready.get("explicit_submission_available"),
                submit_tool="submit_integration" in menu,
                state=ready["state"],
                gaps=ready.get("gaps", []),
                suggested=[(x.get("actor"), x.get("tool")) for x in ready.get("next_actions", [])],
                local_hint=(packet.get("delivery_gap") or {}).get("next_tool"),
                check_count=(
                    ready.get("final_validation", {}).get("public_failure_summary") or {}
                ).get("open_count"),
                version_checks="next_version_checks" in packet,
                pseudo_targets=[
                    n["node"]
                    for n in (packet.get("next_version_checks") or {}).get("named_checks", [])
                    if n["node"].startswith("@selection/")
                ],
                requested_reviews=[
                    dict(
                        task=p["task_id"],
                        reviewer=p.get("reviewer"),
                        required=p.get("independent_review_required"),
                    )
                    for p in ready.get("package_chain", {}).get("packages", [])
                    if "independent_current_review" in p["missing"]
                ],
                available_reported=(obs.get("team_model_budget") or {}).get("available_tokens"),
                actions=actions,
            )
        )
    return sorted(rows, key=lambda v: v["time"]), sorted(attempted, key=lambda v: v["request"])


def tools(root):
    rows = []
    path = root / "episode/runtime/experience.jsonl"
    with path.open() as f:
        for line in f:
            if '"tool_call"' not in line:
                continue
            r = json.loads(line)
            if r["kind"] != "tool_call":
                continue
            q = r["payload"]
            ans = q.get("response") or {}
            result = ans.get("result") or {}
            if not isinstance(result, dict):
                result = {}
            error = ans.get("error") or {}
            rows.append(
                dict(
                    step=int(q["opportunity_id"].rsplit("-", 1)[1]),
                    actor=r.get("worker_id"),
                    name=q["action"],
                    ok=ans.get("ok"),
                    error=error.get("message") if isinstance(error, dict) else str(error),
                    passed=result.get("passed"),
                    version=result.get("source_reference"),
                    patch=result.get("patch_id") or q.get("arguments", {}).get("patch_id"),
                    task=q.get("arguments", {}).get("task_id"),
                )
            )
    return rows


def audit_episode(root):
    ep = read(root / "endpoints.json")
    final = ep["code"]["source_reference"]
    w, attempted = public_windows(root)
    t = tools(root)
    opportunities = [
        v for v in w if v["ready"] and v["submit_tool"] and v["source"] == final and not v["gaps"]
    ]
    relevant = {
        "fix_patch",
        "integrate_patch",
        "run_tests",
        "run_patch_review_tests",
        "complete_work",
        "complete_evidence",
        "submit_integration",
        "handoff_patch",
        "reopen_work",
        "org_review_patch",
    }
    last_budget = {}
    diagnostics = []
    for line in (root / "episode/runtime/experience.jsonl").open():
        if not any(k in line for k in ('"delivery_budget_v273"', '"model_format_error"')):
            continue
        event = json.loads(line)
        payload = event["payload"]
        if event["kind"] == "delivery_budget_v273":
            last_budget = payload
        if event["kind"] == "model_format_error" and payload.get("worker_id") == SIGNER:
            failure = ((payload.get("parse_diagnostics") or {}).get("adapter_parser") or {}).get(
                "failure"
            ) or {}
            diagnostics.append(
                dict(
                    step=payload["opportunity_id"].rsplit("-", 1)[-1],
                    stage=failure.get("stage"),
                    reason=failure.get("reason"),
                    field=failure.get("field_path"),
                )
            )
    g = read(root / "generation-status.json")
    return dict(
        file=ref(root),
        code=ep["code"]["resolved"],
        delivery=ep["delivery"]["resolved"],
        delivery_disposition=ep["delivery"]["status"],
        signer_submit_intents=attempted,
        signer_format_rejections=diagnostics,
        last_budget=last_budget,
        source=final,
        termination=g.get("termination"),
        tokens=g["logical_tokens"],
        explicit_observations=len(w),
        ready_final=opportunities,
        ready_other_count=sum(
            bool(v["ready"] and v["submit_tool"] and not v["gaps"] and v["source"] != final)
            for v in w
        ),
        submit_calls=[v for v in t if v["name"] == "submit_integration"],
        last_signer=w[-1:],
        last_actions=[v for v in t if v["name"] in relevant][-8:],
        public_green_on_final=[
            v
            for v in t
            if v["name"] in ("run_tests", "run_patch_review_tests")
            and v["ok"]
            and v["passed"] is True
            and v["version"] == final
        ],
        same_window_signals=[
            dict(
                request=v["request"],
                state=v["state"],
                hint=v["local_hint"],
                suggested=v["suggested"],
                file=v["file"],
            )
            for v in w
            if v["state"] == "PUBLIC_FAILURES_NEED_REVIEW"
            and v["local_hint"] in ("complete_work", "submit_integration")
        ],
    )


def submit_parameters(attempt):
    response = ROOT / attempt["file"]
    request = read(response.with_name("request.json"))["payload"]["wire"]
    (call,) = read(response.with_name("http_response.raw"))["choices"][0]["message"]["tool_calls"]
    schema = next(
        t["function"] for t in request["tools"] if t["function"]["name"] == "submit_integration"
    )
    # The native parser rejects duplicate keys. Retain *both* occurrences for the audit.
    pairs = json.loads(call["function"]["arguments"], object_pairs_hook=list)
    entries = []
    for name, value in pairs:
        if name == "failure_disposition":
            obj = dict(value)
            entries.append(
                dict(
                    groups=obj.get("groups"),
                    reason_length=len(obj["reason"]),
                    evidence_sequence=obj.get("evidence_sequence"),
                )
            )
    current = json.loads(request["messages"][-1]["content"])["observation"]["delivery_readiness"]
    visible_groups = current["final_validation"]["public_failure_summary"]["open_group_ids"]
    feedback = [
        m["content"]
        for m in request["messages"]
        if m["role"] == "user"
        and "parse_diagnostics" in m.get("content", "")
        and "maxLength" in m["content"]
        and "failure_disposition" in m["content"]
    ]
    return dict(
        request=attempt["request"],
        original=ref(response.with_name("http_response.raw")),
        schema=schema,
        top_level_keys=[k for k, _ in pairs],
        dispositions=entries,
        open_groups=visible_groups,
        message_length=next(len(v) for k, v in pairs if k == "message"),
        feedback_contains_length_path=any(
            '"field_path": ["failure_disposition", "reason"]' in f for f in feedback
        ),
        feedback_contains_600=any("600" in f for f in feedback),
    )


def run():
    rows = {}
    for t in read(DEST / "results.json")["rows"]:
        task = t["task"]
        root = GEN / task
        row = dict(
            previous=t["historical"],
            current=t["current"],
            opening=audit_opening(root, read(OLD / "inputs" / (task + ".json"))),
        )
        row["old_opening"] = read(OLD_GEN / "OE" / task / "opening.json")["status"]
        if t["current"] == {"code": True, "delivery": False}:
            row["new_trace"] = audit_episode(root)
            row["old_trace"] = audit_episode(OLD_GEN / "OE" / task)
        if t["current"]["delivery"]:
            row["delivered_control"] = dict(
                submit_calls=[x for x in tools(root) if x["name"] == "submit_integration"]
            )
        rows[task] = row
    out = DEST / "fallback-delivery-audit.json"
    params = [
        submit_parameters(v)
        for v in rows["psf__requests-2317"]["new_trace"]["signer_submit_intents"]
    ]
    save(out, dict(paid_calls=0, tasks=rows, requests_2317_submission_parameters=params))
    print(ref(out), len(rows))


if __name__ == "__main__":
    run()
