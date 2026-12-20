"""Summarize actual receipt-level use and frozen action proxies. Do not read reasoning."""

from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "src")]
from checkpoint_v340 import ART, SAVE
from native_v339 import read, write, digest
from proworksim_coding.timing_policy import parse


def audit():
    run = ROOT / "runs/local-v340"
    rules = read(ART / "review-rules.json")
    plan = read(ART / "protocol.json")
    rows = read(run / "summary.json")
    assert len(rows) == 16 and [[x["key"], x["condition"]] for x in rows] == plan["jobs"]
    out = []
    for row in rows:
        k, a = row["key"], row["condition"]
        paths = list((run / "generation" / a / k).glob("calls/OSA/*/response.json"))
        if row.get("technical_unknown"):
            out.append(dict(**row, compatible=None))
            continue
        (path,) = paths
        ans = read(path)
        wire = read(path.with_name("request.json"))
        frozen = SAVE / k / (a + ".json")
        assert digest(frozen) == plan["files"][str(frozen.relative_to(ROOT))]
        assert all(wire[f] == v for f, v in read(frozen).items())
        assert ans["id"] == row["response_id"] and row["tokens"] == ans["usage"]["total_tokens"]
        d = row["decision"]
        if d["action"] != "invalid":
            assert parse(ans, wire) == d
        proxy = d.get("option", d.get("schedule", d.get("missing", "invalid")))
        out.append(
            dict(
                **row,
                prompt=ans["usage"]["prompt_tokens"],
                completion=ans["usage"]["completion_tokens"],
                compatible=proxy in rules[k],
            )
        )
    summary = {}
    for a in ("T0", "T1"):
        part = [r for r in out if r["condition"] == a]
        summary[a] = dict(
            actions=dict(Counter(r.get("decision", {}).get("action", "unknown") for r in part)),
            compatible=sum(r["compatible"] is True for r in part),
            scheduled_only=sum(bool(r.get("order")) and not r["dimensions"] for r in part),
            **{j: sum(r.get(j, 0) for r in part) for j in ("prompt", "completion", "tokens")},
        )
    candidates = [
        r["key"]
        for r in out
        if r["key"] in rules["structural_screen"]
        and r["compatible"]
        and r["condition"] == "T1"
        and r["dimensions"]
    ]
    return dict(summary=summary, screen=candidates, points=out)


if __name__ == "__main__":
    results = audit()
    write(ART / "decision-audit.json", results)
    print(json.dumps(results["summary"]), results["screen"])
