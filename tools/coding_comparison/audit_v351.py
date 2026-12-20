"""Read-only paired analysis. Unknown grades, non-deployable claims and repetitions stay separate."""

import json
from pathlib import Path
from collections import Counter


def read(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_bytes())


def compare(group, a, b):
    common = [k for k, g in group.items() if all(g[x]["code"] is not None for x in (a, b))]
    out = {}
    for key in ("code", "delivery"):
        delta = {k: int(group[k][a][key]) - int(group[k][b][key]) for k in common}
        out[key] = dict(
            wins=[k for k, v in delta.items() if v > 0],
            losses=[k for k, v in delta.items() if v < 0],
            ties=sum(v == 0 for v in delta.values()),
        )
    return dict(known=len(common), excluded=sorted(set(group) - set(common)), **out)


def audit(root, profile="local-v351"):
    manifest = read(root / "artifacts" / profile / "protocol.json")
    panel = read(root / "artifacts/local-v351/panel.json")
    fresh = {x["instance_id"] for x in panel["rows"] if not x["historical_id"]}
    work = root / "runs" / profile
    counts = Counter()
    sets = {}
    details = []
    for task, a in manifest["jobs"]:
        run = work / "generation" / a / task
        arm = read(run / "arm.json", {})
        t = read(run / "terminal.json", {})
        grade = read(work / "scores" / a / task / "score.json", {}).get("resolved")
        if type(grade) is not bool:
            grade = None
        org = read(run / "organization.json", {})
        ev = read(run / "timeline.json", [])
        start = max((x["event_id"] for x in ev if x["event_type"] == "resume"), default=0)

        def ts(i):
            return ev[i - 1]["observed_time"] if i else None

        def diff(i, j):
            return round(ts(j) - ts(i), 3) if i and j else None

        phases = {
            e["actor"]
            for e in ev
            if e["event_type"] == "context_presented" and e["status"] == "independent"
        }
        reviews = [e for e in ev[start:] if e["event_type"] == "review"]
        active = {
            x["source_event"]: x["event_id"]
            for x in ev[start:]
            if x["event_type"] == "transition" and x["status"] == "ACTIVE"
        }
        closed = {x["source_event"]: x["event_id"] for x in ev if x["event_type"] == "mismatch_end"}
        gaps = []
        for review in reviews:
            i = review["event_id"]
            for key, origin in review["gaps"].items():
                end = closed.get(origin)
                gaps.append(
                    dict(
                        key=key,
                        detected=origin,
                        review=i,
                        disappeared=end,
                        seconds_to_review=diff(origin, i),
                        seconds_until_gone=diff(i, end),
                    )
                )
        transfers = []
        reg = org.get("registry", {})
        for key, x in reg.get("receipts", {}).items():
            p = reg["items"][x["artifact"]]
            by = x["author"]
            seen = x["file_seen"] if x["file_seen"] else x["seen"]
            prior = [
                e
                for e in ev[: x["sent"] - 1]
                if e["actor"] == by and e["event_type"] in ("presented", "attachment_presented")
            ]
            before = x["applied"]
            latest = (
                next(
                    (
                        e["project_version"]
                        for e in reversed(ev[: before - 1])
                        if e["actor"] == by and e["event_type"] == "action"
                    ),
                    None,
                )
                if before
                else None
            )
            transfers.append(
                dict(
                    id=key,
                    author=by,
                    to=x["recipient"],
                    file=bool(p["files"]),
                    private_start=by in phases,
                    earlier_incoming=len(prior),
                    present=x["seen"],
                    attachment=x["file_seen"],
                    declared=x["reported_use"],
                    applied=before,
                    producer_tree_changed_at_apply=latest != p["tree"] if latest else None,
                    integrated=x["integrated"],
                    retained=x["files_in_export"],
                    tested=x["tested_on_export"],
                    send_to_present_seconds=diff(x["sent"], seen),
                    present_to_application_seconds=diff(seen, before),
                    reviews_showing_report=[e["event_id"] for e in reviews if key in e["evidence"]],
                )
            )
        changes = [
            dict(
                proposed=x["event_id"],
                dimensions=x["structural"],
                active=active.get(x["event_id"]),
                seconds_to_activation=diff(x["event_id"], active.get(x["event_id"])),
            )
            for x in ev[start:]
            if x["event_type"] == "proposal"
        ]
        counts[
            "scored"
            if grade is not None
            else "interrupted"
            if (run / "interruption.json").exists()
            else "awaiting_score"
            if t
            else "live"
            if run.is_dir()
            else "not_started_or_preparing"
        ] += 1
        rec = dict(
            task=task,
            arm=a,
            code=grade,
            delivery=bool(t.get("finished") and grade) if grade is not None else None,
            logical=arm.get("logical"),
            opening_hash=arm.get("opening", {}).get("hash"),
            changes=changes,
            transfer=transfers,
            gaps=gaps,
        )
        details.append(rec)
        sets.setdefault("repeat" if a.endswith("2") else "primary", {}).setdefault(task, {})[
            a.removesuffix("2")
        ] = rec
    result = {}
    for title, rows in list(sets.items()):
        sets[title + "_fresh"] = {k: g for k, g in rows.items() if k in fresh}
    for name, g in sets.items():
        if profile == "local-v351":
            for group in g.values():
                starts = {group[a]["opening_hash"] for a in ("I", "D") if group[a]["opening_hash"]}
                if len(starts) > 1:
                    raise ValueError("unmatched opening")
        pairs = (
            [("FULL", "D7")]
            if profile.endswith("m")
            else [("D", "I"), ("D", "S"), ("I", "K"), ("K", "S")]
        )
        result[name] = {a + " vs " + b: compare(g, a, b) for a, b in pairs}
    return dict(status=counts, contrasts=result, runs=details)


if __name__ == "__main__":
    import sys

    print(json.dumps(audit(Path.cwd(), *sys.argv[1:]), ensure_ascii=False, indent=2))
