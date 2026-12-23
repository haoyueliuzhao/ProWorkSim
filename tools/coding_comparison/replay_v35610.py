"""Read the old inputs only. No adaptation of scores, actions or actor history."""

from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.owner_feedback import reactions, comparison  # noqa:E402
from proworksim_coding.public_checks import public_arguments, public_schema  # noqa:E402
from jsonschema import Draft7Validator  # noqa:E402


def load(p):
    return json.loads(p.read_bytes())


def replay():
    run = ROOT.parent / "ProWorkSim/runs/local-v356r9a/generation"
    stats = Counter()
    rows = []
    for d in sorted(run.glob("*/*")):
        timeline = load(d / "timeline.json")
        if d.parent.name == "D":
            response = reactions(timeline)
            for decision in timeline:
                if decision["event_type"] != "partner_decision":
                    continue
                for i in decision["sources"]:
                    x = response[i]
                    assert x["action"] > decision["event_id"]
                    event = timeline[i - 1]
                    rows.append(
                        dict(
                            task=d.name,
                            signal=i,
                            old_decision=decision["event_id"],
                            first_response=x,
                            comparison=comparison(event["result"]) if "result" in event else None,
                        )
                    )
        for p in d.glob("calls/*/*/response.json"):
            res = load(p)
            for item in res["choices"][0]["message"].get("tool_calls") or []:
                f = item["function"]
                if f["name"] != "public_test":
                    continue
                args = json.loads(f["arguments"])
                tool = next(
                    u["function"]
                    for u in load(p.with_name("request.json"))["tools"]
                    if u["function"]["name"] == "public_test"
                )
                params = tool["parameters"]
                old = set(args) - set(params["properties"])
                public_schema(tool)
                failure = public_arguments(params, args)
                assert Draft7Validator(params).is_valid(args) == (failure is None)
                stats[
                    "still_invalid" if failure else "recovered_arguments" if old else "valid"
                ] += 1
    assert len(rows) == 6
    data = dict(historical_calls=stats, old_decision_timing=rows, model_calls=0)
    print(stats, [(r["task"], r["old_decision"], r["first_response"]["action"]) for r in rows])
    (ROOT / "artifacts/local-v35610/replay.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    replay()
