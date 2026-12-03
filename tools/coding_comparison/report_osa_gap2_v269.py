"""Reconcile the two new scored trajectories and, separately, replay the frozen public probes."""

from collections import Counter
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import report_osa_gap3_v268 as previous_report
from probe_osa_gap2_v268 import probe
from run_osa_gap2_v269 import ART, ARM, GEN, PROTOCOL, ROOT, base, prior
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_public_test_history import failure_details, root_pytest_nodes


def report(row):
    if row["generation"] != "closed":
        return {"task": row["task"], "status": row["generation"], "error": row["error"]}
    evidence = clone_function(
        previous_report.evidence, {**vars(previous_report), "GEN": GEN, "ARM": ARM}
    )(row)
    ep = ROOT / row["episode"]
    world = base.read(ep / "prepared/world/control/state.json")
    ctl = world["projects"]["SOFTWARE27"]["software"]["membership_v247"]["contract_v262"]
    decisions = {
        base.read(f)["decision_key"]: int(f.parent.name)
        for f in (ep / "decisions").glob("*/state.json")
    }
    seen = {}
    for response in (ep / "osa-api").glob("*/response.json"):
        req = base.read(response.with_name("request.json"))["payload"]
        key, phase = req["request_id"].rsplit(":", 2)[-2:]
        if phase != "draft":
            continue
        packet = json.loads(req["wire"]["messages"][-1]["content"])["project"]
        findings = packet.get("peer_findings") or {}
        seen[decisions[key]] = dict(
            open_finding_refs=[
                f["sequence"] for k in ("open", "earlier_open") for f in findings.get(k, [])
            ],
            closed_finding_refs=[f["sequence"] for f in findings.get("recent_dispositions", [])],
            baseline_comparisons=[
                (c["baseline_test"], c["candidate_test"])
                for c in packet.get("same_selection_checks", [])
            ],
            failure_comparison=(packet.get("test_outcome_comparison") or {}).get(
                "error_comparison"
            ),
        )
    outcomes = base.read(ep / "boundary.json")["outcomes"]
    public_runs, submissions = [], []
    for step, outcome in enumerate(outcomes, 1):
        action = (outcome.get("decision") or {}).get("action")
        reply = outcome.get("response") or {}
        result = reply.get("result") or {}
        if action == "submit_integration":
            submissions.append(
                dict(
                    step=step,
                    delivery=result.get("delivery_id"),
                    submitted=result.get("submitted"),
                    next_actions=result.get("next_actions"),
                    error=(reply.get("error") or {}).get("message"),
                )
            )
        ref = (result.get("report_event") or {}).get("sequence")
        if ref and action in ("run_tests", "run_patch_review_tests"):
            event = world["software_events"][ref - 1]
            details = failure_details(event, root_pytest_nodes(event))
            public_runs.append(
                dict(
                    step=step,
                    actor=outcome["worker_id"],
                    selection=event.get("public_test_selection"),
                    version=event.get("source_reference"),
                    counts=event["public_execution"]["execution"]["counts"],
                    named_failure_kinds=dict(Counter(v["exception"] for v in details.values())),
                    examples=list(dict.fromkeys(v["detail"] for v in details.values()))[:5],
                )
            )
    reviews = [
        {"step": i, "action": (o.get("decision") or {}).get("action")}
        for i, o in enumerate(outcomes, 1)
        if o["worker_id"] == "member_002"
        and (o.get("response") or {}).get("ok")
        and (o.get("decision") or {}).get("action")
        in (
            "open_patch_review",
            "run_patch_review_tests",
            "record_public_check",
            "fix_patch",
            "handoff_patch",
        )
    ]
    official_diagnostics = {}
    if row.get("official_code", {}).get("path"):
        log = (ROOT / row["official_code"]["path"]).with_name("test_output.txt")
        if log.is_file():
            errors = Counter(m[1].strip()[:240] for m in re.finditer(
                r"^(?:E\s+)?([\w.]+(?:Error|Exception):[^\n]+)$", log.read_text(errors="replace"), re.M))
            official_diagnostics = dict(path=str(log.relative_to(ROOT)), sha256=base.digest(log),
                                        printed_errors=errors.most_common(5))
    return dict(
        task=row["task"],
        code=row["endpoints"]["code"]["resolved"],
        delivery=row["endpoints"]["delivery"]["resolved"],
        submitted=row["endpoints"]["delivery"]["tree"] is not None,
        termination=row["termination"],
        roles=evidence["members"],
        policy_outcomes=evidence["policy_outcomes"],
        initial_choices=dict(Counter(d["initial_choice"] for d in evidence["policy_paths"])),
        policy_paths=evidence["policy_paths"],
        scope_requests=evidence["scope_requests"],
        granted_file_scopes=evidence["granted_file_scopes"],
        work_products=evidence["work_products"],
        keep_advice_issued=evidence["keep_advice_issued"],
        keep_advice_presented=evidence["keep_advice_presented"],
        addressed_messages=evidence["addressed_messages"],
        full_text_presented=evidence["full_text_presented"],
        peer_review_actions=reviews,
        public_test_runs=public_runs,
        submission_attempts=submissions,
        official_diagnostics=official_diagnostics,
        finding_status=dict(Counter(r["status"] for r in ctl.get("peer_findings", {}).values())),
        findings=list(ctl.get("peer_findings", {}).values()),
        evidence_in_strategy_requests=dict(sorted(seen.items())),
        remaining_tokens=evidence["remaining_tokens"],
        original_sources=evidence["source_files"],
    )


def behavior_probes(rows):
    specs = {r["instance_id"]: r for r in base.read(PROTOCOL)["rows"]}
    old = {r["task"]: r for r in base.read(prior.ART / "results.json")["rows"]}
    controls = {
        r["task"]: r for r in base.read(prior.ART / "failure-behavior-probes.json")["results"]
    }
    out = []
    for row in rows:
        if row["generation"] != "closed" or row["endpoints"]["code"].get("resolved") is None:
            continue
        task = row["task"]
        template = ROOT / old[task]["episode"] / "public-test-rpc/test-0001/request.json"
        with TemporaryDirectory(dir=GEN / "scratch") as tmp:
            result = probe(row, specs[task], Path(tmp), locked_label="osa_v269", template=template)
        prior_result = controls[task]
        if any(
            result[k] != prior_result[k]
            for k in ("probe_sha256", "selection", "baseline_commit", "image")
        ):
            raise ValueError("Diagnostic changed from the v268 controls")
        out.append(result)
    base.save(
        ART / "public-behavior.json",
        dict(
            model_calls=0,
            official_scores_changed=0,
            results=out,
            historical_controls_sha256=base.digest(prior.ART / "failure-behavior-probes.json"),
        ),
    )


if __name__ == "__main__":
    rows = base.read(ART / "results.json")["rows"]
    if sys.argv[1:] == ["probe"]:
        behavior_probes(rows)
    elif sys.argv[1:] == []:
        base.save(
            ART / "mechanisms.json",
            dict(
                rows=[report(r) for r in rows],
                source_results_sha256=base.digest(ART / "results.json"),
            ),
        )
    else:
        raise ValueError("Expected no argument or probe")
