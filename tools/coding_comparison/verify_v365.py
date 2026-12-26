"""Audit the actual model-facing prompts and completed D runs without generating new answers."""

from collections import Counter
from pathlib import Path
import json
import sys
from verify_v364 import audit, decision_summary, read


ART = Path(__file__).resolve().parents[2] / "artifacts/local-v365"


def surfaces(folder, policy):
    by_actor = {}
    for path in (folder / "calls").glob("*/*/request.json"):
        actor = path.parents[1].name
        msg = read(path)["messages"]
        row = by_actor.setdefault(actor, Counter())
        if actor == "OSA":
            state = json.loads(msg[1]["content"])
            row["requests"] += 1
            row["policy_visible"] += int(policy["osa"] in msg[0]["content"])
            row["candidate"] += int(bool(state["candidate_id"]))
            coverage = state.get("coverage", {})
            row["review_prompt"] += int(coverage.get("consider_falsification", False))
            row["overlap_signal"] += int(bool(coverage.get("shared_angles")))
            continue
        text = msg[-1]["content"]
        if not isinstance(text, str) or not text.startswith("CURRENT ORGANIZATION\n"):
            row["other"] += 1
            continue
        _, _, body, guide = text.split("\n", 3)
        state = json.loads(body)
        row["requests"] += 1
        row["independent"] += int(policy["independent"] in guide)
        row["first"] += int(policy["first"] in guide)
        row["directions"] += int(bool(state.get("other_active_directions")))
        if state.get("candidate_review"):
            row["candidate"] += 1
            row["candidate_challenge"] += int(policy["challenge"] in guide)
        row["all_challenges"] += int(policy["challenge"] in guide)
    return by_actor


def main(data):
    plan = read(ART / "protocol.json")
    root = data / "runs/local-v365"
    result = read(root / "metrics.json")
    prior = {
        r["instance"]: r
        for r in read(ART.parent / "local-v364/online.json")["rows"]
        if r["arm"] == "D"
    }
    assert plan["jobs"] == [[r["instance"], r["arm"]] for r in result["rows"]]
    for row in result["rows"]:
        assert row["arm"] == "D"
        iid = row["instance"]
        folder = root / "generation" / "D" / iid
        row["v364"] = {
            k: prior[iid][k] for k in ("code", "delivery", "success", "usage", "decisions")
        }
        row["guidance"] = surfaces(folder, plan["policy"])
        if not row["terminal"]:
            row["incomplete"] = True
            continue
        row["audit"] = audit(root, row)
        events = read(folder / "timeline.json")
        row["assignments"] = [
            dict(
                member=e["actor"],
                event=e["event_id"],
                item=e["target"],
                product=e["definition"]["product"],
                focus=e["definition"].get("focus"),
                scope=e["definition"]["input_case"],
            )
            for e in events
            if e["event_type"] == "assigned" and e["actor"] != "A"
        ]
    result["decision_summary"] = decision_summary([r for r in result["rows"] if "audit" in r])
    (ART / "online.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["summary"], result["decision_summary"])
    for r in result["rows"]:
        print(r["instance"], r["success"], r["usage"], r["guidance"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
