"""Budget includes failures, policy, corrections and summaries. Unknown outcomes are not losses."""

from collections import Counter
from pathlib import Path
import json
from measure_v351 import load
from measure_v356 import outcomes


def measure(root, plan):
    rows = []
    groups = {}
    matches = {}
    for iid, k in plan["jobs"]:
        d = root / "generation" / k / iid
        meta = load(d / "arm.json")
        grade = load(root / "scores" / k / iid / "score.json")
        term = load(d / "terminal.json")
        usage = Counter()
        for f in d.glob("calls/*/*/response.json"):
            if not f.stat().st_size:
                continue
            try:
                u = load(f)["usage"]
            except (ValueError, KeyError):
                continue
            usage[f.parents[1].name] += u["total_tokens"]
            usage["input"] += u["prompt_tokens"]
            usage["output"] += u["completion_tokens"]
        events = load(d / "timeline.json") or []
        decisions = [e for e in events if e["event_type"] == "partner_decision"]
        tokens = usage["input"] + usage["output"]
        rows.append(
            dict(
                task=iid,
                group=k,
                **outcomes(term, grade),
                termination=term.get("termination"),
                seconds=meta.get("seconds"),
                tokens=tokens,
                usage=usage,
                accounted=meta.get("logical") == tokens == term.get("tokens"),
                accepted=Counter(e["operation"] for e in decisions if e["status"] == "accepted"),
                invalid=sum(e["status"] == "invalid" for e in decisions),
                reassigned=sum(e["event_type"] == "partner_reassigned" for e in events),
                retired=sum(e["event_type"] == "partner_retired" for e in events),
            )
        )
    for g in "SFD":
        part = [r for r in rows if r["group"] == g]
        groups[g] = dict(
            scored=sum(r["code"] is not None for r in part),
            code=sum(r["code"] is True for r in part),
            delivered=sum(r["success"] is True for r in part),
            tokens=sum(r["tokens"] for r in part),
        )
    for g in "SF":
        scores = {}
        for r in rows:
            if r["group"] not in (g, "D") or r["code"] is None or r["success"] is None:
                continue
            scores.setdefault(r["task"], {})[r["group"]] = r["success"]
        pairs = {i: v["D"] - v[g] for i, v in scores.items() if len(v) == 2}
        matches["D-" + g] = dict(
            n=len(pairs), net=sum(pairs.values()) if pairs else None, by_issue=pairs
        )
    return dict(groups=groups, paired=matches, rows=rows, probe=load(root / "probe/result.json"))


if __name__ == "__main__":
    code = Path(__file__).resolve().parents[2]
    print(
        json.dumps(
            measure(
                code.parent / "ProWorkSim/runs/local-v356r9a",
                load(code / "artifacts/local-v3569/protocol.json"),
            ),
            indent=2,
        )
    )
