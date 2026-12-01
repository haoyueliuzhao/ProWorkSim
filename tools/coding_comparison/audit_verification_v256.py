"""Reconcile frozen first responses, then separately replay mechanically unambiguous identities."""

import json, re, sqlite3
from collections import Counter
from copy import deepcopy
from pathlib import Path
from proworksim import software_osa_verification_v255_1 as revision

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/osa-verification-v256"
RUN = ROOT / "runs/coding-baselines-25-20261130"
read = lambda f: json.loads(f.read_bytes())


def main():
    plan = read(ART / "protocol.json")
    responses = read(ART / "results.json")
    tally = {}
    cases = []
    failures = Counter()
    roles = Counter()
    replay = Counter()
    for case in plan["cases"]:
        task = case["task"]
        state = read(RUN / "generation" / plan["version"] / task / "state.json")
        row = dict(task=task, stratum=case["stratum"], arms={})
        cases.append(row)
        for arm in "AB":
            rows = responses[task][arm]
            row["arms"][arm] = {
                "valid": sum(z["valid"] for z in rows),
                "actions": [z.get("action") for z in rows],
            }
            for n, z in enumerate(rows, 1):
                if arm != "B":
                    continue
                error = z.get("error", "")
                if error:
                    failures[error] += 1
                a = deepcopy(z.get("answer", {}))
                p = a.get("work_plan", {})
                if not p:
                    continue
                if error.startswith("Plan roles"):
                    ids = set(re.findall(r"member_\d+", p["recipient"]))
                    kind = (
                        "ambiguous"
                        if len(ids) != 1
                        else "recipient_id_only"
                        if p["recipient"] in ids
                        else "id_with_prose"
                    )
                    roles[kind] += 1
                if p.get("target") not in revision.original.targets(state):
                    continue
                t = revision.original.targets(state)[p["target"]]
                c = state["candidates"].get(a.get("choice"), {})
                intended = c.get("producer", t["owner"])
                if p.pop("first_actor", None) != intended:
                    continue
                ids = set(re.findall(r"member_\d+", str(p.get("recipient"))))
                if len(ids) != 1:
                    continue
                p["recipient"] = ids.pop()
                try:
                    revision.intent(state, a)
                except Exception:
                    continue
                replay["original_valid" if z["valid"] else "previously_rejected"] += 1
    db = sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True)
    ledger = db.execute(
        "select status,count(*),sum(tokens),sum(amount) from calls where method like ? group by status",
        (plan["version"] + "/%",),
    ).fetchall()
    total = sum(r[3] for r in ledger)
    balance = plan["cap"] - db.execute("select sum(amount) from calls").fetchone()[0]
    for arm in "AB":
        tally[arm] = dict(
            valid=sum(c["arms"][arm]["valid"] for c in cases),
            planned=36,
            unanimous_valid=sum(c["arms"][arm]["valid"] == 3 for c in cases),
        )
    summary = dict(
        cases=cases,
        tally=tally,
        B_rejections=failures,
        recipient_rejections=roles,
        offline_reencoding=replay,
        ledger=ledger,
        cost_nanoyuan=total,
        remaining_nanoyuan=balance,
        v257_gate="closed" if tally["B"]["valid"] < 35 else "requires semantic review",
    )
    (ART / "gate-review.json").write_text(json.dumps(summary, indent=2) + "\n")
    print({k: v for k, v in summary.items() if k != "cases"})


if __name__ == "__main__":
    main()
