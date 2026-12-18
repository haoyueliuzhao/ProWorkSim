"""Join physical calls to addressed requests, OSA windows and product transfers on v331."""

from collections import Counter
from pathlib import Path
import json
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v331"
BASE = ROOT / "runs/local-v331/generation/Q-D"
OSA = "organization_strategy"


def read(p):
    return json.loads(p.read_bytes())


def audit(task):
    t = BASE / task
    ep = t / "episode"
    calls = read(t / "local-calls.json")
    workers = [c for c in calls if c["role"] == "worker"]
    osa = [c for c in calls if c["role"] == "osa"]
    events = [
        e for e in read(ep / "boundary.json")["outcomes"] if "budget_exhausted" not in e["status"]
    ]
    assert len(workers) == len(events)
    windows = {}
    by_tool = Counter()
    counts = Counter()
    contacts = []
    changes = []
    signer = []
    checklist_steps = []
    unsupported = []
    offset = 0
    for p in sorted((ep / "decisions").glob("*/decision.json")):
        step = int(p.parent.name)
        record = read(p)
        if not p.with_name("assessment.json").exists():
            continue
        assessment = read(p.with_name("assessment.json"))
        if not assessment:
            continue
        n = sum(v.get("phase") in ("organization", "organization_repair") for v in assessment)
        state = read(p.with_name("state.json"))
        payload = None
        if n:
            raw = read(ep / "osa-api" / osa[offset]["request"] / "http_request.raw")
            payload = json.loads(raw["messages"][-1]["content"])
            assert payload["project"]["trigger"]["step"] == step
            offset += n
        windows[step] = record, state, payload
        if record["status"] == "CHANGE":
            edits = record["completed"]
            by_tool.update(op["operation"] for op in edits)
            for op in edits:
                if op["operation"] == "TURN" and op["member"] == "member_004":
                    counts["fourth_next"] += bool(
                        workers[step:] and workers[step]["member"] == "member_004"
                    )
                    counts["fourth_ever"] += any(
                        c["member"] == "member_004" for c in workers[step:]
                    )
            if any(o["operation"] == "ROLE" for o in edits):
                counts["role_windows"] += 1
            if any(o["operation"] == "TURN" for o in edits):
                counts["turn_windows"] += 1
            if all(o["operation"] in {"ROLE", "TURN"} for o in edits):
                counts["role_or_turn_only"] += 1
            if any(o["operation"] == "JOIN" for o in edits):
                counts["join_step"] = step
    assert offset == len(osa)
    for i, (e, c) in enumerate(zip(events, workers, strict=True), 1):
        assert e["worker_id"] == c["member"]
        q = ep / "api" / c["request"]
        w = read(q / "http_request.raw")
        b = json.loads(w["messages"][-1]["content"])
        org = b["organization_context"]
        ctx = b["decision_context"]
        props = {f["function"]["name"]: f["function"]["parameters"] for f in w["tools"]}
        d = e.get("decision") or {}
        task_args = d.get("arguments") or {}
        flags = set()
        for m in w["messages"]:
            text = m.get("content") or ""
            if m["role"] != "user" or not text.startswith("{") or "observation_delta" not in text:
                continue
            try:
                delta = json.loads(text).get("observation_delta") or {}
            except ValueError:
                continue
            snapshot = delta.get("changed") or {}
            checklist = snapshot.get("actor_delivery_checklist") or {}
            if checklist.get("version") == "v245-fair-delivery":
                flags.add("checklist_v245")
                if checklist.get("package_chain_ready") is False:
                    flags.add("old_chain_unready")
            historic = snapshot.get("dynamic_organization") or {}
            if historic.get("version") == "v213-published-candidate-review-r1":
                flags.add("v213_graph")
        counts.update(flags)
        if "old_chain_unready" in flags:
            checklist_steps.append(i)
            counts["submission_with_old_warning"] += d.get("action") == "submit_integration"
        if (
            c["member"] == org["final_signer"]
            and "replace_file" in props
            and all(
                "implement" not in assignment["member_assignment"]["duties"]
                for assignment in org["assignments"]
            )
        ):
            counts["edit_without_implementation_duty"] += 1
        if (
            any(
                a["member_assignment"]["duties"] and "implement" in a["member_assignment"]["duties"]
                for a in org["assignments"]
            )
            and "replace_file" not in props
        ):
            unsupported.append(
                dict(
                    step=i,
                    member=c["member"],
                    dependencies=[
                        a["package"]["dependencies"]
                        for a in org["assignments"]
                        if "implement" in a["member_assignment"]["duties"]
                    ],
                )
            )
        tool = d.get("action")
        response = e.get("response") or {}
        ok = response.get("ok") is True
        error = ((response.get("error") or {}).get("rejection") or {}).get("code")
        modified = ctx["workspace"]["changed_count"]
        if c["member"] == org["final_signer"]:
            recent = ctx.get("handoff_status", {}).get("members", [])
            signer.append(
                dict(
                    step=i,
                    tool=tool,
                    status=e["status"],
                    offered="submit_integration" in props,
                    changed=modified,
                    sign_window=ctx["budget"].get("submission_decision"),
                    before=ctx["budget"]["team_before_current_request"],
                    consumed=c["total_tokens"],
                    pending=[x["member"] for x in recent if x["state"] == "unpublished"],
                )
            )
            counts["signer_unpublished"] += bool(signer[-1]["pending"])
        if e["status"] == "model_format_feedback":
            counts["format_feedback"] += 1
        if error:
            counts["tool_rejections"] += 1
        if error or e["status"] == "model_format_feedback":
            counts["refusal_tokens"] += c["total_tokens"]
        if ok and tool in (
            "replace_file",
            "write_file",
            "create_file",
            "fix_patch",
            "integrate_patch",
            "submit_integration",
        ):
            changes.append(
                dict(
                    step=i,
                    actor=c["member"],
                    tool=tool,
                    path=task_args.get("path"),
                    patch=task_args.get("patch_id") or response["result"].get("patch_id"),
                )
            )
        msg = read(q / "http_response.raw")["choices"][0]["message"]
        if e["status"] == "model_format_feedback":
            tool_calls = msg.get("tool_calls") or []
            name = tool_calls[0]["function"]["name"] if tool_calls else "none"
            counts["format_" + name] += 1
        for item in msg.get("tool_calls") or []:
            f = item["function"]
            if f["name"] != "send_message":
                continue
            args = json.loads(f["arguments"])
            req = args.get("organization_request") or {}
            to = args.get("recipient")
            status = "accepted" if ok else error or e["status"]
            contact = dict(
                step=i,
                member=c["member"],
                to=to,
                fields=sorted(args),
                status=status,
                schema_valid=Draft202012Validator(props["send_message"]).is_valid(args),
                tokens=c["total_tokens"],
            )
            counts["raw_messages"] += 1
            counts["to_osa" if to == OSA else "to_regular_or_invalid"] += 1
            if to == OSA:
                counts["osa_accepted"] += ok
                counts["osa_refused_tokens"] += c["total_tokens"] if not ok else 0
                if isinstance(req, dict) and req.get("file_scope"):
                    wid = req["file_scope"]["worker"]
                    contact.update(requested_worker=wid, known_worker=wid in org["members"])
                if i in windows:
                    record, state, payload = windows[i]
                    sources = (state["project_graph"]["trigger"].get("public_signal") or {}).get(
                        "sources"
                    ) or []
                    contact.update(
                        outcome=record["status"], trigger_reasons=[s.get("reason") for s in sources]
                    )
                    if payload:
                        text = json.dumps(payload, ensure_ascii=False)
                        contact["offered"] = len(payload["choices"])
                        contact["error_in_osa"] = bool(error and error in text)
                        if isinstance(req, dict) and req:
                            contact["exact_blocker_in_osa"] = (
                                json.dumps(req["blocker"], ensure_ascii=False) in text
                            )
                        if not ok:
                            counts["refused_with_osa"] += 1
                            counts["refused_with_change"] += record["status"] == "CHANGE"
                            counts["refused_with_exact_blocker"] += contact.get(
                                "exact_blocker_in_osa", False
                            )
            contacts.append(contact)
    return dict(
        task=task,
        counts=counts,
        ops=by_tool,
        contacts=contacts,
        changes=changes,
        last_signer=signer[-4:],
        checklist_steps=checklist_steps,
        implementation_without_edit_tool=unsupported,
    )


if __name__ == "__main__":
    rows = [audit(t) for t in read(ART / "protocol.json")["pilot"]]
    sums = Counter()
    for r in rows:
        sums.update({k: v for k, v in r["counts"].items() if k != "join_step"})
    totals = dict(counts=sums, ops=sum((r["ops"] for r in rows), Counter()))
    print(totals)
    (ART / "route-audit.json").write_text(
        json.dumps(dict(**totals, rows=rows), indent=2, ensure_ascii=False) + "\n"
    )
