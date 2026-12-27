"""Offline observation of handback opportunities in real requests and later events."""

from pathlib import Path
from collections import Counter, defaultdict
import json
import sys
from compare_v369 import compare
from observe_v369 import read, lines


def outcomes(folder):
    events = read(folder / "timeline.json") or lines(folder / "events.jsonl")
    prompts = {}
    for f in folder.glob("calls/*/*/prompt.json"):
        meta = read(f)
        if meta.get("phase") != "return" and (
            meta.get("phase") != "repair" or meta.get("agent_id") != "A"
        ):
            continue
        response = read(f.with_name("response.json"))
        if not response:
            continue
        req = read(f.with_name("request.json"))
        state = json.loads(req["messages"][-1]["content"].split("\n", 3)[2])
        prompts[response["id"]] = (meta["phase"], state)
    c = Counter()
    cuts = {}
    offers = defaultdict(list)
    sent = defaultdict(list)
    endings = {}
    seen = set()
    for e in events:
        tag = e["event_type"]
        n = e["event_id"]
        m = e["actor"]
        key = (m, e["work_package"])
        if tag == "decision_window":
            state = e["pre_state"]
            for item in state["triggers"]:
                if item["kind"] not in ("review_gap", "repeated_input"):
                    continue
                worker = item["member"]
                c[item["kind"]] += 1
                if item["kind"] == "review_gap":
                    cuts[(worker, state["bindings"][worker])] = n
        if tag == "action":
            for call in e["requests"]:
                if call not in prompts:
                    continue
                phase, state = prompts[call]
                if phase == "return":
                    offers[key].append(n)
                    c["requests_to_return"] += 1
                    if (
                        not state["capabilities"]["share"]
                        or "A" not in state["capabilities"]["recipients"]
                    ):
                        c["missing_share"] += 1
                elif state.get("evidence_board", {}).get("reassess_expectation"):
                    c["reassess_expectation"] += 1
        if (
            tag == "send"
            and e["target"] == "A"
            and e.get("mode") in ("explicit", "automatic_finish")
        ):
            sent[key].append((n, e["finding"]))
        if tag == "presented" and m == "A":
            seen.add(e["target"])
        if tag == "assignment_result":
            endings[key] = e
            c["work"] += 1
            c[e["status"]] += 1
        if tag == "organization_result":
            c["window_" + e["status"]] += 1
    decisions = {
        e["source_event"]: e
        for e in events
        if e["event_type"] == "partner_decision" and e["status"] == "accepted"
    }
    rows = []
    for key in sorted(offers.keys() | cuts.keys()):
        cue = offers.get(key, [])
        decision = decisions.get(cuts.get(key), {})
        after = [(n, fid) for n, fid in sent[key] if cue and n > cue[0]]
        first_action = next(
            (
                e["event_id"]
                for e in events
                if cue
                and e["event_type"] == "action"
                and e["actor"] == key[0]
                and e["event_id"] > cue[0]
            ),
            None,
        )
        if cue:
            c["work_with_offer"] += 1
            c["repeated_offer"] += int(len(set(cue)) > 1)
            c["report_after_offer"] += int(bool(after))
            c["before_next_action"] += int(
                bool(after) and (first_action is None or after[0][0] < first_action)
            )
            c["seen_after_offer"] += int(any(fid in seen for _, fid in after))
        result = endings.get(key, {})
        op = decision.get("operation")
        target = decision.get("arguments", {}).get("member")
        if key in cuts:
            c["gap_then_" + result.get("status", "pending")] += 1
            c["gap_decision_" + (op or "not_activated")] += 1
            if op == "REVISE_ASSIGNMENT" and target == key[0]:
                c["gap_reassigned_same_member"] += 1
        rows.append(
            dict(
                actor=key[0],
                assignment=key[1],
                offer_actions=cue,
                report_events=after,
                review_window=cuts.get(key),
                operation=op,
                target=target,
                end=result.get("status"),
                end_reason=result.get("reason"),
            )
        )
    return c, rows


def main(root):
    detail = []
    groups = defaultdict(Counter)
    for folder in sorted((root / "generation").glob("*/*")):
        arm = folder.parent.name
        if arm.startswith("S-"):
            continue
        stats, rows = outcomes(folder)
        groups[arm.split("-")[0]].update(stats)
        detail.append(dict(arm=arm, task=folder.name, counts=stats, records=rows))
    if "--final" in sys.argv:
        result = compare(root, "local-v369")
        result.update(work=groups, opportunities=detail)
    else:
        result = groups
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
