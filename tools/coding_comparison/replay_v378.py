"""Check reachability only. Frozen past requests are not rerun outcomes."""

from inputs_v378 import CACHE, ART, read, fixed
from analysis_v378 import ROOT
from proworksim_coding.advice import transfer
from qualify_v377 import reusable
from collections import Counter
import json


def main():
    selected = {
        v["key"]
        for v in read(ART / "verification.json")["records"]
        if v["confirmed"] and v["variant"] == "R1"
    }
    cards = [
        reusable(x["window"], x["draft"])
        for x in read(ART / "candidates.json")["R1"]
        if x["key"] in selected
    ]
    assert len(selected) == len(cards)
    counter = {c["id"]: Counter() for c in cards}
    records = []
    for d in sorted(ROOT.glob("generation/D0-*/*")):
        past = []
        events = read(d / "timeline.json")
        for e in events:
            if e["event_type"] != "decision_window":
                continue
            triggers = [dict(kind=k, event=i) for k, i in zip(e["kinds"], e["sources"])][-10:]
            shown, s = transfer(cards, triggers, past)
            past.append(dict(experience_ids=[x["id"] for x in shown], **s))
            if not shown:
                continue
            state = e["pre_state"]
            active = set(state["bindings"]) - set(state["parked"]) - {"A"}
            for c in shown:
                q = counter[c["id"]]
                q["shown"] += 1
                q["without_active_peer"] += int(not active)
                prefix = events[: e["event_id"] - 1]
                recruited = any(
                    x["event_type"] == "organization_result"
                    and x.get("operation") == "ADD_MEMBER"
                    and x["status"] == "activated"
                    for x in prefix
                )
                q["never_assigned_peer"] += int(not recruited)
                q["prior_conflict"] += int(
                    any(
                        x["event_type"] == "artifact_checkpoint" and x["status"] == "conflict"
                        for x in prefix
                    )
                )
                q["late_under_one_million"] += int(e["remaining"] < 1000000)
                records.append(
                    dict(
                        task=d.name,
                        seed=d.parent.name,
                        window=e["event_id"],
                        trigger=c["trigger"],
                        key=c["id"],
                        active_peers=sorted(active),
                    )
                )
    fixed(CACHE / "offline-replay.json", records)
    fixed(
        ART / "trigger-check.json",
        dict(
            method="G2 D0 trigger replay only. Does not test decisions, causal effects, or whether dependencies actually hold.",
            cards=cards,
            counts=counter,
        ),
    )
    print(counter)


if __name__ == "__main__":
    main()
