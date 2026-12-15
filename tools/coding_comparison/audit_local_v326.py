"""Post-run, read-only cross-member evidence extraction. Never send grader results into a run."""

import json
from pathlib import Path
from collections import Counter
import sys
from hashlib import sha256

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import ROOT, RUN, read, workers, parse_call, EDITS
from evidence_local_v323 import tests
from review_local_v322_v324 import publications

GEN = RUN / "generation/osa-local-v326"
DEST = ROOT / "artifacts/local-v326"
LABELS = (
    "new_finding",
    "new_implementation",
    "independent_reproduction",
    "confirmation",
    "repeat",
    "unknown",
)


def seen(text, messages):
    escaped = json.dumps(text, ensure_ascii=False)[1:-1]
    return bool(text.strip()) and any(
        text in m or escaped in m for m in (q.get("content") or "" for q in messages)
    )


def collect(base, arm=None):
    ep = base / "episode"
    endpoints = read(base / "endpoints.json")
    code = endpoints["code"]
    assert code["patch"] == sha256((base / "locked.patch").read_bytes()).hexdigest()
    seed = read(base / "opening.json")
    all_calls = read(base / "local-calls.json")
    if arm:
        assert (
            seed["status"] == "fixed" and not seed["tokens"] and len(seed["graph"]["members"]) == 2
        )
        assert not read(ep / "result.json")["decisions"]
        assert all(c["role"] in ("worker", "condenser") for c in all_calls)
    calls = [x for x in all_calls if x["role"] == "worker"]
    timeline = workers(base, code["source_reference"])
    outcomes = read(ep / "boundary.json")["outcomes"]
    messages = []
    trail = []
    modes = Counter()
    for e, c in zip(timeline, calls, strict=True):
        i = e["step"]
        location = ep / "api" / c["request"]
        wire = read(location / "http_request.raw")
        ctx = json.loads(wire["messages"][-1]["content"])
        task = ctx["task_context"]
        if arm:
            assert ("First explore independently" in wire["messages"][0]["content"]) == (
                arm in "BD"
            )
            assert ("independent_evidence" in task) == (arm in "CD")
            assert ctx["organization_context"]["member"] == e["actor"]
        for row in messages:
            if row["recipient"] != e["actor"]:
                continue
            if row["first_full_text"] is None and seen(row["body"], wire["messages"]):
                row["first_full_text"] = i
            for claim in task.get("evidence_view", {}).get("delivered_peer_references", []):
                if (
                    claim["sequence"] == row["sequence"]
                    and claim["sender"] == row["sender"]
                    and row["first_reference"] is None
                ):
                    row["first_reference"] = i
        action, args = parse_call(read(location / "http_response.raw"))
        result = (outcomes[i - 1].get("response") or {}).get("result") or {}
        if action == "send_message" and e.get("message") == "delivered":
            messages.append(
                dict(
                    sent=i,
                    sender=e["actor"],
                    recipient=args["recipient"],
                    sequence=result["message_sequence"],
                    body=args["body"],
                    first_full_text=None,
                    first_reference=None,
                )
            )
        if action in EDITS or action in (
            "work_note",
            "send_message",
            "read_work_event",
            "read_file",
            "search_file",
            "search_repository",
            "fix_patch",
            "handoff_patch",
            "run_tests",
            "record_public_check",
            "submit_integration",
        ):
            trail.append(
                dict(
                    step=i,
                    member=e["actor"],
                    action=action,
                    ok=e["ok"],
                    source=result.get("source_reference"),
                    path=args.get("path"),
                    patch=e.get("patch_id"),
                    selection=args.get("selection"),
                    cases=e.get("cases"),
                    event=args.get("sequence"),
                    status=result.get("case_status") or e.get("error"),
                )
            )
        for attr in task["validation_scope"].get("behavior_status", {}).values():
            modes[attr["status"]] += 1
    pub = publications(ep, timeline, code["source_reference"])
    return dict(
        task=base.name,
        arm=arm,
        opening=seed["status"],
        code=code["resolved"],
        delivery=endpoints["delivery"]["resolved"],
        logical_tokens=sum(x["total_tokens"] for x in all_calls) + seed["tokens"],
        events=trail,
        messages=messages,
        peer_publications=pub,
        checks=tests(ep, code["tree"], code["source_reference"]),
        request_requirement_states=dict(modes),
        review=None,
    )


def main():
    plan = read(DEST / "preregistration.json")
    items = []
    for task in plan["pilot"]:
        graph = None
        for group in plan["routes"]:
            b = GEN / group / task
            if not (b / "endpoints.json").exists():
                f = b / "generation-status.json"
                items.append(
                    dict(
                        task=task,
                        arm=group[-1],
                        status=read(f)["status"] if f.exists() else "pending",
                        review=None,
                    )
                )
                continue
            cur = read(b / "opening.json")["graph"]
            if graph is None:
                graph = cur
            assert graph == cur
            items.append(collect(b, group[-1]))
    out = dict(
        scope="Reference and full-text matches establish presentation only. No automatic novelty or causal credit. Each review needs evidence before same-claim exposure, receipt and signer effect.",
        labels=LABELS,
        rows=items,
    )
    (GEN / "evidence-review.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(len(items), "planned", sum("events" in x for x in items), "with endpoint records")


if __name__ == "__main__":
    main()
