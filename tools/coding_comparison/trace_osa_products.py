"""Offline only: join role-scoped tests, addressed artifacts and integrated-version tests."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130" / "generation"
OUT = ROOT / "artifacts/osa-coverage-v1"


def read(p):
    return json.loads(p.read_bytes())


def summarize(ep):
    tests = []
    patches = {}
    integrations = []
    deliveries = []
    messages = []
    cost = defaultdict(Counter)
    for req in ep.glob("api/*/request.json"):
        u = req.with_name("usage.json")
        if u.exists():
            actor = read(req)["payload"]["member_id"]
            z = read(u)
            cost[actor].update(tokens=z["total_tokens"], paid_requests=1)
    b = read(ep / "boundary.json")
    for step, o in enumerate(b["outcomes"], 1):
        dec = o.get("decision") or {}
        reply = o.get("response") or {}
        r = reply.get("result") or {}
        if not reply.get("ok"):
            continue
        tool = dec.get("action")
        actor = o["worker_id"]
        ref = r.get("source_reference")
        h = r.get("files_sha256")
        e = r.get("entry_metadata_sha256")
        base = dict(step=step, actor=actor, ref=ref, files_sha256=h)
        if (
            tool in {"run_tests", "run_patch_review_tests"}
            and r.get("executed")
            and r.get("command_executed", True)
        ):
            test = dict(
                **base,
                report=r.get("report_id"),
                passed=r.get("passed"),
                selection=(r.get("selection_normalization") or {}).get("executed"),
                receipt=reply.get("command_id"),
                event=(r.get("report_event") or {}).get("sequence"),
            )
            tests.append(test)
        elif tool == "fix_patch":
            patches[r["patch_id"]] = dict(**base, entry_metadata_sha256=e)
        elif tool == "integrate_patch" and r.get("patch_id") and r.get("conflict_count") == 0:
            integrations.append(dict(**base, patch=r["patch_id"], entry_metadata_sha256=e))
        elif tool == "submit_integration":
            deliveries.append(
                dict(
                    **base,
                    patches=r.get("included_patch_ids", []),
                    test_event=r.get("test_sequence"),
                    entry_metadata_sha256=e,
                )
            )
        elif tool == "send_message" and r.get("message_sequence"):
            messages.append(
                dict(
                    step=step,
                    actor=actor,
                    to=r["recipient"],
                    seq=r["message_sequence"],
                    body_hash=hashlib.sha256(dec["arguments"]["body"].encode()).hexdigest(),
                    reads=[],
                )
            )
        elif tool == "read_work_event":
            for msg in messages:
                if msg["to"] == actor and r.get("sequence") == msg["seq"]:
                    msg["reads"].append(step)
    for item in integrations:
        p = patches.get(item["patch"], {})
        item["producer"] = p.get("actor")
        # A later test on the receiving member's new tree is not the upstream failure receipt.
        item["same_integrated_version_tests"] = [
            t["report"]
            for t in tests
            if t["step"] > item["step"]
            and t["actor"] == item["actor"]
            and t["ref"] == item["ref"]
            and t["files_sha256"] == item["files_sha256"]
            and t["ref"]
            and t["files_sha256"]
        ]
        item["in_submitted_patch_ids"] = any(
            item["step"] < s["step"] and item["patch"] in s["patches"] for s in deliveries
        )
    for item in deliveries:
        item["matching_test_reports"] = [
            t["report"]
            for t in tests
            if t["step"] < item["step"]
            and t["actor"] == item["actor"]
            and t["ref"] == item["ref"]
            and t["files_sha256"] == item["files_sha256"]
            and t["event"] == item["test_event"]
        ]
    return dict(
        member_usage=cost,
        tests=tests,
        patches=patches,
        integrations=integrations,
        deliveries=deliveries,
        messages=messages,
        note="Visible message reads are not semantic adoption; full private messages not exported.",
    )


if __name__ == "__main__":
    rows = {
        ep.parent.name: summarize(ep)
        for ep in sorted((RUN / "osa-closeout25-v1/OSA-closeout").glob("*/episode"))
    }
    (OUT / "product-receipts.json").write_text(json.dumps(rows, indent=2) + "\n")
    integrations = [
        t
        for v in rows.values()
        for t in v["integrations"]
        if t["producer"] and t["producer"] != t["actor"]
    ]
    msgs = [m for v in rows.values() for m in v["messages"]]
    print(
        dict(
            tasks=len(rows),
            cross_member_integrations=len(integrations),
            later_same_version_test=sum(
                bool(t["same_integrated_version_tests"]) for t in integrations
            ),
            included_in_submission=sum(t["in_submitted_patch_ids"] for t in integrations),
            delivered_messages=len(msgs),
            explicitly_read=sum(bool(m["reads"]) for m in msgs),
        )
    )
