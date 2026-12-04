"""Report planned paired endpoints and observed adoption, and queue post-task reflections separately."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_experience_panel_v275 import ART, GEN, GATE, ARMS, read, save, load_library
from proworksim.software_organization_experience import ADVICE, post_task_reflection


def measure(iid, arm, lib):
    folder = GEN / arm / iid
    row = dict(task=iid, arm=arm, status="not_started", code=None, delivery=None)
    if not (folder / "generation-status.json").exists():
        return row, []
    result = read(folder / "generation-status.json")
    ep = folder / "episode"
    row.update(
        status=result["status"],
        tokens=result["logical_tokens"],
        nanoyuan=sum(
            result[k].get("settled", {}).get("nanoyuan", 0)
            for k in ("planning_usage", "worker_and_strategy_usage")
        ),
    )
    if (ep / "result.json").exists():
        close = read(ep / "result.json")
        begin = read(folder / "started.json").get("wall_started")
        row["wall_seconds_including_planning"] = (
            max(0, close["finished"] - begin)
            if begin is not None and close.get("finished")
            else None
        )
    if (folder / "endpoints.json").exists():
        final = read(folder / "endpoints.json")
        row.update(code=final["code"]["resolved"], delivery=final["delivery"]["resolved"])
    if result["status"] != "closed":
        return row, []
    notes = read(folder / "experience-exposure.json")
    ledger = read(ep / "assignment-ledger.json")
    obligations = read(ep / "work-lifecycle.json")
    row["native_work_events"] = {
        stage: len(
            {
                step["event"]
                for package in obligations.values()
                for step in package.get("history", [])
                if step["stage"] == stage
            }
        )
        for stage in ("PRODUCED", "HANDED_OFF", "INTEGRATED", "VERIFIED", "COMPLETED")
    }
    executed = {}
    for p in sorted((ep / "decisions").glob("*/decision.json")):
        d = read(p)
        k = d.get("key") or read(p.with_name("state.json"))["decision_key"]
        executed[k] = (d, str(p))
    q = []
    flow = Counter()
    for n in notes:
        if n["phase"] == "opening":
            receipt = read(ep / "opening-contract.json")
            ops = {v["operation"] for v in receipt.get("receipt", {}).get("operations", [])}
            flow["opening_rules_shown"] += len(n["shown"])
            flow["opening_rules_cited"] += len(n.get("cited", []))
            if n.get("status") == "compiled":
                for i in set(n.get("cited", [])) & set(n["shown"]):
                    direction = lib.rules[i]["advice"]
                    if not ops if direction == "keep" else set(ADVICE[direction][1]) <= ops:
                        flow["opening_action_consistent"] += 1
            continue
        flow["decisions_with_rules"] += bool(n["shown"])
        flow["rules_shown"] += len(n["shown"])
        flow["rules_cited"] += len(n["cited"])
        if n["key"] not in executed:
            continue
        d, path = executed[n["key"]]
        ops = {v["operation"] for v in d.get("completed", [])}
        for rid in n["cited"]:
            if rid not in n["shown"]:
                continue
            rule = lib.rules[rid]
            match = (
                d["status"] == "KEEP" and d.get("disposition_source", "model") == "model"
                if rule["advice"] == "keep"
                else d["status"] == "CHANGE" and set(ADVICE[rule["advice"]][1]) <= ops
            )
            if not match:
                continue
            flow["action_consistent"] += 1
            orders = (
                [a for a in ledger if a["assignment_id"] == n["key"]]
                if isinstance(ledger, list)
                else []
            )
            for a in orders:
                formal = a.get("artifacts", [])
                native = a.get("native_products", [])
                facts = set()
                if formal or native:
                    facts.add("formed")
                if any(x.get("adoptions") for x in formal + native):
                    facts.add("adopted")
                if any(x.get("verification_ids") for x in formal) or any(
                    x.get("verified") for x in native
                ):
                    facts.add("verified")
                if not facts:
                    facts.add("tracked_no_product")
                entry = post_task_reflection(
                    rule,
                    dict(
                        shown=n["shown"],
                        cited=True,
                        direction_matched=True,
                        decision_receipt=path,
                        activation_receipt=d["key"],
                    ),
                    closed=True,
                    matched_facts=facts,
                )
                if entry:
                    q.append(entry)
    row["organization_decisions"] = dict(Counter(d["status"] for d, _ in executed.values()))
    row["experience_flow"] = dict(flow)
    return row, q


def report():
    lib = load_library()
    rows = []
    reflections = []
    for task in read(ART / "intake.json")["rows"]:
        for arm in ARMS:
            r, q = measure(task["instance_id"], arm, lib)
            rows.append(r)
            reflections.extend(q)
    summary = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        completed = [r for r in group if r["status"] == "closed"]
        summary[arm] = dict(
            planned=len(group),
            closed=len(completed),
            official_known=sum(type(r["code"]) is bool for r in group),
            code=sum(r["code"] is True for r in group),
            delivery_known=sum(type(r["delivery"]) is bool for r in group),
            delivery=sum(r["delivery"] is True for r in group),
            mean_tokens_closed=(
                sum(r["tokens"] for r in completed) / len(completed) if completed else None
            ),
        )
        g = summary[arm]
        g["code_rate"] = g["code"] / g["planned"] if g["official_known"] == g["planned"] else None
        g["delivery_rate"] = (
            g["delivery"] / g["planned"] if g["delivery_known"] == g["planned"] else None
        )
    pairs = []
    for task in read(ART / "intake.json")["rows"]:
        r = {x["arm"]: x for x in rows if x["task"] == task["instance_id"]}
        k, b, e = (r[a] for a in ARMS)
        pairs.append(
            dict(
                task=task["instance_id"],
                base_minus_fixed_delivery=int(b["delivery"]) - int(k["delivery"])
                if all(type(x["delivery"]) is bool for x in (b, k))
                else None,
                exp_minus_base_delivery=int(e["delivery"]) - int(b["delivery"])
                if all(type(x["delivery"]) is bool for x in (e, b))
                else None,
                exp_minus_base_verified_events=e["native_work_events"]["VERIFIED"]
                - b["native_work_events"]["VERIFIED"]
                if all("native_work_events" in x for x in (b, e))
                else None,
            )
        )
    save(
        ART / "status.json",
        dict(
            rows=rows,
            groups=summary,
            pairs=pairs,
            reflection_candidates=reflections,
            library_changed_during_evaluation=False,
            engineering_gate=(
                read(GATE / "final-verdict.json")["criteria"]
                if (GATE / "final-verdict.json").exists()
                else None
            ),
            scheduled=sum(v["planned"] for v in summary.values()),
            completed=sum(v["closed"] for v in summary.values()),
        ),
    )


if __name__ == "__main__":
    report()
