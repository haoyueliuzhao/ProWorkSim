"""Reconcile fresh attempts to provider usage and evaluate the first preregistered gate."""

from collections import Counter
import json
from pathlib import Path
import sqlite3
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"


def read(path):
    return json.loads(path.read_bytes())


def seal(version):
    art = ROOT / "artifacts" / version
    p = read(art / "protocol.json")
    results = read(art / "results.json")
    failures = []
    tasks = []
    totals = {a: Counter() for a in "AB"}
    errors = Counter()
    for case in p["cases"]:
        iid = case["task"]
        state = read(RUN / "generation" / version / iid / "state.json")
        assert (
            sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            == case["state_hash"]
        )
        row = {"task": iid, "stratum": case["stratum"]}
        for arm in "AB":
            decisions = []
            for n, result in enumerate(results[iid][arm], 1):
                usage = result.get("usage", {})
                accepted = result["valid"]
                t = totals[arm]
                t.update(
                    attempts=1,
                    valid=int(accepted),
                    tokens=usage.get("total_tokens", 0),
                    nanoyuan=usage.get("peak_cost_nanoyuan", 0),
                )
                decisions.append(result.get("action", "invalid"))
                if not accepted:
                    reason = result.get("error", "unknown")
                    code = (
                        "recipient_mismatch"
                        if reason == "Recipient outside the assigned package"
                        else "missing_field"
                        if "is a required property" in reason
                        else "tool_call_count"
                        if "tool_calls" in reason or "values to unpack" in reason
                        else "unexpected_field"
                        if "Additional properties" in reason
                        else "invalid_enum"
                        if "is not one of" in reason
                        else "json_syntax"
                        if reason.startswith(("Expecting ", "Unterminated", "Extra data"))
                        else "other"
                    )
                    a = result.get("answer", {})
                    c = state["candidates"].get(a.get("choice"), {})
                    failures.append(
                        dict(
                            task=iid,
                            arm=arm,
                            rep=n,
                            reason=reason,
                            code=code,
                            selected=a.get("choice"),
                            candidate_receiver=c.get("consumer"),
                            output_receiver=a.get("work_plan", {}).get("recipient"),
                        )
                    )
                    if arm == "B":
                        errors[code] += 1
            row[arm] = decisions
        tasks.append(row)
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        cost = db.execute(
            "select sum(amount) from calls where method like ? and status='settled'",
            (version + "/%",),
        ).fetchone()[0]
        remaining = p["cap"] - db.execute("select sum(amount) from calls").fetchone()[0]
    assert cost == sum(t["nanoyuan"] for t in totals.values())
    data = dict(
        tasks=tasks,
        totals=totals,
        errors=errors,
        failures=failures,
        cost_nanoyuan=cost,
        remaining_nanoyuan_at_audit=remaining,
        gate="closed" if totals["B"]["valid"] < 35 else "pending semantic review",
        independent_unit="12 archived task states; 3 fresh generations per arm per state",
    )
    (art / "gate-review.json").write_text(json.dumps(data, indent=2) + "\n")
    print(version, totals, errors, remaining / 1e9)


if __name__ == "__main__":
    for v in ("osa-verification-v256-1", "osa-verification-v256-2"):
        if (ROOT / "artifacts" / v / "results.json").exists():
            seal(v)
