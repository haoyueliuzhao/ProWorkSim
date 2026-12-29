"""Produce paired task feedback for the next generation strategy. Never infer adoption from timing."""

import sys
from collections import Counter
import random
from native_v371 import ART, groups, r
from curate_v371 import write_new


def preregister():
    sets = groups()
    plan = r.read(ART / "panel.json")
    rng = random.Random(37101)
    jobs = []
    for iid in sets["G2"]:
        arms = ["S", "D0", "DA", "D9"]
        rng.shuffle(arms)
        jobs.extend([[iid, a + "-37101"] for a in arms])
    final = dict(sets, **{g: plan["groups"][g] for g in ["G3", "G4", "G5"]})
    assert len(set(sum(final.values(), []))) == 150
    write_new(
        ART / "sequence.json",
        dict(
            groups=final,
            order_g2=jobs,
            arm_map=dict(
                S="OpenHands single",
                F3="fixed team of three",
                D0="dynamic without memory",
                DA="D0 + Astra G1",
                D9="D0 + 9B G1",
            ),
            seed=37101,
            order="paired, shuffled per task",
            transitions=[
                "G1 -> two frozen libraries",
                "G2 -> paired feedback, two strategy revisions; both use 9B to generate G3 advice",
                "G3 -> compare revisions, retain 9B on inconclusive difference",
                "G4 -> update from observed feedback",
                "G5 -> S/F3/D0/D+E, frozen before any outcome, never update on G5",
            ],
            comparison="correct deliveries, code passes, team tokens per success; no credit for display alone",
            g1_hash=r.digest(ART / "g1.json"),
        ),
    )


def paired(root):
    sequence = r.read(ART / "sequence.json")
    assert r.read(ART / "g2.json")["jobs"] == sequence["order_g2"]
    results = r.read(root / "results.json")
    assert [(x["task"], x["arm"]) for x in results] == list(map(tuple, sequence["order_g2"]))
    records = []
    for iid in sequence["groups"]["G2"]:
        block = {x["arm"].split("-")[0]: x for x in results if x["task"] == iid}
        base = block["D0"]
        for arm in ["DA", "D9"]:
            tested = block[arm]
            pair = dict(task=iid, arm=arm, reference=base, run=tested)
            if base["unknown"] or tested["unknown"]:
                pair["outcome"] = "unknown"
            else:
                gain = int(tested["correct"]) - int(base["correct"])
                pair.update(
                    outcome={1: "win", 0: "tie", -1: "loss"}[gain],
                    extra_tokens=tested["tokens"] - base["tokens"],
                )
            # Match menu input to the recorded request, without copying any private model output.
            d = root / "generation" / tested["arm"] / iid
            calls = {}
            for path in d.glob("calls/OSA/*/response.json"):
                import json

                req = r.read(path.with_name("request.json"))
                state = json.loads(req["messages"][1]["content"])
                calls[r.read(path)["id"]] = [x["id"] for x in state.get("experience", [])]
            ev = r.read(d / "timeline.json") if (d / "timeline.json").exists() else []
            actual = Counter()
            for e in ev:
                if e["event_type"] != "partner_decision":
                    continue
                refs = calls.get(e.get("request"))
                if refs is None:
                    continue
                assert refs == ev[e["source_event"] - 1]["experience_ids"]
                actual.update(refs)
            pair.update(appeared_in_requests=actual, adoption="unreviewed", impact="unknown")
            records.append(pair)
    return records


if __name__ == "__main__":
    if sys.argv[1] == "register":
        preregister()
    elif sys.argv[1] == "feedback":
        write_new(ART / "paired-feedback.json", paired(r.DATA / "runs/local-v371g2"))
