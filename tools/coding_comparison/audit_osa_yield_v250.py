"""Link frozen organization receipts to actor-specific evidence without inferring adoption."""

from collections import Counter
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from trace_osa_products import summarize, read, ROOT, RUN

OUT = ROOT / "artifacts/osa-yield-v250"
BASE = RUN / "osa-coverage-fail12-v1/coverage"


def rejection(error):
    text = error.splitlines()[0]
    if text.startswith("Only CHANGE"):
        return "INVALID_CANDIDATE", "decision_candidate_mismatch"
    if text.startswith(("Expecting ", "Extra data", "Unterminated ")):
        return "SCHEMA_ERROR", "invalid_json"
    if text.startswith(("Additional properties",)) or "required property" in text:
        return "SCHEMA_ERROR", "schema_fields"
    raise ValueError(text)


def audit_episode(ep):
    products = summarize(ep)
    outcomes = read(ep / "boundary.json")["outcomes"]
    rows = []
    seen = set()
    for folder in sorted((ep / "decisions").iterdir()):
        d = read(folder / "decision.json")
        state = read(folder / "state.json")
        ops = d.get("completed", [])
        choice = next((c for c in state["candidates"].values() if c["operations"] == ops), {})
        facts = state["project_graph"]
        row = dict(
            step=d["opportunity"],
            decision=d["status"],
            receipt=str(folder.relative_to(ROOT)),
            triggers=list(facts),
            trigger_reason=facts.get("coverage", {}).get("reason"),
            obligation_ids=list(state["obligation_graph"]),
            operations=ops,
            producer=choice.get("producer"),
            recipient=choice.get("consumer"),
            expected_product=choice.get("artifact"),
        )
        if row["decision"] == "rejected":
            row["error"] = d["error"].splitlines()[0]
            row["rejection_class"], row["subtype"] = rejection(row["error"])
        if row["decision"] == "CHANGE":
            if not choice or not ops:
                raise ValueError("Unmatched activated plan")
            key = json.dumps(ops, sort_keys=True)
            row["repeat_in_task"] = key in seen
            seen.add(key)
        rows.append(row)
    changes = [row for row in rows if row["decision"] == "CHANGE"]
    for n, row in enumerate(changes):
        end = changes[n + 1]["step"] if n + 1 < len(changes) else len(outcomes)
        start = row["step"]
        producer = row["producer"]

        def included(e):
            return start < e["step"] <= end and e["actor"] == producer

        actions = [
            (s, o)
            for s, o in enumerate(outcomes, 1)
            if start < s <= end and o.get("worker_id") == producer
        ]
        row.update(
            window_end=end,
            producer_opportunities=len(actions),
            executed_actions=[
                (s, o["decision"]["action"])
                for s, o in actions
                if (o.get("response") or {}).get("ok") and o.get("decision")
            ],
            messages=[
                m for m in products["messages"] if included(m) and m["to"] == row["recipient"]
            ],
            tests=[t for t in products["tests"] if included(t)],
            patches=[k for k, v in products["patches"].items() if included(v)],
        )
        row["cross_member_adoptions"] = [
            i
            for i in products["integrations"]
            if i["patch"] in row["patches"]
            and i["actor"] == row["recipient"]
            and producer != i["actor"]
            and i["step"] > products["patches"][i["patch"]]["step"]
        ]
    return dict(
        decisions=rows,
        candidate_lock=(ep / "candidate-lock.json").is_file(),
        closure_lock=(ep / "closure/lock.json").is_file(),
        termination=read(ep / "result.json").get("termination"),
        outcomes=len(outcomes),
    )


def main():
    tasks = {ep.parent.name: audit_episode(ep) for ep in sorted(BASE.glob("*/episode"))}
    rows = [r for t in tasks.values() for r in t["decisions"]]
    changes = [r for r in rows if r["decision"] == "CHANGE"]
    counts = dict(
        status=Counter(r["decision"] for r in rows),
        rejected=Counter(r["subtype"] for r in rows if "subtype" in r),
        activations_by_dimension=Counter(
            d for r in changes for d in {op["dimension"] for op in r["operations"]}
        ),
        repeated=sum(r["repeat_in_task"] for r in changes),
        with_opportunity=sum(bool(r["producer_opportunities"]) for r in changes),
        with_action=sum(bool(r["executed_actions"]) for r in changes),
        with_message=sum(bool(r["messages"]) for r in changes),
        with_explicit_read=sum(any(m["reads"] for m in r["messages"]) for r in changes),
        with_test=sum(bool(r["tests"]) for r in changes),
        with_patch=sum(bool(r["patches"]) for r in changes),
        with_adoption=sum(bool(r["cross_member_adoptions"]) for r in changes),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "decision-audit.json").write_text(
        json.dumps(dict(counts=counts, tasks=tasks), indent=2) + "\n"
    )
    print(counts)


if __name__ == "__main__":
    main()
