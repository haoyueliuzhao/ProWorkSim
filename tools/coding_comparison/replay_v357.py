"""Historical audit only. Do not invent missing fields, resample or regrade."""

from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.records import project  # noqa: E402
from proworksim_coding.experience import traces  # noqa: E402
from proworksim_coding.delegation import repeated_blocks  # noqa: E402


def read(path):
    return json.loads(path.read_bytes())


def replay(runs):
    old = read(ROOT / "artifacts/local-v35611/review.json")["original"]["rows"]
    recent = read(ROOT / "artifacts/local-v35612/online-results.json")
    summary = {}
    records = []
    for name, arm, rows in [
        ("11", "D", old),
        ("12", "D", recent["primary"]["scores"]["rows"]),
        ("12c", "C", recent["live"]),
    ]:
        runs_id = "local-v356r" + name
        counts = Counter()
        for row in rows:
            if row["group"] != arm:
                continue
            issue = row["task"]
            path = runs / runs_id / "generation" / arm / issue
            events = read(path / "timeline.json")
            registry = read(path / "organization.json")["registry"]
            terminal = read(path / "terminal.json")
            assert terminal["tokens"] == row["tokens"]
            views = project({}, events, registry)
            decisions = list(
                traces(f"{runs_id}/{arm}/{issue}", issue, events, terminal, registry, row["code"])
            )
            totals = Counter(
                issues=1, events=len(events), decisions=len(decisions), tokens=terminal["tokens"]
            )
            for d in decisions:
                totals[d["operation"] if d["proposal"] == "accepted" else "invalid"] += 1
            for e in events:
                if e["event_type"] == "partner_reassigned":
                    totals["activated"] += 1
                    later = [
                        x
                        for x in events[e["event_id"] :]
                        if x["actor"] == "B"
                        and x["event_type"] == "assignment_presented"
                        and x["supplied_version"] == e["organization_version"]
                    ]
                    totals["same_package_after_change"] += int(
                        bool(later)
                        and not any(
                            x["event_type"] == "assigned"
                            and x["actor"] == "B"
                            and x["organization_version"] == e["organization_version"]
                            for x in events
                        )
                    )
                    totals["version_presented"] += bool(later)
                if e["event_type"] == "artifact_review":
                    totals["reviews"] += 1
                    totals["review_" + e["status"]] += 1
                    totals["review_counted"] += bool(
                        e["status"] in {"passed", "failed"} and e["result"].get("tests")
                    )
                if e["event_type"] == "check_result" and e["status"] == "not_run":
                    totals["not_run"] += 1
            totals["repeated_block_episodes"] = len(list(repeated_blocks(events)))
            transfers = views["artifact"]["transfers"]
            for fid, delivery in transfers.items():
                receipt = registry["receipts"][fid]
                assert (
                    receipt["sent"] == delivery["event"]
                    and receipt["artifact"] == delivery["artifact"]
                )
                if delivery["producer"] == "B":
                    totals["from_B"] += 1
                    for field in ("seen", "file_seen", "applied", "integrated", "files_in_export"):
                        totals[field] += bool(receipt.get(field))
            records.append(dict(batch=name, arm=arm, issue=issue, **totals))
            counts.update(totals)
        assert counts["issues"] == 8
        summary[name] = dict(counts)
    return dict(
        inference=0,
        scope="historical event reconstruction, no new scores",
        summary=summary,
        rows=records,
    )


if __name__ == "__main__":
    output = replay(Path(sys.argv[1]))
    file = ROOT / "artifacts/local-v357/replay.json"
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(output, indent=2) + "\n")
    print(output["summary"])
