"""Pure readout of recorded events. A trigger, citation, application and effect are distinct."""

from pathlib import Path
from collections import Counter
import sys, json, re

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from proworksim_coding.decision_contract import digest
from proworksim_coding.runtime_contract import check_surface


def read(f):
    return json.loads(f.read_bytes())


def actual_requests(d):
    seen = {}
    for f in (d / "calls").glob("*/*/response.json"):
        path = f.parent
        response = read(f)
        req = read(path / "request.json")
        snapshot = read(path / "snapshot.json")
        uid = response["id"]
        if uid in seen or snapshot["request"] != uid:
            raise ValueError("duplicate or misbound response")
        if (
            digest(req.get("tools", [])) != snapshot["schema_hash"]
            or digest(req["messages"]) != snapshot["prompt_hash"]
        ):
            raise ValueError("payload mismatch")
        actor = path.parent.name
        audit = read(path / "prompt.json")
        if audit["agent_id"] != actor or audit["prompt_version"] != snapshot["prompt_version"]:
            raise ValueError("prompt version drift")
        experience = []
        if actor == "OSA":
            experience = json.loads(req["messages"][1]["content"]).get("experience", [])
        elif req.get("tools"):
            state = check_surface(req)
            if "experience" in state:
                raise ValueError("worker exposure")
        seen[uid] = dict(
            agent=actor,
            usage=response["usage"]["total_tokens"],
            schema=snapshot["schema_hash"],
            version=audit["prompt_version"],
            experience=[x["id"] for x in experience],
            visible=audit["visible_evidence_ids"],
        )
    return seen


def join(events, requests, terminal):
    # Only explicit assignment lineage. Continue beyond a single decision window.
    contexts = [e for e in events if e["event_type"] == "context_presented"]
    decisions = [e for e in events if e["event_type"] == "partner_decision"]
    ops = {
        e["source_event"]: e
        for e in events
        if e["event_type"] == "organization_result" and e.get("source_event")
    }
    findings = []
    aliases = {}
    for e in events:
        if e["event_type"] == "send":
            aliases[e["finding"]] = aliases.get(e.get("origin_finding"), e["finding"])
    first = {}
    for e in contexts:
        q = requests[e["request"]]
        if q["agent"] != e["actor"]:
            raise ValueError("wrong context recipient")
        for ref in q["visible"]:
            first.setdefault((e["actor"], aliases.get(ref, ref)), e)
    for e in events:
        i, a, k = e["event_id"], e["actor"], e["event_type"]
        if a not in ("B", "C", "D") or k not in (
            "send",
            "check_result",
            "artifact_review",
            "terminal_test",
        ):
            continue
        if k == "send" and e.get("origin_finding"):
            continue
        ref = e["finding"] if k == "send" else f"E{i}"
        display = first.get(("A", ref))
        at = display["event_id"] if display and display["event_id"] > i else None
        prior = [
            v["event_id"]
            for v in events[: (at or i) - 1]
            if v["actor"] == "A"
            and v["event_type"]
            in (
                "action",
                "context_presented",
                "artifact_checkpoint",
                "check_result",
                "artifact_review",
            )
        ]
        applications = [
            v["event_id"]
            for v in events[i:]
            if v["event_type"] == "artifact_checkpoint"
            and v["actor"] == "A"
            and aliases.get(v.get("finding")) == ref
            and v["status"] == "applied"
        ]
        inspection = [
            v["event_id"]
            for v in events[: i - 1]
            if v["actor"] == a
            and v["event_type"] == "independent_inspection"
            and v["work_package"] == e["work_package"]
        ]
        findings.append(
            dict(
                ref=ref,
                event=i,
                kind=k,
                assignment=e["work_package"],
                author=a,
                tree=e["project_version"],
                private_inspections=inspection,
                prior_peer_material=[
                    r
                    for (m, r), v in first.items()
                    if m == a and v["event_id"] < i and r.startswith("F")
                ],
                presented=at,
                owner_prior=prior,
                request=display["request"] if at else None,
                applied=applications,
                atomic_review_required=True,
                novelty=None,
                effective=None,
                decision_deadline=None,
                timely=None,
                usage=None,
                issue_closed=None,
            )
        )
    windows = []
    for w in (x for x in events if x["event_type"] == "decision_window"):
        attempts = [a for a in decisions if a["source_event"] == w["event_id"]]
        if not attempts or w["event_id"] in ops:
            windows.append(
                dict(
                    retrieval=w["event_id"],
                    eligible=w["matched_ids"],
                    displayed=[],
                    decision=None,
                    status=ops.get(w["event_id"], {}).get("status", "interrupted"),
                )
            )
        for e in attempts:
            q = requests[e["request"]]
            if (
                q["schema"] != e["schema_hash"]
                or q["version"] != e["prompt_version"]
                or q["experience"] != e["experience_ids"]
                or q["experience"] != w["experience_ids"]
            ):
                raise ValueError("experience trace changed")
            result = ops.get(e["event_id"], {})
            bindings = {
                m: result["bindings"][m]
                for m in result.get("members", [])
                if m in result.get("bindings", {})
            }
            if result.get("operation") == "FOCUS_OWNER":
                bindings = {"A": result["bindings"]["A"]}
            start = result.get("event_id", len(events))
            if result.get("operation") in ("END", "PAUSE"):
                bindings = {}
            stop = (
                next(
                    (x["event_id"] for x in events[start:] if x["event_type"] == "owner_focus"),
                    len(events) + 1,
                )
                if result.get("operation") == "FOCUS_OWNER"
                else len(events) + 1
            )
            linked = [
                x
                for x in events[start : stop - 1]
                if x["actor"] in bindings and x["work_package"] == bindings[x["actor"]]
            ]
            evidence = [
                f["event"]
                for f in findings
                if f["event"] > e["event_id"] and bindings.get(f["author"]) == f["assignment"]
            ]
            windows.append(
                dict(
                    retrieval=w["event_id"],
                    eligible=w["matched_ids"],
                    displayed=q["experience"],
                    request=e["request"],
                    decision=e["event_id"],
                    action=e.get("operation"),
                    status=result.get("status", e["status"]),
                    binding=bindings,
                    cited=[
                        c
                        for c in q["experience"]
                        if re.search(
                            r"(?<![\w-])" + re.escape(c) + r"(?![\w-])", str(e.get("arguments", ""))
                        )
                    ],
                    worker_actions=[x["event_id"] for x in linked if x["event_type"] == "action"],
                    evidence=evidence,
                    artifacts=[
                        x["event_id"] for x in linked if x["event_type"] == "artifact_checkpoint"
                    ],
                    tests=[
                        x["event_id"]
                        for x in linked
                        if x["event_type"] in ("terminal_test", "artifact_review", "check_result")
                    ],
                    influence=None,
                )
            )
    return dict(
        decisions=windows,
        findings=findings,
        handoffs=[x for x in events if x["event_type"] == "handoff_at_exit"],
        explicit=terminal["explicit_finish"],
        submitted=terminal["finished"],
        tokens=terminal["tokens"],
    )


def rates(rows):
    """Rows are de-duplicated atomic findings, with independent adjudication."""
    if any(x.get("atomic_review_required") for x in rows):
        raise ValueError("review discoveries, not messages")

    def count(rows, key):
        return dict(
            confirmed=sum(x[key] is True for x in rows),
            denominator=len(rows),
            unknown=sum(x[key] is None for x in rows),
        )

    effective = [x for x in rows if x["effective"] is True]
    shown = [x for x in effective if x["presented"] is not None]
    used = [x for x in shown if x["usage"] is True]
    return dict(
        complement=count(rows, "effective"),
        timely=count(effective, "timely"),
        use=count(shown, "usage"),
        closure=count(used, "issue_closed"),
    )


def record(d):
    q = actual_requests(d)
    terminal = read(d / "terminal.json")
    if terminal["tokens"] != sum(x["usage"] for x in q.values()):
        raise ValueError("usage mismatch")
    out = join(read(d / "timeline.json"), q, terminal)
    score = d.parents[2] / "scores" / d.parent.name / d.name / "score.json"
    out["official"] = read(score)["resolved"] if score.exists() else None
    return out
