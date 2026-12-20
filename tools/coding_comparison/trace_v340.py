"""Read-only post-run checks. Missing receipts, scores and unknowns are never successes."""

import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v340"


def read(path):
    return json.loads(path.read_bytes())


def relaxed():
    data = read(ART / "decision-audit.json")
    result = []
    for row in data["points"]:
        if row["decision"]["action"] != "invalid":
            continue
        k = row["key"]
        path = ROOT / "runs/local-v340/generation" / row["condition"] / k
        (file,) = path.glob("calls/OSA/*/response.json")
        msg = read(file)["choices"][0]["message"]
        (call,) = msg["tool_calls"]
        obj = json.loads(call["function"]["arguments"])
        if obj.get("choice") == "KEEP" and set(obj) == {"choice", "focus"}:
            reason = "missing schedule only"
        elif obj == {"choice": "ABSTAIN", "missing": "verification"}:
            reason = "verification rather than validation"
        else:
            reason = "unknown"
        result.append(dict(key=k, raw=obj, reason=reason))
    return result


def trace(arm):
    plan = read(ART / "single-exploratory-pair.json")
    run = ROOT / "runs/local-v340c"
    instance = plan["jobs"][0][0]
    folder = run / "generation" / arm / instance
    end = folder / "terminal.json"
    score = run / "scores" / arm / instance / "score.json"
    timeline = folder / "timeline.json"
    calls = 0
    tokens = 0
    for f in folder.glob("calls/*/*/response.json"):
        try:
            receipt = read(f)
        except json.JSONDecodeError:
            continue
        calls += 1
        tokens += receipt["usage"]["total_tokens"]
    report = dict(calls=calls, new_tokens=tokens, final=None, official=None)
    if timeline.exists():
        data = read(timeline)
        start = next(i for i, e in enumerate(data) if e["event_type"] == "resume")
        entries = data[start:]
        actions = [e for e in entries if e["event_type"] == "action"]
        sends = {e["finding"]: e for e in entries if e["event_type"] == "send"}
        seen = {e["target"]: e for e in entries if e["event_type"] == "presented"}
        report.update(
            first_actions=[r["actor"] for r in actions[:3]],
            actions=dict(Counter(x["actor"] for x in actions)),
            events=dict(Counter(x["event_type"] for x in entries)),
            mail=[
                dict(
                    finding=f,
                    author=x["actor"],
                    recipient=x["target"],
                    version=x["project_version"],
                    seen_in=seen.get(f, {}).get("request"),
                    seconds_to_observed_input=round(seen[f]["observed_time"] - x["event_time"], 2)
                    if f in seen
                    else None,
                )
                for f, x in sends.items()
            ],
        )
    if end.exists():
        final = read(end)
        assert final["prefix"] == plan["prefix"] and final["accounted"] <= plan["team"]
        report.update(
            final=final,
            token_gap=final["tokens"] - tokens,
            verified_final=[
                e["event_id"]
                for e in entries
                if e["event_type"] == "verified"
                and e["status"] == "current"
                and e["project_version"] == final["tree"]
            ],
        )
        if score.exists():
            value = read(score).get("resolved")
            report.update(
                official=value,
                correct_delivery=final["finished"] and value if type(value) is bool else None,
            )
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            dict(sensitivity=relaxed(), arms={a: trace(a) for a in ["KEEP", "ADAPT"]}),
            ensure_ascii=False,
            indent=2,
        )
    )
