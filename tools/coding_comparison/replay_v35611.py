"""Replay only pre-execution argument admission, no claims about model behavior or test outcomes."""

from collections import Counter
import json
from pathlib import Path
import sys
from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.public_checks import public_contract, checked_public  # noqa: E402


def replay():
    stats = Counter()
    rows = []
    for d in sorted((ROOT.parent / "ProWorkSim/runs/local-v356r10/generation").glob("*/*")):
        old = {
            e["call"]: e
            for e in json.loads((d / "timeline.json").read_bytes())
            if e["event_type"] == "public_test_arguments"
        }
        for path in sorted(d.glob("calls/*/*/response.json")):
            response = json.loads(path.read_bytes())
            for call in response["choices"][0]["message"].get("tool_calls") or []:
                if call["function"]["name"] != "public_test":
                    continue
                rec = old.pop(call["id"])
                wire = json.loads(path.with_name("request.json").read_bytes())
                fn = next(
                    t["function"] for t in wire["tools"] if t["function"]["name"] == "public_test"
                )
                public_contract(
                    fn, fn["parameters"]["properties"].get("finding", {}).get("enum", [])
                )
                raw = json.loads(call["function"]["arguments"])
                valid = Draft7Validator(fn["parameters"]).is_valid(raw)
                err = checked_public(fn["parameters"], raw)
                assert valid == (err is None)
                key = rec["status"] + "->" + ("valid" if valid else "rejected")
                stats[key] += 1
                rows.append(
                    dict(
                        task=d.name,
                        group=d.parent.name,
                        event=rec["event_id"],
                        old_field=rec.get("field"),
                        transition=key,
                        field=err["field"] if err else None,
                        effective_timeout=raw.get("timeout") if valid else None,
                    )
                )
        assert not old
    assert len(rows) == 55 and not stats["valid->rejected"]
    out = ROOT / "artifacts/local-v35611/replay.json"
    out.write_text(
        json.dumps(dict(model_calls=0, executions=0, stats=stats, rows=rows), indent=2) + "\n"
    )
    print(stats)


if __name__ == "__main__":
    replay()
