"""After-review diagnosis. Never modify the frozen menu or drop a trial."""

import json
from collections import Counter
from panel_v383 import CACHE, ART, read, fixed


def labels(state):
    return {k for k, s in state["requirements"].items() if s.strip().casefold() == "description"}


def audit():
    rows = read(ART / "actions.json")
    judgement = read(ART / "scope.json")
    counts = Counter()
    proposals = {}
    for q, case in read(ART / "plan.json")["panel"].items():
        req = read(CACHE / "requests" / f"{q}1B.json")
        s = json.loads(req["messages"][1]["content"])
        ids = labels(s)
        tag = "main" if case["ids"] else "control"
        counts[tag + "_cases"] += 1
        counts[tag + "_R2_description"] += int("R2" in ids)
        counts[tag + "_heading_count"] += len(ids)
        counts[tag + "_active_cases"] += int(
            any(
                k != "A" and v["status"] == "active" and v["task"].get("input_case") in ids
                for k, v in s["members"].items()
            )
        )
        for key, row in rows.items():
            if row["case"] != q:
                continue
            scopes = [x for x in row["scope_keys"] if x[1] in ids]
            if not scopes:
                continue
            uid = judgement["cases"][key]
            proposals[key] = dict(scopes=scopes, ratings=[judgement[r][uid]["fit"] for r in "ab"])
    fixed(ART / "headings.json", dict(counts=counts, new_scopes=proposals))
    print(counts, proposals)


if __name__ == "__main__":
    audit()
