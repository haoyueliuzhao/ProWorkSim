"""Observe previously scored traces. No synthetic post-intervention trajectories."""

from pathlib import Path
import sys
from collections import Counter
from types import SimpleNamespace

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from lessons_v371 import ART, r  # noqa: E402
from proworksim_coding.progress import dependencies, receipt  # noqa: E402


def replay(folder, base):
    seen = {}
    for path in folder.glob("calls/A/*/prompt.json"):
        reply = path.with_name("response.json")
        if reply.exists():
            seen[r.read(reply)["id"]] = r.read(path).get("visible_evidence_ids", [])
    ev = r.read(folder / "timeline.json")
    term = r.read(folder / "terminal.json")
    counts = Counter()
    t = SimpleNamespace(
        work={},
        messages={},
        events=[],
        task={"base_tree": base},
        current={},
        registry={"latest": {}},
    )
    for e in ev:
        actor = e["actor"]
        tag = e["event_type"]
        if tag == "context_presented" and actor == "A":
            e["visible_evidence_ids"] = seen.get(e["request"], [])
        if tag == "assigned":
            t.work[e["target"]] = dict(
                definition=e["definition"], expected=e["definition"]["expected_output"]
            )
        if tag == "send":
            t.messages[e["finding"]] = dict(seen=False)
        if tag == "presented" and e["target"] in t.messages:
            t.messages[e["target"]]["seen"] = True
        if actor in ("A", "B", "C", "D") and tag in ("assigned", "produced", "action"):
            t.current[actor] = e["project_version"]
        if tag == "assignment_result" or (tag == "partner_standby" and e["status"] == "waiting"):
            row = receipt(t, actor, e["work_package"], e.get("reason"))
            counts["receipts"] += 1
            counts["pauses"] += int(tag == "partner_standby")
            counts["old_handoff"] += int(bool(e.get("handoff")))
            counts["counted"] += int(bool(row["receipts"]))
            counts["trace_only"] += int(
                not row["receipts"] and bool(row["tools"] or row["errors"] or row["edited_paths"])
            )
            counts["no_activity"] += int(
                not (row["tools"] or row["errors"] or row["edited_paths"] or row["receipts"])
            )
        t.events.append(e)
    links = list(dependencies(ev, base, term["tree"]))
    for row in links:
        counts["peer_failures"] += 1
        for k in ("presented", "changed", "first_pass"):
            counts[k] += int(bool(row[k]))
        counts["final_pass"] += int(row["final_check"] == "passed")
    return dict(counts=counts, links=links)


def main():
    totals = {}
    details = {}
    for v in ("v368", "v369", "v370"):
        root = r.DATA / f"runs/local-{v}"
        plan = r.read(ART.parent / root.name / "protocol.json")
        bases = {x["instance_id"]: x["base_tree"] for x in r.read(r.CODE / plan["panel"])["rows"]}
        totals[v] = Counter()
        for i, a in plan["jobs"]:
            rec = replay(root / "generation" / a / i, bases[i])
            totals[v].update(rec["counts"])
            details["/".join([v, a, i])] = rec
    print(totals)
    r.write(ART / "replay.json", dict(totals=totals, details=details))


if __name__ == "__main__":
    main()
