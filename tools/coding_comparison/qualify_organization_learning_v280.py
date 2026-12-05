"""Close the engineering gate using the new SDK run, raw traces and positive/negative controls."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as study
from organization_learning_v280 import ART, OLD, PILOT, ROOT, read, save, digest, rel


def run():
    plans = read(PILOT / "results.json")["rows"]
    rows = [read(ART / "replay" / r["arm"] / (r["task"] + ".json")) for r in plans]
    sdk = read(ART / "sdk.json")
    lib = study.build_library()
    cases = read(PILOT / "engineering-review.json")
    tests = read(ART / "targeted-tests.json")
    control = OLD / "engineering/controls.json"
    stream = next(r for r in read(control)["rows"] if r["task"].startswith("sympy"))
    scope = ROOT / "artifacts/osa-repair-verification-v276-2/assigned-test-window/witness.json"
    receipt = sdk["receipt"]["receipt"]
    old = read(OLD / "engineering/sdk-membership.json")
    expected = {
        p["arm"] + "/" + p["task"]: p["mechanisms"]["stats"]["opportunities"] for p in plans
    }
    actual = {"/".join(Path(r["root"]).parts[-3:-1]): r["opportunities"] for r in rows}
    checks = dict(
        experience_types=set(lib["types"])
        == {"OpeningExperience", "ResponseExperience", "Counterexample"},
        frozen_catalog_readable=len(study.memory.load(study.LIBRARY, lib["revision"]))
        == sum(lib["types"].values()),
        native_graph=receipt["after"]["version"] > receipt["before"]["version"]
        and {"JOIN", "SPLIT", "DEPEND", "TURN"} <= {v["operation"] for v in receipt["operations"]},
        actual_new_worker=sdk["first_action"]["actor"] == "member_003"
        and sdk["first_action"]["status"] == "ok",
        native_exit_and_remaining_work=old["passed"]
        and old["result"]["retirement_stops_dispatch"]
        and old["result"]["recipient_integrated"],
        all_historical_branches=actual == expected and all(r["three_graph_replay"] for r in rows),
        original_sources=all(
            r["case_original"]["source"]
            and r["project_chain"]
            and all(a["origin"]["receipt_sha256"] for a in r["action_sources"])
            for r in rows
        ),
        all_change_versions=all(
            not d.get("intermediate_snapshots") for r in rows for d in r["opens_and_decisions"]
        ),
        targeted_controls=tests.get("exit") == 0 and tests.get("passed", 0) > 0,
        partial_case_return=stream["timed_out"]
        and stream["lead_seconds"] > 0
        and cases["cases"]["sympy__sympy-13878"],
        bound_public_verification=cases["admitted"] and read(scope)["product_unchanged"],
    )
    costs = sum(r["model_bound_named_actions"] for r in rows)
    counts = dict(
        branches=len(rows),
        opportunities=sum(actual.values()),
        native_bound_tools=costs,
        project_events=sum(r["project_events"] for r in rows),
        cases=sum(r["cases"] for r in rows),
        refusals=sum(len(r["refusals"]) for r in rows),
        decision_bases=sum(len(r["opens_and_decisions"]) for r in rows),
        delivered_messages=sum(len(r["messages"]) for r in rows),
        messages_with_exact_recipient_request=sum(
            bool(v["exact_paid_presentations"]) for r in rows for v in r["messages"]
        ),
    )
    sources = [
        ART / "contracts.json",
        ART / "library.json",
        ART / "sdk.json",
        ART / "targeted-tests.json",
        control,
        scope,
        PILOT / "engineering-review.json",
        OLD / "engineering/sdk-membership.json",
        *sorted((ART / "replay").glob("*/*.json")),
    ]
    result = dict(
        passed=all(checks.values()),
        checks=checks,
        counts=counts,
        library=lib["revision"],
        verification_axes=dict(
            design="Pylint original fails/repaired passes plus positive control",
            execution="same input and source/tree receipt",
            presentation="original partial results and receiver request identities",
            adoption="cited own edit plus named current-version test; historical natural language reply remains a separate observation",
            coverage="Only evidenced entries are covered; a green public suite can miss an alternative public entry",
        ),
        cost=dict(new_model_calls=0, new_official_scores=0),
        sources={rel(f): digest(f) for f in sources},
    )
    save(ART / "gate.json", result)
    if not result["passed"]:
        raise ValueError(checks)
    return result


if __name__ == "__main__":
    print(run()["counts"])
