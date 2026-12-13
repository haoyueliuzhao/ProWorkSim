"""Offline outcome, cost, and contribution review. No provider or Docker access."""

import json
from pathlib import Path
from collections import Counter
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_adaptive_v309 as previous
import audit_effects_v310 as effects
from report_v303 import ROOT, read, summarize
from audit_v308 import stream
from final_audit_v308 import usage
from proworksim.software_fixed_organization_clone_v131 import clone_function


def decisions(row, ep):
    """Separate realized state change, producer work, new output and uptake."""
    records = []
    history = {(e["opportunity"], e["reason"]): e for e in stream(ep / "graph-history.jsonl")}
    steps = [n for n, reason in history if reason == "worker"]
    changes = [d["step"] for d in row["decisions"] if d["applied"]]
    for d in row["decisions"]:
        start = d["step"]
        loc = ep / "decisions" / f"{start:04}"
        state = read(loc / "state.json")
        trace = read(loc / "assessment.json") or []
        offered = trace[0].get("menu", {}).get("available", []) if trace else []
        comparison = next(
            (
                it["reply"]["audit_reason"]
                for it in trace
                if it.get("reply", {}).get("audit_reason")
            ),
            None,
        )
        x = dict(
            step=start,
            status=d["status"],
            trigger=d["signals"],
            dimensions=d["dimensions"],
            offered=sorted(
                {op["dimension"] for k in offered for op in state["candidates"][k]["operations"]}
            ),
            selected=d["candidate"],
            comparison=comparison,
            expected=d["expected"],
            responsible=d["producer"],
            recipient=d["consumer"],
            L0=False,
            L1=False,
            L2=None,
            L3=None,
            classification=None,
        )
        records.append(x)
        if not d["applied"]:
            continue
        key = history[start, "OSA"]["refs"]["organization"]
        after = read(ep / "graph-objects" / (key + ".json"))["data"]
        before = state["organization_graph"]
        delta = effects.diff(before, after)
        end = next((n for n in changes if n > start), max(steps))
        turns = [
            n
            for n in steps
            if start < n <= end
            and history[n, "worker"]["evidence"]["details"].get("member") == d["producer"]
        ]
        work = [e for e in row["timeline"] if e["at"] in turns and e["who"] == d["producer"]]
        x.update(
            L0=bool(delta),
            delta=delta,
            opportunities=turns,
            window_end=end,
            L1=bool(turns and work),
            work=[(e["at"], e["tool"]) for e in work],
            pre_graph=history[start, "worker"]["refs"],
            post_graph=history[start, "OSA"]["refs"],
        )
        if any(o["operation"] == "VERIFY" for o in d["operations"]):
            for o in d["operations"]:
                if o["operation"] != "VERIFY":
                    continue
                target = state["project_graph"]["structural_facts"]["owner_versions"][o["task"]]
                tests = [
                    e
                    for e in row["timeline"]
                    if e["at"] > start and e["who"] == o["member"] and "passed" in e
                ]
                x.setdefault("verification", []).append(
                    dict(
                        target=target,
                        reviewer=o["member"],
                        exact_steps=[e["at"] for e in tests if e["source"] == target],
                        same_as_locked=target == row["coverage"].get("locked_source"),
                    )
                )
    return records


def evidence(row, ep):
    """Pin sender statements to their request/result records, never infer truth from prose."""
    calls = {}
    row["malformed_message_attempts"] = []
    for e in stream(ep / "runtime/experience.jsonl"):
        if e["kind"] != "model_response":
            continue
        p = e["payload"]
        for c in p["response"]["choices"][0]["message"].get("tool_calls") or []:
            if c["function"]["name"] == "send_message":
                step = int(p["opportunity_id"].split("-")[-1])
                try:
                    args = json.loads(c["function"]["arguments"])
                except json.JSONDecodeError as exc:
                    row["malformed_message_attempts"].append(
                        dict(step=step, sequence=e["sequence"], reason=str(exc))
                    )
                    continue
                if isinstance(args, dict) and isinstance(args.get("body"), str):
                    calls[step, previous.signature(args["body"])] = args["body"]
    timeline = row["timeline"]
    for e in timeline:
        if e["tool"] != "send_message":
            continue
        n = e["at"]
        tests = [t for t in timeline if "passed" in t and t["who"] == e["who"] and t["at"] < n]
        delivered = e.get("presented")
        yield dict(
            step=n,
            sender=e["who"],
            recipient=e["recipient"],
            presented=delivered,
            source_sequence=e["seq"],
            message_hash=e["body_sha256"],
            statement=calls[n, e["body_sha256"]],
            status="unverified_statement",
            prior_receipts_to_review=[(t["at"], t["source"], t["passed"]) for t in tests[-3:]],
            later_actions_to_review=[
                (a["at"], a["tool"])
                for a in timeline
                if delivered and a["at"] >= delivered and a["who"] == e["recipient"]
            ][:6],
            novelty=None,
            adoption=None,
        )


def audit(stage, final):
    name = "osa-team-v" + stage
    dest = ROOT / "artifacts" / name
    p = read(dest / "protocol.json")
    data = summarize(name, "initial" if stage == "311" else "evolution")
    with sqlite3.connect((ROOT / p["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = list(db.execute("select * from calls where arm like ?", (name + "-%",)))
    data["actual"] = usage(ledger)
    data["balance"] = p["cash_ceiling"] - data["cumulative_settled"] - data["cumulative_pending"]
    data["opening"] = usage([x for x in ledger if x["arm"] == name + "-shared-opening"])
    data["errors"] = []
    result = {}
    cases = []
    for row in data["rows"]:
        arm, task = row["arm"], row["task"]
        result[task, arm] = row
        if row["status"] != "closed":
            row.update(diagnostic_only=[row["code"], row["delivery"]], code=None, delivery=None)
        if not final:
            continue
        ep = ROOT / row["source"] / "episode"
        initial = read(ep.parent / "opening.json")
        rec = {x["id"]: x for x in ledger if x["task"] == task and x["arm"] == name + "-" + arm}
        try:
            inspect = clone_function(
                previous.inspect_branch,
                {
                    **vars(previous),
                    "P": p,
                    "DEST": dest,
                    "D": "D",
                    "K": arm if arm in ("K", "S") else "K",
                },
            )
            row.update(inspect(row, rec, True))
            if row["flags"]:
                data["errors"].append([task, arm, row["flags"]])
            if row["status"] != "closed":
                continue
            # Compare the installed duties with the plan before considering the outcome.
            contract = read(ep / "opening-contract.json")
            installed = contract.get("receipt", {}).get("after", {})
            planned = initial.get("graph") or {}
            owners = {
                k: v["owner"] for k, v in installed.get("work", {}).items() if not v["children"]
            }
            row["opening_owners"] = owners
            if arm != "S" and owners != {v["id"]: v["owner"] for v in planned["packages"]}:
                data["errors"].append([task, arm, "opening owner mismatch"])
            if arm == "S" and set(row["first"]) != {"member_001"}:
                data["errors"].append([task, arm, "single roster mismatch"])
            row["products"] = effects.products(row)
            row["messages"] = list(evidence(row, ep))
            row["changes"] = decisions(row, ep)
            lock = row["coverage"].get("locked_source")
            row["final_test_steps"] = [
                e["at"] for e in row["timeline"] if "passed" in e and lock and e["source"] == lock
            ]
            row["peer_test_steps"] = [
                e["at"] for e in row["timeline"] if "passed" in e and e["who"] != "member_001"
            ]
            row["official_sources"] = {
                k: {
                    field: v.get(field)
                    for field in ("source_reference", "tree", "patch", "resolved", "receipt")
                }
                for k, v in read(ep.parent / "endpoints.json").items()
                if k in {"code", "delivery"} and isinstance(v, dict)
            }
            row["opening_products"] = []
            for job in planned.get("packages", []):
                actor = job["owner"]
                row["opening_products"].append(
                    dict(
                        package=job["id"],
                        producer=actor,
                        recipient=job.get("recipient"),
                        expected=job["product"],
                        assigned=owners.get(job["id"]) == actor,
                        pre_reassignment_steps=[
                            x["at"]
                            for x in row["timeline"]
                            if x["who"] == actor
                            and x["at"]
                            <= next((d["step"] for d in row["changes"] if d["L0"]), float("inf"))
                        ],
                        signed_patches_by_actor=[
                            q["patch"] for q in row["products"]["adopted"] if q["author"] == actor
                        ],
                        L2=None,
                        L3=None,
                    )
                )
            # Offline evidence for later review, never loaded by a planning or worker request.
            cases.append(
                dict(
                    task=task,
                    arm=arm,
                    context=next(x["stratum"] for x in p["rows"] if x["instance_id"] == task),
                    graph=initial.get("graph"),
                    opening=initial["status"],
                    adjustments=row["changes"],
                    opening_products=row["opening_products"],
                    evidence_steps=[m["step"] for m in row["messages"]],
                    final_test_steps=row["final_test_steps"],
                    expected=[
                        q["product"] for q in (initial.get("graph") or {}).get("packages", [])
                    ],
                    actual=row["products"],
                    adoption=row["products"]["adopted"],
                    code=row["code"],
                    delivery=row["delivery"],
                    termination=row["termination"],
                    mechanism=None,
                    review_options=[
                        "design",
                        "execution",
                        "utilization",
                        "other",
                        "insufficient_evidence",
                    ],
                    counterfactual=None,
                    applicability=None,
                    exclusions=None,
                    online_eligible=False,
                )
            )
        except Exception as exc:
            data["errors"].append([task, arm, str(exc)[:240]])
    data["groups"] = {}
    for arm in p["arms"]:
        g = [r for r in data["rows"] if r["arm"] == arm]
        paid = sum(r["nanoyuan"] for r in g) + (
            data["opening"].get("nanoyuan", 0) if arm in ("I", "D") else 0
        )
        succeeded = sum(r["delivery"] is True for r in g)
        total = sum(r["new_tokens"] for r in g) + (
            data["opening"].get("tokens", 0) if arm in ("I", "D") else 0
        )
        data["groups"][arm] = dict(
            planned=len(g),
            status=Counter(r["status"] for r in g),
            code=sum(r["code"] is True for r in g),
            submitted=sum(bool(r["active_submit"]) for r in g),
            correct_delivery=succeeded,
            unknown=sum(r["delivery"] is None for r in g),
            known_tokens=total,
            comparable_yuan=paid / 1e9,
            yuan_per_confirmed_delivery=paid / 1e9 / succeeded if succeeded else None,
        )
    data["pairs"] = {}
    pairs = [("I", "K"), ("K", "S"), ("I", "S")] if stage == "311" else [("D", "I")]
    for a, b in pairs:
        data["pairs"][a + "-" + b] = {}
        for endpoint in ["code", "delivery"]:
            ds = [
                previous.contrast(result[t, a][endpoint], result[t, b][endpoint])
                for t in p["pilot"]
            ]
            data["pairs"][a + "-" + b][endpoint] = dict(
                bounds=[sum(v) / len(ds) for v in zip(*ds)],
                counts=Counter(
                    "unknown" if x != y else {0: "tie", 1: "gain", -1: "loss"}[x] for x, y in ds
                ),
            )
    if final:
        if not data["queue"] or data["cumulative_pending"]:
            raise RuntimeError("Use status until queue settlement")
        for key, doc in [("audit", data), ("offline-cases", cases)]:
            (dest / (key + ".json")).write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
            )
    print(
        json.dumps(
            {
                k: v
                for k, v in data.items()
                if k in ("actual", "balance", "groups", "errors", "pairs")
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    audit(sys.argv[1], sys.argv[2:] == ["final"])
