"""Check when a public product was referenced, avoiding substring and future-event matches."""

import re, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from collaboration_v375 import OUT, ROOT, read, label, folder, dump, fixed


def references():
    links = []
    rows = read(ROOT / "v374-measure-reconciled/paired.json")["scored"]
    groups = {}
    for a in "SFD":
        sub = [x for x in rows if x["arm"][0] == a]
        groups[a] = dict(
            near_budget=sum(x["tokens"] >= 4500000 for x in sub),
            near_budget_failure=sum(x["tokens"] >= 4500000 and not x["correct"] for x in sub),
            failure_token_share=sum(x["tokens"] for x in sub if not x["correct"])
            / sum(x["tokens"] for x in sub),
        )
    for x in rows:
        arm = x["arm"]
        iid = x["task"]
        if not arm.startswith("D-"):
            continue
        ids = {}
        for e in read(folder(iid, arm) / "timeline.json"):
            if e["event_type"] == "send" and e["target"] == "A":
                ids[e["finding"]] = e["event_id"]
            if e["event_type"] != "partner_decision" or e["status"] != "accepted":
                continue
            keys = sorted(set(re.findall(r"\bF\d+\b", str(e.get("arguments") or {}))) & ids.keys())
            if keys:
                links.append(
                    dict(
                        task=label(iid),
                        arm=arm,
                        decision=e["event_id"],
                        operation=e["operation"],
                        referenced="|".join(keys),
                        source="|".join(str(ids[k]) for k in keys),
                    )
                )
    dump(OUT / "osa-references.csv", links)
    fixed(
        OUT / "links.json",
        dict(
            counts=Counter(x["operation"] for x in links),
            runs=len({(x["task"], x["arm"]) for x in links}),
            costs=groups,
        ),
    )
    print(len(links), groups)


if __name__ == "__main__":
    references()
