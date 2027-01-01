"""Validate displayed hints and quantify trigger and uptake timing using only recorded calls."""

from inputs_v378 import PREV, ART, CACHE, read, fixed, digest
from analysis_v378 import ROOT
from collections import Counter, defaultdict
import re, json


def main():
    hints = read(PREV / "libraries.json")["MA"]
    index = {z["id"]: z for z in hints}
    # Inspect worker payloads too. Traces may include IDs but not whole advice records.
    pattern = re.compile(b"|".join(re.escape(x["id"].encode()) for x in hints))
    action_pattern = re.compile(
        b"|".join(re.escape(json.dumps(x["action"])[1:-1].encode()) for x in hints)
    )
    aliases = {iid: f"C{i:02d}" for i, iid in enumerate(read(PREV / "panel.json")["pro"], 1)}
    exposure = defaultdict(Counter)
    ops = defaultdict(Counter)
    review = []
    dis = Counter()
    for d in sorted((ROOT / "generation").glob("*/*")):
        arm, seed = d.parent.name.split("-")
        stats = exposure[arm]
        timeline = read(d / "timeline.json")
        req = {x["request"]: x for x in timeline if x["event_type"] == "partner_decision"}
        for f in d.glob("calls/*/*/response.json"):
            actor = f.parents[1].name
            payload = (f.parent / "request.json").read_bytes()
            if actor != "OSA":
                stats["non_osa_requests"] += 1
                stats["non_osa_card_ids"] += bool(pattern.search(payload))
                stats["non_osa_full_action"] += bool(action_pattern.search(payload))
                continue
            value = read(f)
            decision = req[value["id"]]
            state = json.loads(json.loads(payload)["messages"][1]["content"])
            triggers = {v["kind"] for v in state["triggers"]}
            advice = state.get("experience", [])
            assert [z["id"] for z in advice] == decision["experience_ids"]
            assert not advice or arm == "D+A"
            stats["osa_calls"] += 1
            stats["calls_with_cards"] += bool(advice)
            stats["card_displays_including_retries"] += len(advice)
            for x in advice:
                assert x["trigger"] in triggers and x == index[x["id"]]
                if decision["attempt"] == 1:
                    ops[x["id"]][
                        decision["operation"] if decision["status"] == "accepted" else "invalid"
                    ] += 1
            if decision["status"] == "invalid":
                dis[arm, decision.get("operation") or "none"] += 1
                review.append(
                    dict(
                        arm=arm,
                        cluster=aliases[d.name],
                        seed=seed,
                        event=decision["event_id"],
                        operation=decision.get("operation"),
                        error=decision.get("error", "")[:150],
                    )
                )
    result = dict(
        exposure=exposure,
        first_attempt_per_card=ops,
        invalid_by_operation={
            k: dict((j, n) for (a, j), n in dis.items() if a == k) for k in exposure
        },
    )
    fixed(ART / "exposure.json", result)
    fixed(CACHE / "invalid.json", review)
    print(result["exposure"], result["invalid_by_operation"])


if __name__ == "__main__":
    main()
