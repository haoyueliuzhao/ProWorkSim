"""Rebuild the v276–v279 audit tables from sealed reports, without starting a model or grader."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = "osa-adaptation-v276-v279"
OBSERVER = "osa-coordination-observer-v277-2"
REPAIR = "osa-repair-verification-v276-2"
OUT = ROOT / "artifacts/osa-v276-v279-audit"
MEASURES = ("calls", "tokens", "nanoyuan")


def measures(row):
    return {k: row[k] for k in MEASURES}


def build():
    sources = {}

    def receipt(rel):
        path = ROOT / "artifacts" / rel
        data = path.read_bytes()
        sources[path.relative_to(ROOT).as_posix()] = sha256(data).hexdigest()
        return json.loads(data)

    initial = receipt(f"{CAMPAIGN}/results.json")
    repair = receipt(f"{REPAIR}/final-audit.json")
    observer = receipt(f"{OBSERVER}/final/final-audit.json")
    pilot = receipt(f"{CAMPAIGN}/pilot-r1/results.json")
    protocol = receipt(f"{CAMPAIGN}/pilot-r1/protocol.json")
    ledger = pilot["ledger"]
    costs = {
        "v276_engineering": measures(initial["physical_totals"]["v276"]),
        "v276_followup": measures(repair["actual_total"]),
        "v277_historical_discovery_and_review": measures(initial["physical_totals"]["v277"]),
        "v277_observer_fresh_reviews": measures(observer["paid_total"]),
        "v278_decisions_and_review": measures(initial["physical_totals"]["v278"]),
        "v279_solving": measures(ledger["physical_solving"]),
        "v279_blind_review": measures(ledger["blind_review"]),
    }
    total = {k: sum(r[k] for r in costs.values()) for k in MEASURES}
    start = initial["opening_account"]
    if (
        start["remaining"] - ledger["remaining"] != total["nanoyuan"]
        or ledger["paid"] - start["paid"] != total["nanoyuan"]
    ):
        raise ValueError("Physical study receipts differ from the account interval")

    grouped = {}
    for arm in protocol["arms"]:
        rows = [r for r in pilot["rows"] if r["arm"] == arm]
        roles = sum((Counter(r["role_tokens"]) for r in rows), Counter())
        logical = sum((Counter(r["logical_usage"]) for r in rows), Counter())
        costs_by_role = {
            "opening_osa": sum(r["opening"]["logical_tokens"] for r in rows),
            "midtask_osa": roles["osa"],
            "worker_agent": sum(n for k, n in roles.items() if k.startswith("agent:")),
            "worker_history_summarization": sum(
                n for k, n in roles.items() if k.startswith("condenser:")
            ),
        }
        if sum(costs_by_role.values()) != logical["tokens"]:
            raise ValueError(f"Role tokens do not reconcile for {arm}")
        grouped[arm] = dict(
            planned=len(protocol["blocks"]),
            code=sum(r["endpoints"]["code"]["resolved"] is True for r in rows),
            delivered=sum(r["endpoints"]["delivery"]["resolved"] is True for r in rows),
            logical=logical,
            role_tokens=costs_by_role,
            opportunities=sum(r["mechanisms"]["stats"]["opportunities"] for r in rows),
            named_tools=sum(sum(r["mechanisms"]["worker_actions"].values()) for r in rows),
            accepted_tools=sum(sum(r["mechanisms"]["accepted_tools"].values()) for r in rows),
        )

    by_task = {}
    for b in protocol["blocks"]:
        task = b["task"]
        rows = {r["arm"]: r for r in pilot["rows"] if r["task"] == task}
        if set(rows) != set(grouped):
            raise ValueError(f"Incomplete paired block: {task}")
        for field in ("graph", "plan", "logical_tokens"):
            if rows["OSA-I"]["opening"][field] != rows["OSA-ID"]["opening"][field]:
                raise ValueError(f"Mismatched paired opening: {task}/{field}")
        tokens = {arm: r["logical_usage"]["tokens"] for arm, r in rows.items()}
        by_task[task] = dict(
            tokens=tokens,
            experience_minus_dynamic=tokens["OSA-ID-E"] - tokens["OSA-ID"],
            code={arm: r["endpoints"]["code"]["resolved"] for arm, r in rows.items()},
            correct_delivery={
                arm: r["endpoints"]["delivery"]["resolved"] for arm, r in rows.items()
            },
        )
    base = grouped["OSA-ID"]["logical"]["tokens"]
    exp = grouped["OSA-ID-E"]["logical"]["tokens"]
    sensitivity = {
        t: (exp - r["tokens"]["OSA-ID-E"]) / (base - r["tokens"]["OSA-ID"]) - 1
        for t, r in by_task.items()
    }

    tasks = set(by_task)
    overlaps = {}
    for name in ("mapping", "response"):
        rules = receipt(f"{CAMPAIGN}/libraries/topologies/{name}.json")["rules"].values()
        src = {o["task"] for r in rules for o in r["observations"]}
        overlaps[name] = sorted(tasks & src)
    states = receipt(f"{CAMPAIGN}/decisions/protocol.json")["rows"]
    overlaps["v278_decision_sites"] = sorted(tasks & {r["task"] for r in states})
    overlaps["observer_blind_panels"] = protocol["observer_review_task_overlap"]

    confirmations = []
    for phase, name, prefix in [
        ("first", "evaluation.json", "first_blind"),
        ("second", "r3/evaluation.json", "second_blind"),
        ("final", "final/evaluation.json", "final_blind"),
    ]:
        item = receipt(f"{OBSERVER}/{name}")
        for kind in ("fresh_random", "fresh_refusal"):
            counts = item["splits"][kind]
            after = observer["groups"][f"{prefix}/{kind}"]
            confirmations.append(
                dict(
                    panel=phase,
                    sample=kind,
                    tasks_across_both_samples=item["fresh_tasks"],
                    confirmed=counts.get("CONFIRMED", 0),
                    normal=counts.get("NORMAL", 0),
                    unknown=counts.get("UNKNOWN", 0),
                    as_run_detected=counts.get("alerts_linked_windows", 0),
                    as_run_false_on_normal=counts.get("alerts_normal_windows", 0),
                    final_version_replay_detected=after.get("detected", 0),
                    final_version_replay_false_on_normal=after.get("normal_flagged", 0),
                )
            )
    return dict(
        evidence_head="9ca4bba1a0956eea423ccf44651400a74d1be43a",
        previous_audit_commit="f920e8e",
        physical_by_phase=costs,
        physical_total=total,
        closing_account={
            k: ledger[k]
            for k in (
                "ledger",
                "ceiling",
                "paid",
                "remaining",
                "pending",
                "protected",
                "spendable_after_reserve",
            )
        },
        opening_account=start,
        four_arm_comparison=grouped,
        paired_tasks=by_task,
        experience_minus_dynamic_total=exp - base,
        experience_relative_delta_with_one_task_omitted=sensitivity,
        pilot_task_overlap=overlaps,
        observer_independent_samples=confirmations,
        source_sha256=sources,
    )


def check_ledger(data):
    """Read the historical settled interval even when newer studies have since used the account."""
    start, end = data["opening_account"]["paid"], data["closing_account"]["paid"]
    db_path = ROOT / data["closing_account"]["ledger"]
    total = Counter()
    lanes = set()
    by_phase = {phase: Counter() for phase in data["physical_by_phase"]}
    # Specific names precede the funding batch prefix shared by multiple purposes.
    purposes = [
        ("v279_blind_review", ("osa-adaptation-pilot-v279-r1-blind-",)),
        ("v279_solving", ("osa-adaptation-pilot-v279-r1-",)),
        ("v278_decisions_and_review", ("osa-v278-", "osa-adaptation-v276-v279-v278-blind-quality")),
        ("v277_historical_discovery_and_review", ("osa-adaptation-v276-v279-",)),
        ("v277_observer_fresh_reviews", ("osa-coordination-observer-v277-2-",)),
        ("v276_engineering", ("osa-v276-",)),
        ("v276_followup", ("osa-verified-public-repair-", "osa-public-repair-")),
    ]
    with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            """SELECT arm,tokens,amount,usage FROM (
            SELECT arm,tokens,amount,usage,SUM(amount) OVER (ORDER BY rowid) AS cumulative
            FROM calls WHERE status='settled') WHERE cumulative>? AND cumulative<=?""",
            (start, end),
        )
        for arm, n, amount, raw in rows:
            u = json.loads(raw)
            if n != u["prompt_tokens"] + u["completion_tokens"]:
                raise ValueError("A settled request has inconsistent token counts")
            lanes.add(arm)
            phase = next((p for p, prefixes in purposes if arm.startswith(prefixes)), None)
            if phase is None:
                raise ValueError(f"Unaccounted experimental lane: {arm}")
            by_phase[phase].update(calls=1, tokens=n, nanoyuan=amount)
            total.update(
                calls=1,
                tokens=n,
                nanoyuan=amount,
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
            )
    if measures(total) != data["physical_total"] or by_phase != data["physical_by_phase"]:
        raise ValueError("The physical ledger differs from the seven published phase totals")
    print(json.dumps(dict(**total, distinct_lanes=len(lanes))))


def check_scores():
    study = json.loads((ROOT / "artifacts" / CAMPAIGN / "pilot-r1/results.json").read_bytes())
    for row in study["rows"]:
        code, delivery = (row["endpoints"][k] for k in ("code", "delivery"))
        full = code["official_tests"]
        raw = (ROOT / full["path"]).read_bytes()
        receipt = (ROOT / code["receipt"]).read_bytes()
        if (
            sha256(raw).hexdigest() != full["sha256"]
            or sha256(receipt).hexdigest() != code["receipt_sha256"]
            or json.loads(raw)[row["task"]]["resolved"] is not code["resolved"]
            or json.loads(receipt)["resolved"] is not code["resolved"]
        ):
            raise ValueError(f"Official report differs for {row['task']}/{row['arm']}")
        if (
            row["submitted"] is not True
            or delivery["status"] != "identical_locked_code"
            or any(code[k] != delivery[k] for k in ("tree", "patch", "resolved"))
        ):
            raise ValueError(f"Legal submission differs for {row['task']}/{row['arm']}")
    print(f"Verified {len(study['rows'])} official reports and matching latest legal submissions")


def plot(data):
    from io import StringIO

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams.update(
        {"svg.fonttype": "none", "svg.hashsalt": "osa-v279-paired-token-audit", "font.size": 11}
    )
    tasks = data["paired_tasks"]
    values = [v["experience_minus_dynamic"] / 10000 for v in tasks.values()]
    labels = [task.replace("__", "/").split("/")[-1] for task in tasks]
    fig, ax = plt.subplots(figsize=(8.2, 3.35), layout="constrained")
    ax.barh(
        labels,
        values,
        height=0.44,
        color=["#a45531" if v > 0 else "#287579" for v in values],
        zorder=2,
    )
    ax.invert_yaxis()
    ax.axvline(0, color="#273448", linewidth=1)
    for i, value in enumerate(values):
        ax.annotate(
            f"{value:+.2f}",
            (value, i),
            xytext=(6 if value >= 0 else -6, 0),
            textcoords="offset points",
            ha="left" if value >= 0 else "right",
            va="center",
        )
    ax.margins(x=0.16, y=0.17)
    ax.grid(axis="x", color="#dce1e4", linewidth=0.65, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(axis="both", length=0, pad=6)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlabel("OSA-ID-E minus OSA-ID (10,000 tokens)")
    svg = StringIO()
    fig.savefig(
        svg,
        format="svg",
        metadata={
            "Date": None,
            "Description": "Per-task paired difference in team input plus output. A negative value means the experience arm used fewer tokens.",
        },
    )
    plt.close(fig)
    (OUT / "paired-token-difference.svg").write_text(
        "\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plot", action="store_true", help="Render the report figure with Matplotlib."
    )
    parser.add_argument(
        "--check-ledger",
        action="store_true",
        help="Compare against the existing local request ledger in read-only mode.",
    )
    parser.add_argument(
        "--check-scores",
        action="store_true",
        help="Verify the original local official reports and the matching legal candidate identities.",
    )
    args = parser.parse_args()
    summary = build()
    if args.check_ledger:
        check_ledger(summary)
    if args.check_scores:
        check_scores()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if args.plot:
        plot(summary)
