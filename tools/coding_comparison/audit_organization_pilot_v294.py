"""Export source-bound, versioned cases. Exposure, use, success and attribution stay separate."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import (
    ARMS,
    DEST,
    GEN,
    ROOT,
    freeze,
    freeze_file,
    identity,
    read,
    save,
    digest,
)
from close_organization_pilot_v294 import summarize


def reference(f):
    return dict(path=str(f.relative_to(ROOT)), sha256=digest(f))


def materialize(iid, arm):
    root = GEN / arm / iid
    ep = root / "episode"
    result = read(root / "generation-status.json")
    end = root / "endpoints.json"
    if result["status"] == "closed" and not end.is_file():
        return None
    receipts = {
        k: reference(f)
        for k, f in dict(
            opening=root / "opening.json",
            ending=ep / "result.json",
            grade=end,
            candidates=ep / "candidate-lock.json",
            events=ep / "event-links.jsonl",
            graphs=ep / "graph-history.jsonl",
            assignments=ep / "assignment-ledger.json",
            lifecycle=ep / "work-lifecycle.json",
            exposure=root / "experience.jsonl",
            relations=ep / "relation-transitions.jsonl",
        ).items()
        if f.is_file()
    }
    cases = []
    links = read(ep / "assignment-ledger.json") if (ep / "assignment-ledger.json").is_file() else []
    by_id = {r["assignment_id"]: r for r in links} if isinstance(links, list) else {}
    endpoints = read(end) if end.exists() else None
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        r = read(f)
        state = read(f.parent / "state.json")
        assignment = by_id.get(r.get("key"))
        cases.append(
            dict(
                key=r.get("key"),
                step=r["opportunity"],
                status=r["status"],
                graph_before=r.get("version_before"),
                graph_after=r.get("version_after"),
                operations=r.get("completed", []),
                decision_source=reference(f),
                state_source=reference(f.parent / "state.json"),
                issue_evidence=list(state["project_graph"]),
                assignment=assignment,
                independent_added_value="not established by a later success",
                endpoints=endpoints,
            )
        )
    charges = defaultdict(Counter)
    for stream, mask in [
        ("worker", "episode/api/*/usage.json"),
        ("osa", "episode/osa-api/*/usage.json"),
        ("opening", "opening-api/*/api/*/usage.json"),
    ]:
        for f in root.glob(mask):
            u = read(f)
            req = read(f.parent / "request.json")["payload"]
            is_read = req["request_id"].endswith(":card_read") or ":card_read:" in req["request_id"]
            role = "second_card_lookup" if is_read else stream
            charges[role].update(
                calls=1,
                tokens=u["total_tokens"],
                input=u["input_tokens"],
                output=u["output_tokens"],
                nano_yuan=u["peak_cost_nanoyuan"],
            )
    costs = dict(charges)
    accounted = sum(x.get("settled", {}).get("tokens", 0) for x in result["accounts"].values())
    coverage = dict(
        provider_tokens=accounted, attributed_tokens=sum(v["tokens"] for v in charges.values())
    )
    closed_work = read(ep / "work-lifecycle.json") if (ep / "work-lifecycle.json").exists() else {}
    transitions = {}
    if (ep / "relation-transitions.jsonl").exists():
        for line in (ep / "relation-transitions.jsonl").open():
            r = json.loads(line)
            key = r["request"]
            t = transitions.setdefault(
                key,
                dict(
                    request=key,
                    task=iid,
                    first_seen=r["step"],
                    updates=[],
                    work=r["state"]["tasks"],
                ),
            )
            t["updates"].append(
                dict(step=r["step"], status=r["state"]["status"], version=r["organization_version"])
            )
        for t in transitions.values():
            t["last_request_status"] = t["updates"][-1]["status"]
            t["final_scoped_work"] = {k: closed_work.get(k, {}).get("state") for k in t["work"]}
            t["caused_progress"] = "unknown"
    entry = dict(
        task=iid,
        arm=arm,
        receipt=reference(root / "generation-status.json"),
        references=receipts,
        decisions=cases,
        final_status=result["status"],
        endpoints=endpoints,
        costs=costs,
        billing_coverage=coverage,
        issues=list(transitions.values()),
        library_use="candidate only; no feedback into active batch",
    )
    case_id = identity(entry)
    freeze_file(DEST / "case-candidates" / (case_id + ".json"), entry)
    return case_id


def close():
    s = summarize()
    p = freeze()
    refs = []
    for r in s["rows"]:
        if (GEN / r["arm"] / r["task"] / "generation-status.json").exists():
            k = materialize(r["task"], r["arm"])
            if k:
                refs.append(k)
    keys = {tuple(k) for k in p["audit_sample"]}
    flags = []
    for r in s["rows"]:
        if r["status"] in ("in_progress", "not_started"):
            continue
        reasons = []
        if (r["task"], r["arm"]) in keys:
            reasons.append("preregistered_random_sample")
        if r["status"] != "closed":
            reasons.append("technical_unknown")
        if r["endpoints"] and any(
            r["endpoints"][k]["resolved"] is not True for k in ("code", "delivery")
        ):
            reasons.append("failure_or_unknown_endpoint")
        if (
            r["initial_members"]
            and r["end_members"]
            and set(r["initial_members"]) != set(r["end_members"])
        ):
            reasons.append("net_membership_change")
        if r["arm"] == "OE" and r["opening"] == "controller_fallback":
            reasons.append("model_opening_rejected")
        decisions = GEN / r["arm"] / r["task"] / "episode/decisions"
        for receipt in decisions.glob("*/decision.json"):
            rec = read(receipt)
            if any(
                op.get("dimension") == "D0"
                for op in rec.get("completed", [])
                if isinstance(op, dict)
            ):
                reasons.append("membership_operation")
                break
        if reasons:
            flags.append(
                dict(
                    task=r["task"],
                    arm=r["arm"],
                    reasons=reasons,
                    raw=str((GEN / r["arm"] / r["task"]).relative_to(ROOT)),
                )
            )
    save(DEST / "audit-queue.json", flags)
    save(DEST / "pilot-snapshot.json", s)
    save(
        DEST / "candidate-index.json",
        dict(
            version="development-only",
            experience_parent=p["experience_bank_sha256"],
            cases=refs,
            validated=[],
        ),
    )
    return s


if __name__ == "__main__":
    s = close()
    print(
        dict(
            closed=sum(v["status"] == "closed" for v in s["rows"] if v["arm"] in ARMS),
            cash=s["physical"],
        )
    )
