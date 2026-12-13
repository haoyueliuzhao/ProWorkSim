"""Read-only v317 audit. No inference of novelty or adoption just from co-occurrence."""

import sys
import time
import json
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_windows_v317 import (
    old,
    team,
    TASKS,
    ARMS,
    GEN,
    V,
    ledger,
    OPEN,
    CAP,
    PREFIX,
    qualified,
)
from final_audit_v308 import chronology
from audit_team_v311 import evidence
from audit_effects_v310 import products
from check_v316 import receipts
from final_review_v317 import OUT, resolved_pair


def read_if(p):
    return old.read(p) if p.exists() else {}


def trace(ep):
    f = ep / "graph-history.jsonl"
    return (
        [
            dict(step=o["opportunity"], **o["evidence"]["details"])
            for o in map(json.loads, f.read_text().splitlines())
            if o["reason"] == "worker"
        ]
        if f.exists()
        else []
    )


def wires(ep, arm):
    stats = Counter()
    for p in (ep / "api").glob("*/http_request.raw"):
        w = old.read(p)
        if not w.get("tools"):
            continue
        sysmsg = w["messages"][0]["content"]
        task = json.loads(w["messages"][-1]["content"])["task_context"]
        stats["requests"] += 1
        stats["wrong_prompt"] += (team.INDEPENDENT in sysmsg) != (arm in ("B", "D"))
        stats["wrong_view"] += ("evidence_view" in task) != (arm in ("C", "D"))
        stats["core_error"] += sysmsg.count(team.CORE) != 1 or any(
            team.CORE in (team.object_text(m.get("content")) or {}).get("role_task", "")
            for m in w["messages"][1:]
        )
        stats.update(
            {
                "request_with_" + s: 1
                for s in {v["status"] for v in task["validation_scope"]["behavior_status"].values()}
            }
        )
    return stats


def branch(task, arm, point):
    f = GEN / arm / task
    ep = f / "episode"
    status = read_if(f / "generation-status.json")
    if not status:
        return dict(status="started" if (f / "started.json").exists() else "not_started")
    row = dict(
        task=task,
        arm=arm,
        source=str(f.relative_to(old.ROOT)),
        status=status["status"],
        tokens=status.get("logical_tokens"),
        seconds=status.get("finished", 0) - status.get("started", 0),
    )
    if status["status"] != "closed":
        return row
    proof = old.read(ep / "fork.json")["proof"]
    assert (
        proof["checkpoint_identity"] == point["checkpoint"]
        and proof["prefix_tokens"] == point["tokens"]
        and not proof["prefix_recharged"]
    )
    row.update(checkpoint=proof["checkpoint_identity"], wire=wires(ep, arm))
    end = read_if(f / "endpoints.json")
    for k in ("code", "delivery"):
        row[k] = end.get(k, {}).get("resolved")
    row["products"] = products(row)
    ref = end.get("code", {}).get("source_reference")
    row["timeline"] = chronology(ep)
    row["messages"] = []
    for e in evidence(row, ep):
        msg = next(x for x in row["timeline"] if x["seq"] == e["source_sequence"])
        if not msg.get("message_sequence"):
            continue
        row["messages"].append(
            dict(
                **e,
                sequence=msg["message_sequence"],
                independent_finding=None,
                distinct_hypothesis=None,
                discriminating_check=None,
                repair_modified=None,
            )
        )
    tests = receipts(ep)
    row["checks"] = [
        dict(
            member=t["worker_id"],
            sequence=t["test_sequence"],
            version=t["source_reference"],
            exact_final=bool(ref and t["source_reference"] == ref),
            status=t["execution_status"],
            cases=t.get("executed_case_count"),
            comparison=((t.get("baseline_comparison") or {}).get("test_file_control") or {}).get(
                "counts", {}
            ),
        )
        for t in tests
    ]
    return row


def audit():
    revision = read_if(OUT / "rename-rescore.json")
    data = {}
    for task in TASKS:
        p = GEN / PREFIX / task
        record = dict(environment_qualified=qualified(task), arms={})
        data[task] = record
        separate = GEN / "prefix-dependency-r1" / task
        if (separate / "started.json").exists():
            original = old.read(p / "generation-status.json")
            assert (
                task == "psf__requests-2931"
                and not original["actual_usage"]
                and original["status"] == "technical_unknown"
            )
            record["initial_environment_failure"] = original["error"]
            record["recovery"] = read_if(GEN / "dependency-repair.json")
            p = separate
        status = read_if(p / "generation-status.json")
        record["prefix"] = status.get(
            "status", "started" if (p / "started.json").exists() else "not_started"
        )
        if record["prefix"] != "captured":
            continue
        ep = p / "episode"
        record["initial_actions"] = trace(ep)
        record["early_exchange"] = any(
            x["ok"]
            and x["action"] in ("send_message", "handoff_patch", "integrate_patch", "fix_patch")
            for x in record["initial_actions"]
        )
        record["successful_prefix_actions"] = Counter(
            x["member"] for x in record["initial_actions"] if x["ok"]
        )
        point = old.read(ep / "boundary-v314.json")
        for a in ARMS:
            try:
                item = branch(task, a, point)
                if revision and task == revision["instance"] and item["status"] == "closed":
                    folder = GEN / a / task
                    item["raw_code"], item["raw_delivery"] = item["code"], item["delivery"]
                    item["code"], item["delivery"] = resolved_pair(
                        task, a, folder, old.read(folder / "endpoints.json"), revision
                    )
                    item["score_revision"] = revision["revision"]
                record["arms"][a] = item
            except Exception as exc:
                record["arms"][a] = dict(status="audit_error", detail=repr(exc))
    paired = [
        i
        for i, r in data.items()
        if len(r["arms"]) == 4
        and all(
            type(a.get("delivery")) is bool and type(a.get("code")) is bool
            for a in r["arms"].values()
        )
    ]
    outcome = {}
    for a in ARMS:
        g = [data[i]["arms"][a] for i in paired]
        outcome[a] = dict(
            n=len(g),
            code=sum(r["code"] for r in g),
            delivery=sum(r["delivery"] for r in g),
            tokens=sum(r["tokens"] for r in g),
            with_peer_patch=sum(bool(r["products"]["adopted"]) for r in g),
            peer_messages_presented=sum(
                any(
                    e["sender"] == "member_002"
                    and e["recipient"] == "member_001"
                    and e["presented"]
                    for e in r["messages"]
                )
                for r in g
            ),
        )
    paid, held = ledger()
    result = dict(
        version=V,
        queue=read_if(GEN / "queue.json"),
        paid=paid - OPEN,
        held=held,
        remaining=CAP - paid - held,
        note="Paired score counts use only fully graded four-arm tasks. Review fields are unknown pending source and timing checks. A message delivered or a patch included does not establish added value.",
        rows=data,
        paired=paired,
        outcomes=outcome,
    )
    # Store reviewable per-message excerpts locally, separate from the public counts.
    old.save(GEN / ("mechanism-review-r1.json" if revision else "mechanism-review.json"), result)
    print(
        json.dumps(
            dict(
                paired=paired,
                counts=Counter(a["status"] for d in data.values() for a in d["arms"].values()),
                outcomes=outcome,
                spent=(paid - OPEN) / 1e9,
            )
        )
    )
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["after"]:
        while not read_if(GEN / "queue.json").get("complete") or (
            (GEN / "prefix-dependency-r1").exists()
            and len(read_if(GEN / "dependency-repair.json").get("arms", {})) < 4
            and time.time() - (GEN / "prefix-dependency-r1").stat().st_mtime < 7200
        ):
            time.sleep(45)
    audit()
