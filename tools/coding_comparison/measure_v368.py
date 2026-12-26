"""Paired endpoints and masked evidence. No verdict is filled from a mere transfer."""

from collections import Counter
from pathlib import Path
import json
from measure_v363 import summarize
from audit_stage_delivery import packet, read, valid, receipt


def publish(root, plan, code):
    metrics = summarize(root, dict(plan, tasks=[]), publish=True)
    by = {}
    cards = []
    key = []
    panel = read(code / plan["panel"])
    issues = {
        row["instance_id"]: read(Path(row["configuration"]["path"]))["public_task"][
            "problem_statement"
        ]
        for row in panel["rows"]
    }
    for row in metrics["rows"]:
        iid, label = row["instance"], row["arm"]
        group, seed = label.split("-")
        row.update(group=group, seed=int(seed))
        by[iid, group, int(seed)] = row
        folder = root / "generation" / label / iid
        events = read(folder / "timeline.json") or []
        row["reused"] = sum(
            e["event_type"] == "public_test_arguments" and e["status"] == "reused" for e in events
        )
        row["phases"] = Counter(read(p)["phase"] for p in folder.glob("calls/*/*/prompt.json"))
        for masked, link in packet(folder, label, iid, issues[iid]):
            seen = link["presented"]
            later = [e for e in events if seen and e["event_id"] > seen and e["actor"] == "A"]
            masked.update(
                owner_edits=link["later_owner_edits"],
                later_owner_checks=[receipt(e) for e in later if valid(e)],
                complementary=None,
                changed_decision=None,
                repair_validated=None,
            )
            cards.append(masked)
            key.append(link)
    metrics["groups"] = {}
    for group in plan["groups"]:
        rows = [r for r in by.values() if r["group"] == group]
        metrics["groups"][group] = dict(
            n=len(rows),
            code=sum(r["code"] is True for r in rows),
            delivered_correct=sum(r["success"] is True for r in rows),
            unknown=sum(r["code"] is None or r["success"] is None for r in rows),
            tokens=sum(r["usage"]["total"] for r in rows),
        )
    metrics["paired"] = {}
    for other in ("S", "F3", "D0"):
        for endpoint in ("success", "code"):
            counts = Counter()
            for iid in plan["tasks"]:
                for seed in plan["seeds"]:
                    a, b = by[iid, "D2", seed], by[iid, other, seed]
                    x, y = a[endpoint], b[endpoint]
                    counts[
                        "unknown"
                        if None in (a["code"], b["code"], x, y)
                        else "win"
                        if x > y
                        else "loss"
                        if x < y
                        else "tie"
                    ] += 1
            metrics["paired"][f"D2_vs_{other}_{endpoint}"] = counts
    for name, data in (
        ("metrics", metrics),
        ("blind", sorted(cards, key=lambda x: x["key"])),
        ("linkage", key),
    ):
        (root / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
