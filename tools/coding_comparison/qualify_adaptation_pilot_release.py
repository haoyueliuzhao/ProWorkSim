"""Reconcile the completed engineering amendment against the original three task-specific criteria."""

from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, digest, read, rel, save
from report_adaptation_admission import account_trace

DEST = ART / "pilot-r1"


def native_actions(ep):
    journal = ep / "runtime/experience.jsonl"
    decisions, replies = [], {}
    with journal.open() as stream:
        for n, line in enumerate(stream, 1):
            event = json.loads(line)
            if event["kind"] == "policy_decision":
                decisions.append((event["worker_id"], event["payload"]["decision"], n))
            elif event["kind"] == "model_tool_result":
                payload = event["payload"]
                key = event["worker_id"], payload["model_tool_call_id"]
                if key in replies:
                    raise ValueError("Duplicate native tool outcome")
                replies[key] = payload["world_response"]
    return [
        (
            dict(worker_id=m, decision=d, response=replies[m, d["model_tool_call_id"]]),
            rel(journal) + "#line=" + str(n),
        )
        for m, d, n in decisions
    ]


def qualify():
    target = DEST / "engineering-review.json"
    if target.is_file():
        return read(target)
    previous = ART / "engineering/admission-review.json"
    verdict = read(ART / "engineering/verdict.json")
    cases = dict(read(previous)["cases"])
    repair = ROOT / "artifacts/osa-repair-verification-v276-2"
    check = repair / "assigned-test-window"
    witness = read(check / "witness.json")
    generation = read(check / "live.json")
    ep = ROOT / generation["episode"]
    last = witness["sequence"][-1]
    actual = ROOT / last["request"]
    if digest(actual) != last["receipt_sha256"] or last["tree"] != witness["tree"]:
        raise ValueError("Unbound two-product comparison")
    receipt = read(actual)
    start = read(ep / "engineering-start.json")
    actor = witness["actor"]
    messages = [read(f)["payload"] for f in (ep / "api").glob("*/request.json")]
    exposure = sum(
        any(
            m["role"] == "user"
            and isinstance(m.get("content"), str)
            and sha256(m["content"].encode()).hexdigest() == start["message_sha256"]
            for m in p["wire"]["messages"]
        )
        for p in messages
        if p["member_id"] == actor
    )
    native = native_actions(ep)
    append_plan = read(check / "protocol.json")
    trace = account_trace(
        generation,
        ep,
        {"account": append_plan["opening_cash"]["ledger"]},
        actions=native,
        index_path=DEST / "pylint-replay.json",
    )
    underlying = receipt["baseline_comparison"]["test_file_control"]["repair_verification"]["cases"]
    paired = {r["node"]: (r["original"], r["candidate"], r["evidence"]) for r in underlying}
    assertions = [
        paired.get(witness["target"]) == ("failed", "passed", "target_assertion_changed"),
        paired.get(witness["positive"]) == ("passed", "passed", "positive_control"),
        receipt["execution"]["actor_id"] == start["member"] == actor,
        receipt["execution"]["source_reference"] == witness["source"],
        receipt["execution"]["input_tree_sha256"] == witness["tree"],
        receipt["execution"]["command_executed"] and not receipt["execution"]["hidden_evaluator"],
        witness["product_unchanged"],
        last["original_target_failure"]["phase"] == "call"
        and last["original_target_failure"]["assertion_observed"],
        digest(ROOT / witness["authoring"]["response"]) == witness["authoring"]["sha256"],
        generation["status"] == "predeclared_verification_window_end",
        len(native) == witness["at"] == append_plan["opportunity_limit"],
        exposure > 0,
        trace["all_paid_bound"],
        trace["event_replay"],
        trace["graphs_replay"],
        trace["unmatched_tool_origins"] == 0,
    ]
    cases[witness["task"]] = all(assertions)
    sources = [
        previous,
        ART / "engineering/verdict.json",
        ART / "engineering/protocol.json",
        check / "protocol.json",
        check / "witness.json",
        check / "live.json",
        actual,
        ROOT / "artifacts/osa-coordination-observer-v277-2/final/native-routing.json",
        ROOT / "artifacts/osa-coordination-observer-v277-2/final/deployed-replay.json",
        ART / "decisions/results.json",
    ]
    result = dict(
        admitted=bool(
            all(cases.values())
            and verdict["sdk"]
            and verdict["complete_replay"]
            and verdict["live_stream_controls"]
        ),
        cases=cases,
        requirements=read(sources[2])["criteria"],
        exact_receipt_exposures=exposure,
        authentic_actions=len(native),
        replay=trace,
        natural_pylint_submission=witness["natural_submission"],
        independent_copy_submission=read(check / "copy-closeout.json")["accepted"],
        admission_basis="Actual worker-authored discriminating test and independent working input on the same product. The scripted copy submission is reported separately and has no role in this decision.",
        sources={rel(s): digest(s) for s in sources},
    )
    save(target, result)
    return result


if __name__ == "__main__":
    qualify()
