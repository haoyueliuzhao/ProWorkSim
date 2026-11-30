"""Explain prefix eligibility and screening attrition, including censored task prefixes."""

from collections import Counter
import json
from report_osa_coverage_pair import ART, OUT, read


def analyze():
    rows = {}
    for entry in sorted((OUT / "prefix").iterdir()):
        ep = entry / "episode"
        res = read(ep / "result.json")
        if not res:
            continue
        counts = Counter()
        actions = Counter()
        members = Counter()
        evidence = []
        with (ep / "runtime/experience.jsonl").open() as stream:
            for line in stream:
                event = json.loads(line)
                p = event["payload"]
                if event["kind"] == "organization_opportunity_consumed":
                    counts["opportunities"] += 1
                    members[p["member_id"]] += 1
                elif event["kind"] == "model_format_error":
                    counts["format_errors"] += 1
                elif event["kind"] == "tool_call":
                    reply = p.get("response") or {}
                    action = p.get("action")
                    result = reply.get("result") or {}
                    if not reply.get("ok"):
                        counts["tool_rejections"] += 1
                        continue
                    actions[action] += 1
                    if action in {
                        "write_file",
                        "replace_file",
                        "create_file",
                        "rename_file",
                        "delete_file",
                    } and result.get("source_reference"):
                        evidence.append(
                            {
                                "action": action,
                                "kind": "edit",
                                "receipt": reply.get("command_id"),
                                "source_reference": result["source_reference"],
                            }
                        )
                    elif (
                        action in {"run_tests", "run_patch_review_tests"}
                        and result.get("executed")
                        and result.get("command_executed", True)
                    ):
                        evidence.append(
                            {
                                "action": action,
                                "kind": "test",
                                "report": result.get("report_id"),
                                "passed": result.get("passed"),
                            }
                        )
        end = read(ep / "boundary.json")
        rows[entry.name] = dict(
            status=res["status"],
            physical_tokens=res.get("tokens"),
            opportunities_by_member=members,
            events=counts,
            successful_actions=actions,
            version_or_test_receipts=evidence,
            termination=end.get(
                "termination_class",
                "window_stop" if counts["opportunities"] >= 32 else "checkpoint_pause",
            ),
        )
    (ART / "prefix-admission.json").write_text(json.dumps(rows, indent=2) + "\n")
    for i, r in rows.items():
        print(
            i,
            r["status"],
            r["termination"],
            r["events"],
            [(e["kind"], e["action"]) for e in r["version_or_test_receipts"]],
        )


if __name__ == "__main__":
    analyze()
