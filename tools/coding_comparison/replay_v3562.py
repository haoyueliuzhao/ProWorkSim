"""Replay actual v356 scheduling requests against the recipient-specific contract."""

# ruff: noqa: E402
from pathlib import Path
import sys
import csv
import json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.compact import menu_ids


def replay():
    root = ROOT / "artifacts/local-v356-review"
    with (root / "calls.csv").open() as stream:
        all_calls = list(csv.DictReader(stream))
    with (root / "cells.csv").open() as stream:
        runs = {
            (r["task"], r["seed"]): r["run"] for r in csv.DictReader(stream) if r["group"] == "M0"
        }
    wires = {}
    for (iid, seed), run in runs.items():
        for r in (ROOT / f"runs/local-{run}/generation/M0_{seed}" / iid).glob(
            "calls/OSA/*/response.json"
        ):
            wires[json.loads(r.read_bytes())["id"]] = r
    rows = []
    for x in all_calls:
        if x["cause"] != "visibility" and not (
            x["status"] == "accepted" and x["ops"] == "SET_SCHEDULE"
        ):
            continue
        path = wires[x["id"]]
        facts = json.loads(
            json.loads(path.with_name("request.json").read_bytes())["messages"][1]["content"]
        )
        ops = json.loads(path.read_bytes())["choices"][0]["message"]["tool_calls"]
        data = json.loads(
            next(f["function"]["arguments"] for f in ops if f["function"]["name"] == "SET_SCHEDULE")
        )
        member = data.get("next_member", facts["organization"]["integrator"])
        allowed = menu_ids(facts["organization"], facts["recent"], member)
        illegal = sorted(set(data.get("focus_events", [])) - set(allowed))
        assert bool(illegal) == (x["cause"] == "visibility")
        rows.append(dict(request=x["id"], recipient=member, allowed=allowed, excluded=illegal))
    assert len(rows) == 210 and sum(bool(x["excluded"]) for x in rows) == 55
    return dict(rejected_hidden=55, retained_valid=155, model_calls=0, results=rows)


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
