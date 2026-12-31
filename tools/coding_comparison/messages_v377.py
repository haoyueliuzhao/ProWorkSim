"""Outcome-blind reference extraction from actual G1 owner requests, jobs and incoming messages."""

from source_v377 import ROOT, LOCAL, read, fixed, ART
from packets_v376 import trace_actions
from collections import Counter
import json


def audit():
    groups = [{}, {}, {}]
    sizes = [0, 0, 0]
    mapping = {}
    for f in sorted(ROOT.glob("*.json")):
        if f.name == "manifest.json":
            continue
        a = read(f)
        group = a["arms"]["D0"]
        claims = [x for x in group["trace"]["findings"] if x["kind"] == "send"]
        if not claims:
            continue
        d = ROOT.parent / "generation" / ("D0-" + str(a["seed"])) / a["iid"]
        tl = read(d / "inflight.json")["timeline"]
        ev = read(d / "timeline.json")
        actions = trace_actions(d)

        def action(e):
            public = [x for q in e.get("requests", []) for x in actions.get(q, [])]
            text = " ".join(
                str(i.get("command", "")) + " " + str(i.get("path", "")) for i in public
            ).strip()
            if not text and not e.get("paths"):
                return
            return [
                e["event_id"],
                e["actor"],
                (e["project_version"] or "")[:7],
                e.get("paths") or text[:130],
            ]

        shots = [action(e) for e in ev if e["event_type"] in ("artifact_checkpoint", "action")]
        shots = [x for x in shots if x]
        messages = []
        for x in claims:
            e = ev[x["event"] - 1]
            if e["target"] != "A" or e.get("has_patch"):
                continue
            text = tl["messages"][x["ref"]].get("verbatim") or e.get("claim", "")
            messages.append(
                dict(
                    event=x["event"],
                    id=x["ref"],
                    actor=x["author"],
                    seen_by_A=x["presented"],
                    prior_peer_ids=x["prior_peer_material"],
                    inspection=x["private_inspections"],
                    text=" ".join(text.split())[:780],
                )
            )
        if not messages:
            continue
        name = "B%02d" % (len(mapping) + 1)
        mapping[name] = dict(pair=f.stem, reports=[v["id"] for v in messages])
        single = [e for e in a["arms"]["S"]["events"] if e["event_type"] == "artifact_checkpoint"]
        row = dict(
            issue=tl["task"]["issue"][:700],
            messages=messages,
            actions=shots,
            S_changes=[[e["event_id"], e.get("paths")] for e in single][:8],
        )
        k = sizes.index(min(sizes))
        sizes[k] += len(json.dumps(row))
        groups[k][name] = row
    print(sizes)
    fixed(ART / "blind-index.json", mapping)
    for k, g in enumerate(groups):
        fixed(LOCAL / f"messages-{k}.json", g)
        print(k, len(g), sum(len(v["messages"]) for v in g.values()))


if __name__ == "__main__":
    audit()
