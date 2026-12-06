"""Reconstruct both planning attempts and link physical strategy requests to native Worker receipts."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from jsonschema import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience25_v295 import DEST, GEN, ROOT, read, opening
from organization_pilot_v294 import save, identity

OUT = DEST / "trajectory-audit"
TESTS = {"run_tests", "run_patch_review_tests"}
ACTIONS = TESTS | {
    "write_file",
    "replace_file",
    "create_file",
    "rename_file",
    "delete_file",
    "fix_patch",
    "handoff_patch",
    "integrate_patch",
    "send_message",
    "complete_work",
    "submit_integration",
}


def ref(p):
    return str(p.relative_to(ROOT))


def attempt(folder, pk, card):
    answer = next(folder.glob("api/*/response.json"))
    wire = read(answer.with_name("request.json"))["payload"]["wire"]
    material = json.loads(wire["messages"][-1]["content"])
    original = material.get("original", material)
    assert original["public_state"] == pk and original["organization_experience"] == card
    completion = read(answer)["choices"][0]
    calls = completion["message"].get("tool_calls") or []
    proposal = None
    schema_error = None
    error_type = None
    try:
        if len(calls) != 1 or calls[0]["function"]["name"] != "submit_initial_graph":
            raise ValueError("One complete opening required")
        proposal = json.loads(calls[0]["function"]["arguments"])
        opening.compile_plan(pk, proposal)
        err = None
    except (ValueError, KeyError, TypeError, ValidationError) as exc:
        err = str(exc).splitlines()[0][:350]
        error_type = type(exc).__name__
        if isinstance(exc, ValidationError):
            schema_error = dict(
                field=list(exc.absolute_path), rule=exc.validator, limit=exc.validator_value
            )
    packs = proposal.get("packages", []) if isinstance(proposal, dict) else []
    packs = [v for v in packs if isinstance(v, dict)]
    scopes = Counter(k for pack in packs for k in pack.get("scope", []) if isinstance(k, str))
    required = [r["id"] for r in pk["obligations"]]
    return dict(
        path=ref(answer),
        wire=ref(answer.with_name("request.json")),
        finish_reason=completion.get("finish_reason"),
        error=err,
        schema_error=schema_error,
        error_type=error_type,
        received_previous_error=material.get("native_validation_error"),
        valid=err is None,
        obligations=required,
        duplicate={k: n for k, n in scopes.items() if n > 1},
        absent=[k for k in required if k not in scopes] if proposal is not None else None,
        packages=[
            {
                k: v.get(k)
                for k in (
                    "id",
                    "scope",
                    "owner",
                    "product",
                    "verify_behavior",
                    "reviewer",
                    "support",
                    "integrator",
                )
            }
            for v in packs
        ],
        members=proposal.get("members") if isinstance(proposal, dict) else None,
        newcomer=proposal.get("newcomer") if isinstance(proposal, dict) else None,
        tokens=read(answer.with_name("usage.json"))["total_tokens"],
    )


def tool_rows(path):
    out = []
    with path.open() as f:
        for line in f:
            if '"tool_call"' not in line:
                continue
            record = json.loads(line)
            if record["kind"] != "tool_call":
                continue
            p = record["payload"]
            action = p.get("action")
            if action not in ACTIONS:
                continue
            reply = p.get("response") or {}
            result = reply.get("result") or {}
            if not isinstance(result, dict):
                result = {}
            args = p.get("arguments") or {}
            r = dict(
                step=int(p["opportunity_id"].rsplit("-", 1)[-1]),
                actor=record.get("worker_id"),
                action=action,
                sdk_sequence=record["sequence"],
                ok=reply.get("ok"),
                error=(reply.get("error") or {}).get("message")
                if isinstance(reply.get("error"), dict)
                else reply.get("error"),
            )
            if action in TESTS:
                r.update(
                    passed=result.get("passed"),
                    executed=result.get("command_executed", result.get("executed")),
                    source=result.get("source_reference"),
                    selection=args.get("selection"),
                )
            elif action == "send_message":
                r.update(
                    peer=args.get("recipient"),
                    task=args.get("task_id"),
                    request=(result.get("channel_request") or {}).get("id"),
                    message_sequence=result.get("message_sequence"),
                    body_hash=identity(args.get("body")) if args.get("body") else None,
                )
            else:
                r.update(
                    patch=result.get("patch_id") or args.get("patch_id"),
                    source=result.get("source_reference"),
                    path=args.get("path"),
                )
            out.append(r)
    return out


def audit(task):
    d = GEN / "OE" / task
    ep = d / "episode"
    pk = read(DEST / "inputs" / (task + ".json"))
    op = read(d / "opening.json")
    phases = {f: attempt(d / "opening-api" / f, pk, op["shown"]) for f in op["raw"]["phases"]}
    if "repair" in phases:
        assert phases["repair"]["received_previous_error"] == phases["draft"]["error"]
    last = list(phases.values())[-1]
    assert last["valid"] == (op["status"] == "model_valid")
    if last["valid"]:
        assert identity(op["graph"]) == identity(op["raw"]["plan"])
    if not last["valid"]:
        assert last["error"] == op["raw"]["reason"] and op["graph"] == opening.fixed(pk)
    contract = read(ep / "opening-contract.json")
    assert contract["plan"] == identity(op["graph"])
    traces = tool_rows(ep / "runtime/experience.jsonl")
    ledger = read(ep / "assignment-ledger.json")
    assign = {v["assignment_id"]: v for v in ledger}
    exp = d / "experience.jsonl"
    experiences = (
        {v["key"]: v for v in map(json.loads, exp.read_text().splitlines())} if exp.exists() else {}
    )
    drafts = {}
    for f in (ep / "osa-api").glob("*/request.json"):
        req = read(f)["payload"]
        parts = req["request_id"].rsplit(":", 2)
        if parts[-1] == "draft":
            material = json.loads(req["wire"]["messages"][-1]["content"])
            drafts[parts[-2]] = (material.get("organization_experience", []), ref(f))
    decisions = []
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        v = read(f)
        key = v.get("key")
        s = read(f.with_name("state.json"))
        exp = experiences.get(key)
        if exp:
            assert key == s["decision_key"] and drafts[key][0] == exp["shown"]
        c = exp["shown"][0] if exp and exp["shown"] else {}
        ops = v.get("completed", [])
        matched = bool(
            exp
            and c
            and c["choice"] == exp["choice"]
            and v.get("disposition_source") == "model"
            and v["status"] in ("CHANGE", "KEEP")
        )
        later = []
        for item in ops:
            if item.get("operation") != "LINK" or not item.get("request"):
                continue
            earlier = next(
                (
                    t
                    for t in reversed(traces)
                    if t["step"] <= v["opportunity"] and t.get("request") == item["request"]
                ),
                None,
            )
            if earlier:
                sent = [
                    t
                    for t in traces
                    if t["action"] == "send_message"
                    and t["step"] > v["opportunity"]
                    and t["actor"] == earlier["actor"]
                    and t["peer"] == earlier["peer"]
                    and t["task"] == earlier["task"]
                    and t["ok"]
                    and t.get("message_sequence") is not None
                ]
                later.append(
                    dict(
                        request=item["request"],
                        request_step=earlier["step"],
                        next_same_route=sent[0] if sent else None,
                        exact_body_seen=any(
                            t["body_hash"] and t["body_hash"] == earlier["body_hash"] for t in sent
                        ),
                    )
                )
        ops_available = {
            o["operation"] for cnd in s["candidates"].values() for o in cnd["operations"]
        }
        decisions.append(
            dict(
                legal_options=len(s["candidates"]),
                legal_operations=sorted(ops_available),
                fallback_stage=v.get("fallback_stage"),
                step=v["opportunity"],
                key=key,
                status=v["status"],
                source=v.get("disposition_source"),
                choice=exp["choice"] if exp else None,
                card=c,
                match=matched,
                operations=ops,
                version_before=v.get("version_before"),
                version_after=v.get("version_after"),
                decision=ref(f),
                wire=drafts.get(key, ([], None))[1],
                assignment=assign.get(key),
                channel_followup=later,
            )
        )
    assert len(experiences) == sum(v["choice"] is not None for v in decisions)
    endpoints = read(d / "endpoints.json")
    rep = next((ROOT / endpoints["code"]["receipt"]).parent.glob("logs/**/report.json"))
    tests = read(rep)[task]
    assert tests["resolved"] == endpoints["code"]["resolved"]
    patch = [
        l.removeprefix("+++ b/")
        for l in (d / "locked.patch").read_text().splitlines()
        if l.startswith("+++ b/")
    ]
    gen = read(d / "generation-status.json")
    return dict(
        task=task,
        issue=pk["issue"].splitlines()[0],
        scope_1_is_title=pk["obligations"][0]["exact_public_quote"].strip()
        == pk["issue"].strip().splitlines()[0].strip(),
        inputs=ref(DEST / "inputs" / (task + ".json")),
        opening=op["status"],
        opening_card=op["shown"][0],
        opening_tokens=op["tokens"],
        phases=phases,
        graph=op["graph"],
        activation=ref(ep / "opening-contract.json"),
        decisions=decisions,
        tools=traces,
        event_log=ref(ep / "runtime/experience.jsonl"),
        work={k: v["state"] for k, v in read(ep / "work-lifecycle.json").items()},
        termination=read(ep / "result.json")["termination"],
        tokens=gen["logical_tokens"],
        paths=patch,
        report=ref(rep),
        test_failures={k: v.get("failure", []) for k, v in tests.get("tests_status", {}).items()},
        grade={k: v["resolved"] for k, v in endpoints.items()},
        endpoints=ref(d / "endpoints.json"),
        locked_patch=ref(d / "locked.patch"),
    )


def summarize(rows):
    phase_errors = {}
    for phase in ("draft", "repair"):
        phase_errors[phase] = Counter()
        for r in rows:
            if phase not in r["phases"]:
                continue
            x = r["phases"][phase]
            err = x["error"]
            if err is None:
                label = "valid"
            elif x["error_type"] == "JSONDecodeError":
                label = "invalid_json"
            elif (x["schema_error"] or {}).get("rule") == "maxLength":
                label = "text_above_schema_limit"
            else:
                label = err
            phase_errors[phase][label] += 1
    decisions = [d for r in rows for d in r["decisions"]]
    transitions = Counter(
        (
            r["phases"]["draft"]["error"] or "valid",
            (r["phases"].get("repair") or {}).get("error") or "valid",
        )
        for r in rows
    )
    controls = Counter()
    for r in rows:
        pk = read(ROOT / r["inputs"])
        plan = opening.fixed(pk)
        plan["packages"][0]["reviewer"] = opening.B
        opening.compile_plan(pk, plan)
        controls["one_owner_and_reviewer_accepted"] += 1
        shadow = deepcopy(plan["packages"][0])
        shadow.update(
            id="independent_check",
            owner=opening.B,
            reviewer="none",
            product="Independent verification of the same literal obligations",
        )
        plan["packages"][0]["id"] = "implementation"
        plan["packages"].append(shadow)
        try:
            opening.compile_plan(pk, plan)
        except ValueError as exc:
            if str(exc) != "Each obligation needs exactly one accountable package":
                raise
            controls["same_scope_two_accountable_packages_rejected"] += 1
        else:
            raise AssertionError("Control did not reproduce the scope conflict")
    groups = {}
    for status in ("model_valid", "controller_fallback"):
        rr = [r for r in rows if r["opening"] == status]
        groups[status] = dict(
            tasks=len(rr),
            code=sum(r["grade"]["code"] for r in rr),
            delivery=sum(r["grade"]["delivery"] for r in rr),
            historical_code=sum(r["previous"]["code"] for r in rr),
            historical_delivery=sum(r["previous"]["delivery"] for r in rr),
            terminations=Counter(r["termination"] for r in rr),
        )
    failed_final_green = []
    for r in rows:
        src = read(ROOT / r["endpoints"])["code"]["source_reference"]
        if not r["grade"]["code"] and any(
            t.get("source") == src and t.get("passed") is True and t.get("executed")
            for t in r["tools"]
        ):
            failed_final_green.append(r["task"])
    return dict(
        tasks=len(rows),
        phase_errors=phase_errors,
        transitions=[
            dict(draft=k[0], repair_or_final=k[1], count=v) for k, v in transitions.items()
        ],
        synthetic_controls=controls,
        opening_groups=groups,
        opening_cards=Counter(r["opening_card"]["id"] for r in rows),
        scope1_title=sum(r["scope_1_is_title"] for r in rows),
        opening_tokens=sum(r["opening_tokens"] for r in rows),
        decision_status=Counter(d["status"] for d in decisions),
        dynamic_family=Counter(d["card"]["family"] for d in decisions if d["card"]),
        keep_with_change_available=sum(
            d["card"].get("family") == "retain" and d["legal_options"] > 0 for d in decisions
        ),
        aligned_changes=Counter(
            d["card"]["family"] for d in decisions if d["match"] and d["status"] == "CHANGE"
        ),
        fallback_stages=Counter(
            d["fallback_stage"] for d in decisions if d["source"] == "controller_fallback"
        ),
        failed_despite_final_version_public_pass=failed_final_green,
        paid_audit_calls=0,
    )


def run():
    results = read(DEST / "results.json")
    rows = []
    for task in results["rows"]:
        r = audit(task["task"])
        r["previous"] = task["historical"]
        assert r["grade"] == task["current"]
        save(OUT / "tasks" / (r["task"] + ".json"), r)
        rows.append(r)
    save(OUT / "summary.json", summarize(rows))
    return rows


if __name__ == "__main__":
    rows = run()
    print(
        "Replayed", len(rows), "tasks and", sum(len(r["phases"]) for r in rows), "opening attempts"
    )
