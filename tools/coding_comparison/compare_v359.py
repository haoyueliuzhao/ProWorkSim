"""Read-only, matched D-only observations. Never read scores from within the agent."""

from collections import Counter
import json
from pathlib import Path
import sys


def read(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def observe(root, task):
    folder = root / "generation/D" / task
    term = read(folder / "terminal.json", {})
    grade = read(root / "scores/D" / task / "score.json", {})
    events = read(folder / "timeline.json", [])
    counts = Counter(e["event_type"] for e in events)
    usage = Counter()
    for path in folder.glob("calls/*/*/response.json"):
        record = read(path, {}).get("usage") or {}
        if "total_tokens" in record:
            usage[path.parents[1].name] += record["total_tokens"]
    tokens = sum(usage.values())
    empty = term.get("empty_candidate", grade.get("reason") == "empty_candidate")
    code = grade.get("resolved")
    known = bool(term) and type(code) is bool
    checks = [
        e["result"] for e in events if e["event_type"] == "artifact_review" and e["actor"] == "B"
    ]
    contrasts = [
        r
        for r in checks
        if r.get("probe_blob")
        and (ref := r.get("reference"))
        and ref.get("probe_blob") == r["probe_blob"]
        and ref.get("invocation") == r.get("invocation")
        and ref.get("tests")
        and r.get("tests")
        and {r["status"], ref["status"]} <= {"passed", "failed"}
    ]
    return dict(
        code=code if known else None,
        nonempty_finish=bool(term.get("finished") and not empty) if term else None,
        correct=bool(code and term["finished"] and not empty) if known else None,
        empty=empty if term else None,
        tokens=tokens,
        usage=dict(usage),
        reconciled=tokens == term["tokens"] if term else None,
        owner_progress_windows=sum(
            "owner_progress" in e.get("kinds", [])
            for e in events
            if e["event_type"] == "decision_window"
        ),
        standby=counts["partner_standby"],
        recalls=counts["partner_recalled"],
        peer_checks=len(checks),
        compared_probes=len(contrasts),
        baseline_fail_candidate_pass=sum(
            r["reference"]["status"] == "failed" and r["status"] == "passed" for r in contrasts
        ),
    )


def compare(runs):
    plan = read(Path(__file__).resolve().parents[2] / "artifacts/local-v359/protocol.json")
    pairs = {}
    for task, arm in plan["jobs"]:
        assert arm == "D"
        pairs[task] = {
            label: observe(runs / name, task)
            for label, name in [("previous", "local-v358r2fix/b"), ("current", "local-v359")]
        }
    assert len(pairs) == 4
    complete = [p for p in pairs.values() if all(r["correct"] is not None for r in p.values())]
    result = dict(scored_pairs=len(complete), paired_summary=None, rows=pairs)
    if len(complete) == 4:
        result["paired_summary"] = {
            label: {
                key: sum(p[label][key] for p in complete)
                for key in ("code", "correct", "nonempty_finish", "empty")
            }
            for label in ("previous", "current")
        }
        if all(r["reconciled"] for p in complete for r in p.values()):
            for label, summary in result["paired_summary"].items():
                summary["tokens"] = sum(p[label]["tokens"] for p in complete)
                summary["mean_tokens"] = summary["tokens"] / 4
    return result


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2))
