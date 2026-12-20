"""Read-only status from the current experiment folders. Ignore partial atomic writes."""

from pathlib import Path
from collections import Counter
import json
import sys

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def status(version):
    data = Path.cwd() if (Path.cwd() / "runs/benchmark-intake-20261130").is_dir() else ROOT
    root = data / "runs" / ("local-" + version)
    plan = read(ROOT / "artifacts" / ("local-" + version) / "protocol.json")
    if not plan and data != ROOT:
        plan = read(data / "artifacts" / ("local-" + version) / "protocol.json")
    if not plan:
        return dict(
            stage=version,
            status="no pairs"
            if (ROOT / "artifacts" / ("local-" + version) / "no-eligible-pairs.json").exists()
            else "not frozen",
        )
    f = root / "progress.jsonl"
    events = []
    if f.exists():
        for line in f.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    slots = {}
    by_job = {}
    for e in events:
        if e["event"] in ("loading", "ready", "released", "replica_unavailable"):
            m = slots.setdefault(str(e["slot"]), {})
            m.update({k: v for k, v in e.items() if k in ("card", "capacity", "event")})
        if e.get("arm"):
            by_job.setdefault((e["task"], e["arm"]), {})[e["event"]] = e
    groups = {}
    rows = []
    for iid, arm in plan["jobs"]:
        counts = groups.setdefault(arm, Counter())
        counts["planned"] += 1
        job = by_job.get((iid, arm), {})
        d = root / "generation" / arm / iid
        end = read(d / "terminal.json")
        timeline = read(d / "timeline.json") or []
        score = read(root / "scores" / arm / iid / "score.json")
        calls = list((d / "calls").glob("*/*/response.json"))
        tokens = end.get("tokens")
        if tokens is None:
            tokens = sum(read(p).get("usage", {}).get("total_tokens", 0) for p in calls)
        if "generate" not in job:
            phase = "paused" if (root / "PAUSE").exists() else "queued"
        elif not end:
            phase = "interrupted" if "generate_end" in job else "generating"
        elif type(score.get("resolved")) is bool:
            phase = "scored"
        elif "score_end" in job:
            phase = "grading_unknown"
        else:
            phase = "scoring"
        counts[phase] += 1
        counts["tokens"] += tokens
        counts["code"] += score.get("resolved") is True
        counts["finished"] += end.get("finished") is True
        counts["correct"] += bool(end.get("finished") and score.get("resolved") is True)
        if phase not in {"queued", "paused"}:
            actions = (
                timeline[
                    max(
                        (x["event_id"] for x in timeline if x["event_type"] == "resume"), default=0
                    ) :
                ]
                if version in ("v345", "v348")
                else timeline
            )
            opening = next((e for e in timeline if e["event_type"] == "opening"), None)
            rows.append(
                dict(
                    task=iid,
                    arm=arm,
                    phase=phase,
                    calls=len(calls),
                    tokens=tokens,
                    initial_members=len(opening["graph"]["team"]) if opening else None,
                    fallback=any(e["event_type"] == "opening_fallback" for e in timeline),
                    boundary=(d / "boundary.json").exists(),
                    decisions=Counter(
                        e.get("decision", {}).get("action", "invalid")
                        for e in actions
                        if e["event_type"] == "assessment"
                    ),
                    resolved=score.get("resolved"),
                    applied=sum(
                        e["event_type"] == "artifact_checkpoint" and e["status"] == "applied"
                        for e in actions
                    ),
                    integrated=sum(
                        e["event_type"] == "artifact_checkpoint" and e["status"] == "integrated"
                        for e in actions
                    ),
                )
            )
    return dict(
        stage=version,
        dispatch_paused=(root / "PAUSE").exists(),
        slots=slots,
        groups=groups,
        rows=rows,
        last_event=events[-1]["event"] if events else None,
    )


if __name__ == "__main__":
    for v in sys.argv[1:] or ["v347", "v348"]:
        if v not in {"v344", "v345", "v347", "v348"}:
            raise SystemExit("unknown stage")
        print(json.dumps(status(v), indent=2))
