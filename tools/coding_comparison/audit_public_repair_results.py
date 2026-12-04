"""Join engineering endpoints and physical costs without using an offline test as a team delivery."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from verify_public_repair_probe import ART, PRIOR, TASK
import qualify_public_call_activity as activity
import design_public_repair_check as old_design
import design_public_repair_check_r2 as new_design
import report_public_repair as report
from initial_budget_v266 import usage


def run():
    report.run(activity.ART)
    original = read(PRIOR / "engineering/admission-review.json")
    first = read(ART / "result.json")
    latest = read(activity.ART / "result.json")
    r = latest["generation"]
    opening = read(ART / "qualification-protocol.json")["account"]
    closing = account()
    lanes = {
        "initial_native": first["generation"]["arm"],
        "initial_test_design": old_design.LANE,
        "activity_native": r["arm"],
        "repaired_test_design": new_design.LANE,
    }
    amounts = {k: usage(TASK, v, path=ROOT / closing["ledger"]) for k, v in lanes.items()}
    total = {
        k: sum(s.get("settled", {}).get(k, 0) for s in amounts.values())
        for k in ("tokens", "calls", "nanoyuan")
    }
    ep = ROOT / r["episode"]
    start = read(ep / "engineering-start.json")
    visible = 0
    from hashlib import sha256

    for f in (ep / "api").glob("*/request.json"):
        packet = read(f)["payload"]
        if packet["member_id"] == start["member"] and any(
            m.get("role") == "user"
            and isinstance(m.get("content"), str)
            and sha256(m["content"].encode()).hexdigest() == start["message_sha256"]
            for m in packet["wire"]["messages"]
        ):
            visible += 1
    proof = latest.get("qualified_receipt") or {}
    strict = bool(
        r["status"] == "closed"
        and visible
        and proof.get("status") == "demonstrated"
        and latest.get("replay", {}).get("all_paid_bound")
        and latest.get("replay", {}).get("action_origins_complete")
    )
    cases = dict(original["cases"])
    cases[TASK] = strict
    result = dict(
        previous_engineering=original["cases"],
        qualified_cases=cases,
        first_attempt_terminated=first["generation"]["termination"],
        later_team=dict(
            witness=strict,
            legal_submission_on_same_tree=latest.get("same_tree_delivery"),
            checked_nodes=list(latest.get("checked_sources", {})),
            original_feedback_presented_in=visible,
            terminal=r.get("termination"),
            official_code_score=None,
        ),
        independent_design=dict(
            prior_forms_executed=sum(
                bool(a.get("executed")) for a in read(ART / "test-design-result.json")["attempts"]
            ),
            measured=[
                a["met"] for a in read(activity.ART / "test-design/results.json")["observations"]
            ],
            source=rel(activity.ART / "test-design/repair-proposal.json"),
        ),
        paid_by_stage=amounts,
        paid_total=total,
        opening_cash=opening,
        closing_cash=closing,
        reconciled=closing["paid"] - opening["paid"] == total["nanoyuan"]
        and closing["pending"] == 0,
        held_reserve=read(PRIOR / "protocol.json")["protected_nanoyuan"],
        all_engineering=all(cases.values()),
        native_scope="Public differential verification, not an official hidden code score. Prior unaffected subjects have historical native results and were replayed read-only without this task's specific obligation.",
        official_pilot=dict(
            current_new_runs=0, frozen_predecessor=rel(PRIOR / "pilot/admission.json")
        ),
        source_digests={
            rel(f): digest(f)
            for f in (
                ART / "result.json",
                activity.ART / "result.json",
                activity.ART / "prior-selection.json",
                activity.ART / "test-design/results.json",
                PRIOR / "engineering/admission-review.json",
            )
        },
    )
    save(ART / "audit.json", result)


if __name__ == "__main__":
    run()
