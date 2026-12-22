"""Combine externally adjudicated evidence units, not messages or raw string similarity."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from statistics import mean


def score(rows):
    totals = defaultdict(Counter)
    scores = defaultdict(list)
    seen = set()
    for r in rows:
        key = (r["task"], r["arm"])
        if key in seen:
            raise ValueError("Duplicate cell")
        seen.add(key)
        if not r.get("review_id"):
            continue
        group = r["arm"].split("_")[0]
        c = totals[group]
        c["judged"] += 1
        sim = r.get("hypothesis_similarity")
        if sim is not None:
            if sim not in (0, 0.5, 1) or not r.get("semantic_basis"):
                raise ValueError("Use the mechanism rubric and give evidence")
            scores[group].append(1 - sim)
        units = set()
        for v in r["units"]:
            if not v["source_events"] or v["unit"] in units:
                raise ValueError("Missing provenance or duplicate evidence")
            units.add(v["unit"])
            if not v["valid"]:
                continue
            c["valid"] += 1
            if not v["independent"] or not v["nonduplicate"]:
                continue
            c["unique"] += 1
            if v.get("counterexample"):
                c["counterexamples"] += 1
            if v.get("official_relevance") is True:
                c["relevant"] += 1
            if v.get("official_relevance") is not None:
                c["relevance_known"] += 1
            if v["author"] == r["owner"]:
                continue
            c["peer"] += 1
            if v.get("owner_action") in ("accept", "reject", "defer", "confirm"):
                if not v.get("owner_events"):
                    raise ValueError("Unsupported disposition")
                c["considered"] += 1
                if v.get("changed") is not None:
                    c["change_known"] += 1
                    c["changed"] += int(v["changed"] is True)
        if r.get("unsupported_disagreement") is not None:
            c["disagreement_reviewed"] += 1
            c["unsupported"] += int(r["unsupported_disagreement"] is True)

    def frac(a, b):
        return a / b if b else None

    return {
        g: dict(
            counts=c,
            hypothesis_n=len(scores[g]),
            hypothesis_distance=mean(scores[g]) if scores[g] else None,
            distinct=frac(c["unique"], c["valid"]),
            considered=frac(c["considered"], c["peer"]),
            changed=frac(c["changed"], c["change_known"]),
            disagreement=frac(c["unsupported"], c["disagreement_reviewed"]),
            relevance=frac(c["relevant"], c["relevance_known"]),
        )
        for g, c in totals.items()
    }


if __name__ == "__main__":
    print(json.dumps(score(json.loads(Path(sys.argv[1]).read_text())), indent=2))
