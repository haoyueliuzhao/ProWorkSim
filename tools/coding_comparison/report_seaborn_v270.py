"""Measure the live v270 mechanisms, then check its locked candidate with the frozen public probe."""

from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from collections import Counter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import report_osa_gap2_v269 as historical
from audit_gap3_trajectories_v267 import transactions
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_context_builder_v230 import object_text
from probe_osa_gap2_v268 import probe
from run_seaborn_v270 import ART, GEN, ARM, PROTOCOL, ROOT, base, prior


def measure(row):
    summary = clone_function(
        historical.report, {**vars(historical), "ART": ART, "GEN": GEN, "ARM": ARM}
    )(row)
    if row["generation"] != "closed":
        return summary
    ep = ROOT / row["episode"]
    outcomes = base.read(ep / "boundary.json")["outcomes"]
    _, workers, strategies, charges, calls = transactions(ep, outcomes)
    assert sum(c.total() for c in charges.values()) == row["usage"]["usage"]["total_tokens"]
    exposure = {}
    for meta in (ep / "telemetry/worker").glob("*/manifest.json"):
        m = base.read(meta)
        if not m.get("request_id") or not m.get("snapshots"):
            continue
        step = int(m["opportunity"].rsplit("-", 1)[-1])
        wire = workers[step]["wire"]
        visible = object_text(wire["messages"][m["snapshots"][-1]["index"]]["content"]) or {}
        for key in ("final_candidate_test_failures", "own_workspace_test_failures"):
            if key in visible:
                exposure.setdefault(m["actor"], []).append(
                    dict(
                        step=step,
                        view=key,
                        counts=visible[key]["counts"],
                        open_count=visible[key]["open_count"],
                        groups=[
                            {
                                k: v.get(k)
                                for k in ("exception", "project_site", "classification", "count")
                            }
                            for v in visible[key]["groups"]
                        ],
                    )
                )
    tests = []
    for f in sorted((ep / "public-test-rpc").glob("*/response.json")):
        result = base.read(f)
        ex = result["execution"]
        comp = result.get("baseline_comparison", {})
        tests.append(
            dict(
                call=f.parent.name,
                actor=ex["actor_id"],
                tree=ex["input_tree_sha256"],
                source=ex["source_reference"],
                counts=ex["counts"],
                selection=ex["public_test_selection"],
                reference_status=comp.get("status"),
                classifications=dict(Counter(comp.get("failures", {}).values())),
                reference_source=comp.get("source"),
                comparison_id=comp.get("comparison_id"),
                receipt_sha256=base.digest(f),
            )
        )
    flows = []
    for n, frames in sorted(strategies.items()):
        folder = ep / "decisions" / f"{n:04d}"
        trace = base.read(folder / "assessment.json")
        decision = base.read(folder / "decision.json")
        state = base.read(folder / "state.json")["project_graph"]
        actual = frames["draft"]["wire"]["messages"][-1]["content"]
        project = json.loads(actual)["project"]
        flows.append(
            dict(
                step=n,
                reason=(state.get("trigger") or {}).get("reason"),
                trigger=(state.get("trigger") or {}).get("type"),
                initial=decision["initial_choice"],
                outcome=decision["status"],
                phase_usage=[
                    (s["phase"], s["usage"]["total_tokens"])
                    for s in base.read(folder / "phase-usage.json")
                ],
                dispositions=[
                    (s["phase"], (s.get("reply") or {}).get("verdict"), s.get("error"))
                    for s in trace
                ],
                groups_in_physical_request=(
                    project.get("candidate_validation", {}).get("public_failure_summary") or {}
                ).get("counts", {}),
                fallback=decision["fallback_stage"],
                unresolved=decision.get("fallback_findings"),
            )
        )
    clean = []
    for attempt in sorted((ep / "actor/baseline-comparisons").glob("*/attempt.json")):
        folder = attempt.parent
        cleanup = folder / "actor/cleanup.json"
        evidence = folder / "observations.json"
        clean.append(
            dict(
                comparison=folder.name,
                request=base.read(attempt),
                complete=evidence.exists(),
                reference_sha256=base.digest(evidence) if evidence.exists() else None,
                actor_removed=cleanup.exists() and base.read(cleanup)["owned_actor_removed"],
            )
        )
    rejects = []
    for n, o in enumerate(outcomes, 1):
        response = o.get("response") or {}
        rejection = (response.get("error") or {}).get("rejection") or {}
        if rejection.get("code") in {
            "open_public_failures",
            "regression_requires_evidence",
            "invalid_failure_disposition",
        }:
            rejects.append(
                dict(
                    step=n,
                    code=rejection["code"],
                    actor=o["worker_id"],
                    tool=o["decision"]["action"],
                )
            )
    summary.update(
        physical_calls=dict(calls),
        worker_exposures=exposure,
        test_receipts=tests,
        real_decisions=flows,
        reference_controls=clean,
        public_failure_guard_actions=rejects,
    )
    return summary


def behavior(row):
    spec = base.read(PROTOCOL)["rows"][0]
    old = next(r for r in base.read(prior.ART / "results.json")["rows"] if r["task"] == row["task"])
    control = next(
        r
        for r in base.read(prior.ART / "public-behavior.json")["results"]
        if r["task"] == row["task"]
    )
    with TemporaryDirectory(dir=GEN / "scratch", prefix="locked-probe-") as tmp:
        result = probe(
            row,
            spec,
            Path(tmp),
            locked_label="osa_v270",
            template=ROOT / old["episode"] / "public-test-rpc/test-0001/request.json",
        )
    if any(
        result[k] != control[k] for k in ("probe_sha256", "baseline_commit", "image", "selection")
    ):
        raise ValueError("The post-run probe lost its v269 binding")
    return dict(
        model_calls=0,
        official_scores_changed=0,
        results=[result],
        previous_control_sha256=base.digest(prior.ART / "public-behavior.json"),
    )


if __name__ == "__main__":
    (row,) = base.read(ART / "results.json")["rows"]
    if sys.argv[1:] == ["probe"]:
        base.save(ART / "public-behavior.json", behavior(row))
    elif not sys.argv[1:]:
        base.save(
            ART / "mechanisms.json",
            dict(rows=[measure(row)], source=base.digest(ART / "results.json")),
        )
    else:
        raise ValueError("Expected probe or no arguments")
