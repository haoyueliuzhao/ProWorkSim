"""Measure observed transfers and costs. Do not infer contribution from proximity."""

from collections import Counter
import json
from measure_v351 import load
from measure_v356 import outcomes
from proworksim_coding.experience import traces


def summarize(root, plan, publish=False):
    rows = []
    for iid, arm in plan["jobs"]:
        d = root / "generation" / arm / iid
        terminal = load(d / "terminal.json")
        grade = load(root / "scores" / arm / iid / "score.json")
        outcome = outcomes(terminal, grade)
        events = load(d / "timeline.json") or []
        registry = load(d / "organization.json").get("registry", {})
        usage = Counter()
        for file in d.glob("calls/*/*/response.json"):
            response = load(file)
            u = response.get("usage")
            if u:
                usage[file.parents[1].name] += u["total_tokens"]
                usage.update(
                    requests=1,
                    inputs=u["prompt_tokens"],
                    outputs=u["completion_tokens"],
                    total=u["total_tokens"],
                )
        info = registry.get("receipts", {})
        sent = {
            e["finding"]: e
            for e in events
            if e["event_type"] == "send" and e["target"] == "A" and e["actor"] != "A"
        }
        active = set()
        roster = set()
        seen = Counter()
        peak = 0
        decisions = Counter()
        for e in events:
            tag = e["event_type"]
            m = e["actor"]
            if tag in ("assigned", "pool_resumed"):
                active.add(m)
                roster.add(m)
            if tag in ("session_end", "partner_standby"):
                active.discard(m)
            if tag == "action":
                seen[len(active)] += 1
            if tag == "partner_decision":
                decisions[e["operation"] if e["status"] == "accepted" else "invalid"] += 1
            peak = max(peak, len(active))
        returns = [e for e in events if e["event_type"] == "assignment_result"]
        products = []
        for f, e in sent.items():
            receipt = info.get(f, {})
            products.append(
                dict(
                    finding=f,
                    author=e["actor"],
                    work=e["work_package"],
                    artifact=e["artifact"],
                    mode=e["mode"],
                    sent=e["event_id"],
                    presented=receipt.get("seen"),
                    reported_use=receipt.get("reported_use"),
                    applied=receipt.get("applied"),
                    integrated=receipt.get("integrated"),
                    tested_on_export=receipt.get("tested_on_export"),
                    independent_new_information=None,
                    valid=None,
                    changed_decision=None,
                    changed_code_or_test=None,
                )
            )
        if publish and registry:
            path = root / "audit" / arm / iid
            path.mkdir(parents=True, exist_ok=True)
            records = traces(
                f"{root.name}/{arm}/{iid}", iid, events, terminal, registry, outcome["code"]
            )
            (path / "decisions.jsonl").write_text(
                "".join(
                    json.dumps(dict(r, team=sorted(roster), final_returns=returns)) + "\n"
                    for r in records
                )
            )
            (path / "review.json").write_text(json.dumps(products, indent=2))
        rows.append(
            dict(
                instance=iid,
                arm=arm,
                **outcome,
                terminal=terminal.get("termination"),
                usage=usage,
                balanced=terminal.get("tokens") == usage["total"] if terminal else None,
                roster=sorted(roster),
                peak=peak,
                action_counts_by_active_size=seen,
                decisions=decisions,
                returns=Counter(e["status"] for e in returns),
                sent=len(products),
                presented=sum(bool(x["presented"]) for x in products),
                reported_use=sum(bool(x["reported_use"]) for x in products),
                applied=sum(bool(x["applied"]) for x in products),
                tested_on_export=sum(bool(x["tested_on_export"]) for x in products),
            )
        )
    by_arm = {}
    for arm in plan["arms"]:
        sample = [r for r in rows if r["arm"] == arm]
        complete = [r for r in sample if r["terminal"]]
        total = sum(r["usage"].get("total", 0) for r in sample)
        by_arm[arm] = dict(
            planned=len(sample),
            terminated=len(complete),
            unknown=sum(r["code"] is None for r in sample),
            code=sum(r["code"] is True for r in sample),
            delivered_correct=sum(r["success"] is True for r in sample),
            peak=Counter(r["peak"] for r in complete),
            all_tokens=total,
            mean_tokens=sum(r["usage"].get("total", 0) for r in complete) / len(complete)
            if complete
            else None,
        )
    paired = {}
    for other in ("S", "F3"):
        counts = Counter()
        for iid in plan["tasks"]:
            pair = {r["arm"]: r for r in rows if r["instance"] == iid}
            a, b = pair["D"], pair[other]
            if any(x["code"] is None or x["success"] is None for x in (a, b)):
                counts["unknown"] += 1
            else:
                counts[
                    "win"
                    if a["success"] > b["success"]
                    else "loss"
                    if a["success"] < b["success"]
                    else "tie"
                ] += 1
        paired["D_vs_" + other] = counts
    return dict(summary=by_arm, paired=paired, rows=rows)
