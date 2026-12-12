"""Reconcile the fresh dynamic runs with the frozen six-task comparison."""

from collections import Counter
from pathlib import Path
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_adaptive_v309 as ref
import audit_effects_v310 as effects
from report_v303 import summarize
from run_live_fit_v310 import V, ARM, DEST, GEN, CASH, PLAN, TASKS, old, live


def replay(state):
    menu, available, removed = live.legal_menu(state)
    return menu, available, removed, {}


def requests(ep):
    seen = Counter()
    for f in (ep / "api").glob("*/request.json"):
        payload = old.read(f)["payload"]
        wire = payload["wire"]
        if not wire.get("tools"):
            continue
        content = wire["messages"][-1]["content"]
        card = json.loads(content.split("\n", 1)[1])
        for b in card.get("verification_targets", []):
            if b["reviewer"] != payload["member_id"]:
                raise ValueError("Order addressed to a different reviewer")
            seen[b["task"], b["reviewer"], b["target"], b["status"]] += 1
    return seen


def summarize_live(final):
    plan = old.read(PLAN)
    history = old.read(effects.OUT / "effects.json")
    result = summarize(V, "online mechanism replication")
    if final and not (DEST / "queue.json").exists():
        raise ValueError("Queue still open")
    if old.digest(ref.DEST / "protocol.json") != plan["original"]:
        raise ValueError("Original behavior scope changed")
    inspect = old.bind(ref.inspect_branch, P={**ref.P, **plan})
    windows = old.bind(effects.inspect, guarded_menu=replay)
    traces = []
    with sqlite3.connect(CASH.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = list(db.execute("SELECT * FROM calls WHERE arm=?", (V + "-" + ARM,)))
    result["batch"] = ref.usage(ledger)
    pairs = {}
    errors = []
    for row in result["rows"]:
        t = row["task"]
        ep = GEN / ARM / t / "episode"
        pairs[t] = {a: g["tasks"][t]["delivery"] for a, g in history["results"].items()}
        if row["status"] != "closed":
            row["code"] = row["delivery"] = None
            continue
        data = {x["id"]: x for x in ledger if x["task"] == t}
        row.update(inspect(row, data, True))
        if row["flags"]:
            errors.append([t, row["flags"]])
        records = windows(row)
        cards = requests(ep)
        for r in records:
            if "check" in r:
                at = r["step"]
                d = old.read(ep / "decisions" / f"{at:04}" / "decision.json")
                (b,) = d["verification_targets"]
                x = r["check"]
                x["assigned_views"] = cards[b["task"], b["reviewer"], b["target"], "assigned"]
                x["patch_review_receipts"] = [
                    e["at"]
                    for e in row["timeline"]
                    if e["tool"] == "run_patch_review_tests"
                    and e["at"] > at
                    and e["who"] == b["reviewer"]
                    and e.get("source") == x["target"]
                ]
        row["products"] = effects.products(row)
        row["records"] = records
        row["observed"] = effects.summarize(records)
        traces.extend(records)
        pairs[t]["live"] = row["delivery"]
        end = ref.read(ep.parent / "endpoints.json")
        row["empty"] = end.get("code", {}).get("empty")
        row["scorer_status"] = end.get("code", {}).get("status")
    result["audit_flags"] = errors
    result["paired_delivery"] = pairs
    result["mechanism"] = effects.summarize(traces)
    # Preserve the historical main-workspace-only metric, alongside the complete
    # test path that includes authenticated immutable patch views.
    checks = [r["check"] for r in traces if "check" in r]
    result["mechanism"]["verification"].update(
        received_bound_target=sum(c["assigned_views"] > 0 for c in checks),
        reviewed_patch=sum(bool(c["patch_review_receipts"]) for c in checks),
        tested_assigned_version=sum(
            bool(c["patch_review_receipts"] or c["matches_by_content"] or c["exact"])
            for c in checks
        ),
    )
    result["mechanism"]["dependency_edits"] = Counter(
        o["operation"]
        for row in result["rows"]
        for d in row.get("decisions", [])
        if d["applied"]
        for o in d["operations"]
        if o["dimension"] == "D4"
    )
    rows = result["rows"]
    done = [r for r in rows if r["status"] == "closed"]
    charge = sum(old.read(ref.DEST / "openings" / (r["task"] + ".json"))["nanoyuan"] for r in done)
    result["total"] = dict(
        planned=len(TASKS),
        closed=len(done),
        code=sum(r["code"] is True for r in done),
        delivery=sum(r["delivery"] is True for r in done),
        unknown=sum(r["code"] is None or r["delivery"] is None for r in rows),
        empty=sum(r["empty"] is True for r in done),
        logical_tokens=sum(r["logical_with_opening"] for r in done),
        reused_opening_nanoyuan=charge,
        new_nanoyuan=result["batch"].get("nanoyuan", 0),
        adopted_tasks=sum(bool(r["products"]["adopted"]) for r in done),
        strategy_calls=sum(r["by_part"].get("OSA", {}).get("calls", 0) for r in done),
        strategies_tokens=sum(r["by_part"].get("OSA", {}).get("tokens", 0) for r in done),
    )
    return result


if __name__ == "__main__":
    final = "final" in sys.argv
    report = summarize_live(final)
    old.save((DEST if final else GEN) / "audit.json", report)
    print(report["total"], report["mechanism"], report["audit_flags"])
