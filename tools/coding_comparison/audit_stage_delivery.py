"""Read-only v366 request/receipt audit. Reviewers see neither arm nor grade in the packet."""

import argparse
from collections import Counter
import json
import hashlib
from pathlib import Path
from measure_v363 import summarize


def read(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def valid(e):
    r = e.get("result", e)
    return (
        e["event_type"] in ("artifact_review", "check_result")
        and (r.get("tests") or 0) > 0
        and not r.get("load_failure")
        and r.get("tree", e["project_version"]) == e["project_version"]
        and r["status"] in ("passed", "failed")
    )


def receipt(e):
    r = e.get("result", e)
    return dict(
        id=e["event_id"],
        tree=e["project_version"],
        status=r["status"],
        target=r.get("test_target") or r.get("target"),
        invocation=r.get("invocation"),
        cases=r["tests"],
    )


def inspect(folder, arm, iid):
    # Batch scoring uses system Python. Only prompt inspection needs the model SDK.
    from proworksim_coding import pool, stage_prompt

    counts = Counter()
    phases = Counter()
    problems = []
    events = read(folder / "timeline.json") or []
    for path in folder.glob("calls/*/*/response.json"):
        answer = read(path)
        request = read(path.with_name("request.json"))
        audit = read(path.with_name("prompt.json"))
        counts["calls"] += 1
        if not audit or not request:
            problems.append([path.parent.name, "missing prompt record"])
            continue
        counts["traced"] += 1
        phases[audit["phase"]] += 1
        if stage_prompt.visible(request) != audit["visible_evidence_ids"]:
            problems.append([answer["id"], "evidence mismatch"])
        if audit["phase"] in ("osa", "summary"):
            continue
        counts["worker"] += 1
        _, _, data, guide = request["messages"][-1]["content"].split("\n", 3)
        state = json.loads(data)
        closing = state["coordination"].get("delivery_phase") in (
            "last_opportunity",
            "owner_review",
        )
        counts["owner_closeout"] += int(closing and state["you"] == "A")
        if pool.INDEPENDENT in guide and state["assignment_id"] == audit["assignment_id"]:
            counts["role_and_assignment"] += 1
        else:
            problems.append([answer["id"], "missing role or assignment"])
        if arm == "D1":
            ok = stage_prompt.STAGES[audit["phase"]] in guide or (
                closing and "Reconcile the current snapshot" in guide
            )
            if ok and audit["assignment_id"] in guide:
                counts["targeted_rendered"] += 1
            else:
                problems.append([answer["id"], "missing phase"])
        if audit["phase"] == "explore" and state["you"] != "A":
            counts["private"] += 1
            if audit["visible_evidence_ids"] or audit["candidate_snapshot"]:
                problems.append([answer["id"], "check private scope"])
    checks = [e for e in events if valid(e)]
    counts["counted_checks"] = len(checks)
    counts["rejected_windows"] = sum(
        e["event_type"] == "organization_result" and e["status"] == "rejected" for e in events
    )
    counts["windows"] = sum(e["event_type"] == "decision_window" for e in events)
    by_id = {e["event_id"]: e for e in events}
    for e in events:
        if e["event_type"] != "review_presented" or e["actor"] != "A":
            continue
        r = by_id[e["source_event"]]
        if not valid(r) or r["status"] != "failed":
            continue
        counts["failed_reviews_presented"] += 1
        x = receipt(r)
        if (
            x["invocation"]
            and x["target"]
            and any(
                c["actor"] == "A"
                and c["event_id"] > e["event_id"]
                and c["project_version"] != x["tree"]
                and receipt(c)["target"] == x["target"]
                and receipt(c)["invocation"] == x["invocation"]
                for c in checks
            )
        ):
            counts["subsequent_changed_tree_same_probe"] += 1
    return dict(counts=counts, phases=phases, problems=problems)


def packet(folder, arm, iid, issue):
    """Use pre-presentation history only. Causal use is adjudicated separately."""
    events = read(folder / "timeline.json") or []
    registry = read(folder / "organization.json").get("registry", {})
    for msg in events:
        if (
            msg["event_type"] != "send"
            or msg["target"] != "A"
            or msg["actor"] == "A"
            or msg.get("mode") not in ("automatic_finish", "explicit")
        ):
            continue
        f = msg["finding"]
        sent = msg["event_id"]
        delivery = registry.get("receipts", {}).get(f, {})
        seen = delivery.get("seen")
        history = [x for x in events if x["event_id"] < (seen or sent)]
        sources = [
            receipt(e)
            for e in history
            if valid(e)
            and e["actor"] == msg["actor"]
            and e["work_package"] == msg["work_package"]
            and e["event_id"] < sent
        ]
        key = hashlib.sha256(f"v366:{iid}:{arm}:{sent}".encode()).hexdigest()[:16]
        earlier_ids = {
            x["target"] for x in history if x["event_type"] == "presented" and x["actor"] == "A"
        }
        before = [
            x.get("claim")
            for x in history
            if x["event_type"] == "send" and x["finding"] in earlier_ids
        ]
        yield (
            dict(
                key=key,
                issue=issue,
                report=msg.get("claim"),
                scope=msg.get("provenance"),
                available_sender_checks=sources,
                earlier_owner_checks=[
                    receipt(x) for x in history if valid(x) and x["actor"] == "A"
                ],
                earlier_presented_claims=before,
                new_information=None,
                supported=None,
                reason=None,
            ),
            dict(
                key=key,
                arm=arm,
                task=iid,
                finding=f,
                sent=sent,
                presented=seen,
                declared_use=delivery.get("reported_use"),
                applied=delivery.get("applied"),
                integrated=delivery.get("integrated"),
                later_owner_edits=[
                    x["event_id"]
                    for x in events
                    if seen
                    and x["event_id"] > seen
                    and x["event_type"] == "produced"
                    and x["actor"] == "A"
                ],
                changed_decision=None,
            ),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parents[2]
    plan = read(base / "artifacts/local-v366/protocol.json")
    panel = read(base / plan["panel"])
    issues = {
        row["instance_id"]: read(Path(row["configuration"]["path"]))["public_task"][
            "problem_statement"
        ]
        for row in panel["rows"]
    }
    jobs = [
        [i, a]
        for i, a in plan["jobs"]
        if (args.root / "generation" / a / i / "terminal.json").exists()
    ]
    data = summarize(args.root, dict(plan, tasks=[], jobs=jobs))
    cards = []
    for row in data["rows"]:
        i, a = row["instance"], row["arm"]
        folder = args.root / "generation" / a / i
        row.update(inspect(folder, a, i))
        cards.extend(packet(folder, a, i, issues[i]))
    data["planned"] = len(plan["jobs"])
    data["terminal"] = len(jobs)
    data.pop("paired")
    args.output.mkdir(parents=True, exist_ok=True)
    for n, o in [
        ("evidence", data),
        ("masked", [x[0] for x in sorted(cards, key=lambda x: x[0]["key"])]),
        ("linkage", [x[1] for x in cards]),
    ]:
        (args.output / (n + ".json")).write_text(json.dumps(o, ensure_ascii=False, indent=2) + "\n")
    print(len(jobs), len(cards), sum(len(x["problems"]) for x in data["rows"]))


if __name__ == "__main__":
    main()
