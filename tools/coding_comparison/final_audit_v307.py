"""Recompute the v307 audit tables without generating or scoring new candidates."""

from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import json

from audit_v307 import DEST, PLAN, ROOT, read, wires


def aggregate(group):
    counts = Counter()
    actors = {}
    actions = {}
    for item in group:
        counts.update(item["counts"])
        for field, output in (("by_actor", actors), ("by_category", actions)):
            for key, data in item[field].items():
                output.setdefault(key, Counter()).update(data)
    return dict(counts=counts, by_actor=actors, by_category=actions)


def record(row, trace):
    root = ROOT / row["source"]
    begin = read(root / "started.json")["time"]
    end = read(root / "generation-status.json")["finished"]
    work = row["work"]
    calls = wires(root / "episode", row["arm"])
    regular = sum(x["calls"] for k, x in row["by_actor"].items() if k != "summary")
    assert len(calls) == regular
    summary_count = 0
    for f in (root / "episode/api").glob("*/request.json"):
        wire = read(f)["payload"]["wire"]
        if not wire.get("tools"):
            summary_count += 1
            assert (PLAN["prompts"]["summary"] in wire["messages"][0]["content"]) == (
                row["arm"] in "CD"
            )
    assert len(calls) + summary_count == row["calls"]
    assert sum(t["total"] for t in row["by_actor"].values()) == row["new_tokens"]
    assert sum(t["total"] for t in row["by_category"].values()) == row["new_tokens"]
    assert (
        trace["task"] == row["task"] and trace["arm"] == row["arm"] and trace["code"] == row["code"]
    )
    first_edit = trace["members"]["member_001"]["first_product_edit"]
    first_check = trace["members"]["member_002"]["first_test"]
    outgoing = [x for x in trace["messages"] if x["sender"] == "member_002"]
    owner_visible = [
        x["first_matched_response_step"] for x in outgoing if x["first_matched_response_step"]
    ]
    checks = trace["same_source_signer_tests"]

    def stamp(t):
        return datetime.fromtimestamp(t, ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")

    return dict(
        task=row["task"],
        arm=row["arm"],
        start=stamp(begin),
        finish=stamp(end),
        first_owner_product_edit=first_edit,
        first_peer_test=first_check,
        first_peer_message_matched_at_owner_step=min(owner_visible, default=None),
        final_source=trace["final_source"],
        same_source_signer_tests=checks,
        counts=dict(
            code=int(row["code"]),
            delivery=int(row["delivery"]),
            submitted=int(row["active_submit"]),
            budget_stop=int(row["termination"] == "budget_boundary_without_delivery"),
            calls=row["calls"],
            worker_requests=regular,
            summaries=summary_count,
            seconds=round(end - begin, 3),
            tokens=row["new_tokens"],
            nanoyuan=row["nanoyuan"],
            both_looked_before_send=int(
                all(m["before_first_message"] for m in trace["members"].values())
            ),
            peer_test_before_edit=int(
                first_check is not None and first_edit is not None and first_check < first_edit
            ),
            peer_visible_by_first_edit=int(trace["peer_visible_by_first_product_edit"] is True),
            peer_messages=len(outgoing),
            peer_matched=len(owner_visible),
            messages=len(trace["messages"]),
            matched=sum(x["first_matched_response_step"] is not None for x in trace["messages"]),
            owner_integrated=int(bool(trace["integrated_by_signer"])),
            same_actor_repeat=len(work["matched_read_or_test"]),
            cross_actor_overlap=len(work["cross_actor_same_query_only"]),
            edit_overlap=int(bool(work["edited_by_both"])),
            repeat_request_tokens=work["request_tokens_for_matched_actions"],
            receipts=len(work["actions"]),
            rejected=sum(trace["rejection_counts"].values()),
            tests=len(trace["tests"]),
            test_runs_passed=sum(t["passed"] is True for t in trace["tests"]),
            final_source_covered=int(bool(checks)),
            final_source_green=int(
                any(t["step"] in checks and t["passed"] for t in trace["tests"])
            ),
        ),
        by_actor=row["by_actor"],
        by_category=row["by_category"],
    )


def main():
    source = read(DEST / "results.json")
    chrono = {(x["task"], x["arm"]): x for x in read(DEST / "chronology.json")}
    assert source["complete"] and len(chrono) == 16
    data = [record(r, chrono[r["task"], r["arm"]]) for r in source["rows"]]
    by_arm = {a: aggregate([x for x in data if x["arm"] == a]) for a in PLAN["arms"]}
    total = aggregate(data)
    assert total["counts"]["nanoyuan"] == source["v307_settled_nanoyuan"]
    effects = {
        k: {
            f: sum(t[k][f] for t in source["paired_effects"].values()) / len(PLAN["pilot"])
            for f in ("prompt", "context", "interaction")
        }
        for k in ("code", "delivery", "new_tokens")
    }
    result = dict(total=total, by_arm=by_arm, mean_paired_effects=effects, by_episode=data)
    (DEST / "audit-tables.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for arm in PLAN["arms"]:
        print(arm, dict(by_arm[arm]["counts"]))
    print("total", dict(total["counts"]))


if __name__ == "__main__":
    main()
