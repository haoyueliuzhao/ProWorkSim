"""D2 prefix replay. No model calls, answer keys, score files or activity past the request cursor."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
import sys
from proworksim_coding import closure

OUT = Path(__file__).resolve().parents[2] / "artifacts/local-v370"


def read(p):
    return json.loads(p.read_bytes())


def replay(folder):
    events = read(folder / "timeline.json")
    snapshots = read(folder / "organization.json")["registry"]["items"]
    base = events[0]["project_version"]
    task = dict(base_tree=base, sfd="pool", pool="D", requirements=[])
    by_work = defaultdict(Counter)
    counts = Counter()
    for f in folder.glob("calls/*/*/request.json"):
        who = f.parents[1].name
        if who == "OSA":
            continue
        req = read(f)
        if not req.get("tools"):
            continue
        meta = read(f.with_name("prompt.json"))
        through = meta["graph_snapshot"]["through"]
        past = events[:through]
        s = json.loads(req["messages"][-1]["content"].split("\n", 3)[2])
        if who == "A":
            if s["primary_goal"] == "repair":
                n = s["evidence_board"]["priority_evidence"]
                counts["repair"] += 1
                counts["reassess"] += int(closure.repeated_failure(SimpleNamespace(events=past), n))
            continue
        key = s["work_package"]
        count = by_work[key]
        count["worker_requests"] += 1
        count["can_share"] += int(s["capabilities"]["share"])
        count["due"] += int(bool(s.get("report_due")))
        messages = {
            e["finding"]: dict(
                author=e["actor"],
                recipient=e["target"],
                tree=e["project_version"],
                seen=False,
                patch=e.get("has_patch"),
                claim=e["claim"],
            )
            for e in past
            if e["event_type"] == "send"
        }
        for e in past:
            if e["event_type"] == "presented":
                messages[e["target"]]["seen"] = True
        state = SimpleNamespace(
            task=task,
            events=past,
            package={who: key},
            messages=messages,
            current={
                who: s["current_tree"],
                "A": next(
                    (
                        e["project_version"]
                        for e in reversed(past)
                        if e["event_type"] == "produced" and e["actor"] == "A"
                    ),
                    base,
                ),
            },
            registry=dict(items={k: x for k, x in snapshots.items() if x["created"] <= through}),
        )
        progress = closure.activity(state, who)
        count["review_gap_at_input"] += int(bool(progress.get("review_gap")))
        s["work_progress"] = progress
        route = dict(
            audit_phase=meta["phase"], direct=s["capabilities"]["recipients"], reply_authors={}
        )
        guide = closure.compile_view(state, who, s, route, [])
        assert guide.count("Current objective:") == 1
        if s["primary_goal"] == "return":
            assert s.get("report_due") and "A" in route["direct"]
            count["return_offer"] += 1
        if (
            s["assignment"].get("product") == "patch"
            and meta["phase"] == "challenge"
            and s["primary_goal"] == "implement"
        ):
            count["patch_focus_restored"] += 1
        if progress.get("review_repetition"):
            count["repeated_input_review"] += 1
    rows = []
    for e in events:
        if e["event_type"] != "assignment_result":
            continue
        key = e["work_package"]
        counts["work_" + e["status"]] += 1
        if by_work[key]["review_gap_at_input"]:
            counts["gap_before_" + e["status"]] += 1
        if e["reason"] != "reassigned":
            continue
        who = e["actor"]
        # The original decision window is the cut, not the following worker outcome.
        decision = events[e["event_id"] - 2]
        assert (
            decision["operation"] == "REVISE_ASSIGNMENT" and decision["arguments"]["member"] == who
        )
        window = events[decision["source_event"] - 1]
        n = window["pre_state"]["last_event"]
        prior = SimpleNamespace(task=task, events=events[:n], package={who: key})
        progress = closure.activity(prior, who)
        old = window["pre_state"]["roles"][who]
        new = decision["arguments"]
        rows.append(
            dict(
                arm=folder.parent.name,
                task=folder.name,
                member=who,
                work=key,
                decision=decision["event_id"],
                through=n,
                before=old["focus"],
                after=new["job"],
                same_question=(old["focus"], old["input_case"]) == (new["job"], new["input_case"]),
                actual_return=e["status"],
                observed_before_decision=progress,
                replay=by_work[key],
            )
        )
    counts["return_offers"] = sum(c["return_offer"] for c in by_work.values())
    counts["works_offered"] = sum(bool(c["return_offer"]) for c in by_work.values())
    counts["all_partner_requests"] = sum(c["worker_requests"] for c in by_work.values())
    return rows, counts


def main(root):
    rows = []
    all_counts = Counter()
    folders = sorted(root.glob("generation/D2-*/*/timeline.json"))
    for f in folders:
        batch, counts = replay(f.parent)
        rows.extend(batch)
        all_counts.update(counts)
    missed = [r for r in rows if r["actual_return"] == "unreturned"]
    assert len(folders) == 12 and len(rows) == 22 and len(missed) == 18
    summary = Counter()
    for r in missed:
        p = r["observed_before_decision"]
        c = Counter(r["replay"])
        summary.update(
            dict(
                work=1,
                actions=p["steps"],
                tokens=p["tokens"],
                under_four=int(p["steps"] <= 3),
                ten_plus=int(p["steps"] >= 10),
                shared_same_job=int(r["same_question"]),
                can_share=c["can_share"],
                due=c["due"],
                worker_requests=c["worker_requests"],
                had_counted_check=int(bool(p["distinct_checks"])),
                no_turn_after_check=int(p.get("turn_after_check") is False),
                new_offer=int(bool(c["return_offer"])),
                gap_at_decision=int(bool(p.get("review_gap"))),
                gap_before_decision=int(bool(c["review_gap_at_input"])),
                repeated_work=int(bool(c["repeated_input_review"])),
                patch_focus_restored=c["patch_focus_restored"],
            )
        )
    assert all_counts["return_offers"] == all_counts["works_offered"]
    assert all_counts["repair"] == 30 and all_counts["all_partner_requests"] == 512
    print(all_counts, summary)
    for r in missed:
        print(
            r["task"][-5:],
            r["arm"][-1],
            r["work"],
            r["observed_before_decision"]["steps"],
            dict(r["replay"]),
        )
    record = dict(
        source="v369 D2", model_calls=0, all_d2=all_counts, unreturned=summary, assignments=rows
    )
    (OUT / "replay.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
