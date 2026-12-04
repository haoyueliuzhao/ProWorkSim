"""Grade the three autonomous engineering gates, preserving the earlier official task scores."""

from collections import Counter
from hashlib import sha256
import re

from prepare_initial_panel_v266 import ROOT, read, save

ART = ROOT / "artifacts/osa-organization-v273"
PLAN = ART / "gate-protocol.json"


def evaluate(task, spec, *, run=None):
    if run is None:
        run = read(ART / "autonomous" / (task + ".json"))
    ep = ROOT / run["episode"]
    start = read(ep / "engineering-start.json")
    b = read(ep / "boundary.json")
    locked = read(ep / "closure/terminal-code/lock.json")
    records = b["team_budget"]["model"]["records"]
    tests, transitions = [], []
    raw_files = iter(sorted((ep / "public-test-rpc").glob("*/response.json")))
    for n, o in enumerate(b["outcomes"], 1):
        d = o.get("decision") or {}
        actor = o["worker_id"]
        action = d.get("action")
        v = (o.get("response") or {}).get("result") or {}
        if not v or action not in {
            "handoff_patch",
            "org_review_patch",
            "submit_integration",
            "run_tests",
            "run_patch_review_tests",
        }:
            continue
        paid = records.get(d.get("model_call_id"), {})
        if paid.get("member") != actor or paid.get("status") != "settled":
            raise ValueError("Action is not bound to a genuine worker call")
        if action in {"run_tests", "run_patch_review_tests"} and v.get("executed"):
            f = next(raw_files)
            raw = read(f)
            ex = raw["execution"]
            txt = raw["groups"]["public_repository_tests"]["output"]
            assert (sha256(txt.encode()).hexdigest(), v["versioned_test"]["tree_hash"], actor) == (
                ex["stdout_sha256"],
                ex["input_tree_sha256"],
                ex["actor_id"],
            )
            counts = (
                (raw.get("baseline_comparison") or {})
                .get("test_file_control", {})
                .get("counts", {})
            )
            errors = [
                s.strip()[:200]
                for s in txt.splitlines()
                if re.match(r"^E +|^(?:AssertionError|NameError|TypeError|DeprecationWarning):", s)
            ]
            tests.append(
                dict(
                    step=n,
                    actor=actor,
                    kind=action,
                    tree=ex["input_tree_sha256"],
                    source=ex["source_reference"],
                    selection=ex["public_test_selection"],
                    passed=raw["passed"],
                    counts=ex["counts"],
                    comparison=counts,
                    output_sha256=ex["stdout_sha256"],
                    last_errors=errors[-3:],
                    source_file=str(f.relative_to(ROOT)),
                )
            )
        elif action in {"handoff_patch", "org_review_patch", "submit_integration"}:
            transitions.append(
                dict(
                    step=n,
                    actor=actor,
                    action=action,
                    receipt={
                        k: v[k]
                        for k in (
                            "patch_id",
                            "recipient",
                            "decision",
                            "review_id",
                            "identity",
                            "delivery_id",
                            "source_reference",
                            "files_sha256",
                            "entry_metadata_sha256",
                            "test_sequence",
                        )
                        if k in v
                    },
                )
            )
    if next(raw_files, None) is not None:
        raise ValueError("Unmatched test receipt")
    verdict = "unmet"
    if task.startswith("scikit-learn"):
        chain = [(x["actor"], x["action"]) for x in transitions]
        expected = [
            ("member_001", "handoff_patch"),
            ("member_002", "org_review_patch"),
            ("member_001", "submit_integration"),
        ]
        if chain == expected:
            a, b_, c = (x["receipt"] for x in transitions)
            identity = b_["identity"]
            matched = (
                a["recipient"] == "member_002"
                and a["patch_id"] == b_["patch_id"] == "patch-2"
                and b_["decision"] == "accept"
                and bool(c["delivery_id"])
                and spec["tree"] == locked["tree_sha256"]
                and all(
                    identity[k] == c[k] == locked[k]
                    for k in ("files_sha256", "entry_metadata_sha256")
                )
                and any(
                    t["kind"] == "run_patch_review_tests"
                    and t["actor"] == "member_002"
                    and t["passed"]
                    and t["tree"] == spec["tree"]
                    and transitions[0]["step"] < t["step"] < transitions[1]["step"]
                    for t in tests
                )
            )
            verdict = "met" if matched else "unmet"
    else:
        plausible = [
            t
            for t in tests
            if t["passed"]
            and t["actor"] == "member_001"
            and (not task.startswith("pylint") or t["comparison"].get("failure_to_pass", 0))
        ]
        if plausible:
            verdict = "needs_assertion_and_lineage_review"
    return dict(
        task=task,
        verdict=verdict,
        source_tree=start["tree"],
        final_tree=locked["tree_sha256"],
        final_source=locked["source_reference"],
        cutoff=start["cut"],
        termination=run["termination"],
        usage=run["usage"],
        tests=tests,
        transitions=transitions,
        action_counts=dict(
            Counter((o.get("decision") or {}).get("action", "none") for o in b["outcomes"])
        ),
        raw_boundary=str((ep / "boundary.json").relative_to(ROOT)),
        execution_integrity_failure=b["execution_integrity_failure"],
    )


if __name__ == "__main__":
    plan = read(PLAN)
    rows = [evaluate(t, s) for t, s in plan["cases"].items()]
    totals = {
        k: sum(r["usage"]["settled"][k] for r in rows) for k in ("calls", "tokens", "nanoyuan")
    }
    save(
        ART / "gate-results.json",
        dict(
            plan_sha256=sha256(PLAN.read_bytes()).hexdigest(),
            rows=rows,
            totals=totals,
            passed=all(r["verdict"] == "met" for r in rows),
            v275_worker_admission=all(r["verdict"] == "met" for r in rows),
            prior_official_scores_modified=False,
            evaluation="Three diagnostic objectives, not a SWE-bench success rate.",
        ),
    )
