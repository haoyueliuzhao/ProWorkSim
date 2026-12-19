"""Re-evaluate dynamic teams from the original repositories with the locked v330r2 starts."""

from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure, main
from run_local_v326 import fixed

VERSION = "v331"
ROOT = Path(__file__).resolve().parents[2]
PRIOR = ROOT / "runs/local-v330r2/generation"


def locked(run, iid):
    path = PRIOR / "openings/Q" / iid / "seed.json"
    seed = run.old.read(path)
    if seed != run.old.read(PRIOR / "Q-D" / iid / "opening.json"):
        raise ValueError("Not the v330r2 D opening")
    if seed["model"] != "Q" or seed["input_hash"] != run.old.identity(run.b.packet(run.ROWS[iid])):
        raise ValueError("Opening is for a different model or issue")
    if (
        sum(r["total_tokens"] for r in run.old.read(path.with_name("local-calls.json")))
        != seed["tokens"]
    ):
        raise ValueError("Opening debit mismatch")
    return path, seed


def plan(p, run, team, files):
    base = ROOT / "artifacts/local-v330r2/protocol.json"
    prior = run.old.read(base)
    for k in (
        "pilot",
        "rows",
        "models",
        "seed",
        "context",
        "max_input",
        "max_output",
        "temperature",
        "top_p",
        "team_tokens",
        "controls",
        "behavior_scope",
    ):
        if prior[k] != p[k]:
            raise ValueError("Unexpected panel change: " + k)
    p.update(
        stages=[["Q-D"]],
        routes={"Q-D": ["Q", "Q"]},
        reference=run.old.digest(base),
        design="Eight independent dynamic reruns from the original trees with locked v330r2 openings. No training or experience. Historical D comparison only.",
        sampling="Qwen BF16 thinking. Same seed and sampling as v330r2. Debit inherited opening tokens once per team. No resampling.",
        primary="Official code and correct delivery. Review fourth-member access, ownership continuity, incomplete OSA decisions, tests, merges, signing and total cost.",
        inherited={
            iid: dict(sha256=run.old.digest(path), tokens=seed["tokens"])
            for iid in run.TASKS
            for path, seed in [locked(run, iid)]
        },
        managed_interface=team.coding.VERSION,
        mid_length_retry_max_tokens=team.policy.retry_tokens("organization_repair", "length"),
        grading="independent-checkout-v1",
        single_agent=None,
        project_delivery="Q-D",
        graders=2,
    )
    p["thinking"]["roles"] = ["worker", "condenser", "osa"]
    controls = ROOT / "artifacts" / team.coding.VERSION
    assert run.old.read(controls / "dynamic-mid-join.json")["close"] == 4
    files += [
        controls / x for x in ("dynamic-mid-join.json", "dynamic-sdk-Q.json", "four-sdk-Q.json")
    ]
    files += [
        Path(__file__),
        Path(__file__).with_name("verified_test_integrity.py"),
        ROOT / "tools/run_dynamic_panel_v248.py",
        ROOT / "tools/run_managed_coding.py",
    ]
    files += [
        ROOT / "src/proworksim" / ("software_" + name + ".py")
        for name in (
            "adaptive_team_v309",
            "coding_surface",
            "coding_router",
            "product_flow",
            "organization_fit_v310",
            "organization_context_v313",
            "organization_patch_v262",
            "adaptive_opening",
            "team_value_v311",
            "team_v324",
            "coding_policy",
            "decision_fields_v315_2",
            "factorial_v309",
            "live_fit_v310",
            "team_v325",
            "team_v328_3",
            "work_scope",
            "worker_feedback",
            "benchmark_test_reset_v099",
        )
    ]
    if p["version"] in {"osa-local-v333", "osa-local-v333r1"}:
        p.update(
            reference=run.old.digest(ROOT / "artifacts/local-v331/protocol.json"),
            design="Eight Q-D episodes from original trees. Same frozen v330r2 openings as v331. Coding surface r4, no training, remote inference or experience.",
            primary="Official code and signed delivery, adoption of exact publications, repeated integration, blocked edits, actual team and worker tokens, technical failures. Compare with v331 descriptively.",
        )
        files.extend(Path(__file__).with_name(x + ".py") for x in (
            "run_local_v333", "run_local_v323", "peer_trial_v326", "queue_local_v326",
            "monitor_local_v324", "check_thinking_v326", "report_local_v318",
        ))
        files.extend(controls / x for x in ("pair-audit.json", "dependency-audit.json", "transfer-handover.json"))
    if p["version"] == "osa-local-v333r1":
        if sys.argv[1] not in ("freeze", "verify"):
            p["physical_slots"] = run.old.read(ROOT / "runs/local-v333r1/replica-map.json")
        control = run.ART / "transport-check.json"
        audit = run.old.read(control)
        if [r["task"] for r in audit["worker_replays"]] != list(run.TASKS) or audit["task_inference_calls"]:
            raise ValueError("Unverified recovery panel")
        p["recovery"] = "v333r1 pre-dispatch authorization fix. No original model call, no resampling."
        files.extend([control,Path(__file__).with_name("run_local_v333r1.py"),
                      Path(__file__).with_name("check_transport_v333.py")])
    if p["version"] == "osa-local-v333r3":
        assert team.coding.VERSION == "coding-surface-r5"
        p.update(
            reference=run.old.digest(ROOT / "artifacts/local-v333r2/outcomes/comparison.json"),
            design="Eight independent Q-D runs with r5 from original repositories, retaining the v330r2 openings used in v333. No training, experience or remote inference.",
            primary="Official code and correct delivery. Examine recovery, publication, conflict handling and exact adoption. No automatic retry.",
            focus=["django__django-11179", "pydata__xarray-7233", "scikit-learn__scikit-learn-25232"],
        )
        if sys.argv[1] not in ("freeze", "verify"):
            p["physical_slots"] = run.old.read(ROOT / "runs/local-v333r3/replica-map.json")
        for action in ("restore", "resolve", "undo", "release"):
            check = controls / f"{action}-checks.json"
            assert run.old.read(check)["terminal"] == "DELIVERED"
            files.append(check)
        files.extend(controls / x for x in ("historical.json", "transfer-handover.json"))
        files.extend(Path(__file__).with_name(x + ".py") for x in (
            "run_local_v333r3", "run_local_v323", "peer_trial_v326", "queue_local_v326",
            "monitor_local_v324", "check_thinking_v326", "report_local_v318",
        ))
        files.extend(ROOT / "src/proworksim" / f"software_{x}.py" for x in (
            "candidate_history", "project_relations_v217", "project_relations_v223_1",
        ))
    if p["version"] == "osa-local-v333r4":
        assert team.coding.VERSION=="coding-surface-r6"
        p.update(
            reference=run.old.digest(ROOT / "artifacts/local-v333r3/outcomes/summary.json"),
            design="Eight Q-D episodes from the original repositories. Same frozen v330r2 starts as r5. Local inference only, no experience or training.",
            primary="Official final code and correct delivery on all eight. Inspect product edits after the first failed counted test, publication checks, rework turns, test-only changes, rollback and cost. No automatic rerun.",
            focus=["django__django-11179", "pydata__xarray-7233", "scikit-learn__scikit-learn-25232"],
        )
        if sys.argv[1] not in ("freeze","verify"):
            p["physical_slots"] = run.old.read(ROOT / "runs/local-v333r4/replica-map.json")
        for action in ("restore","resolve","undo","release","review","rollback","structure","repair","negative"):
            check=controls / f"{action}-checks.json"
            assert run.old.read(check)["terminal"]=="DELIVERED"
            files.append(check)
        files.extend(controls / x for x in ("historical.json","transfer-handover.json","regression-replay.json"))
        files.extend(Path(__file__).with_name(x + ".py") for x in (
            "run_local_v333r4","run_local_v323","peer_trial_v326","queue_local_v326",
            "monitor_local_v324","check_thinking_v326","report_local_v318","check_repair_cycle",
        ))
        files.extend(ROOT / "src/proworksim" / f"software_{x}.py" for x in (
            "candidate_history","project_relations_v217","project_relations_v223_1",
            "repair_cycle","evidence_v262","assignment_contract","assignment_policy",
            "coding_router","coding_surface","coding_catalog","coding_world",
        ))
    if p["version"] == "osa-local-v333r5":
        assert team.VERSION == team.coding.VERSION == "coding-surface-r7"
        p.update(
            reference=run.old.digest(ROOT / "artifacts/local-v333r3/outcomes/summary.json"),
            design="Eight new Q-D episodes, original trees and v330r2 openings. Local Qwen only. No training, prior traces, experience or external model. r6 was stopped and is not a complete baseline.",
            primary="Official code and correct delivery out of eight. Track the first rejection, bounded correction, product change, exact recheck and final publication per assignment. No automatic rerun.",
            focus=["django__django-11179", "pydata__xarray-7233", "scikit-learn__scikit-learn-25232"],
        )
        if sys.argv[1] not in ("freeze", "verify"):
            p["physical_slots"] = run.old.read(ROOT / "runs/local-v333r5/replica-map.json")
        assert run.old.read(controls / "correction.json")["order"]["stage"]=="original_failures_rechecked"
        assert run.old.read(controls / "transfer-handover.json")["terminal"]=="DELIVERED"
        files.extend(controls / x for x in ("correction.json","four-rejections.json","transfer-handover.json"))
        files.extend(Path(__file__).with_name(x + ".py") for x in (
            "run_local_v333r5","check_panel_v333r5","check_repair_order","replay_repair_order",
        ))
        files.extend(ROOT / "src/proworksim" / f"software_{x}.py" for x in (
            "team_v329","candidate_history","project_relations_v217","project_relations_v223_1",
            "repair_cycle","evidence_v262","assignment_contract","assignment_policy",
            "coding_router","coding_surface","coding_catalog","coding_world","repair_order","repair_tools",
        ))
    for path in files:
        p["sources"][path.name] = run.old.digest(path)
    return p


def launch(version):
    os.umask(0o077)
    if sys.argv[1] in ("freeze", "verify"):
        run = configure(version)
        path = run.ART / "preregistration.json"
        frozen = fixed(run)
        if sys.argv[1] == "freeze":
            run.ART.mkdir(exist_ok=True)
            run.old.freeze_file(path, frozen)
        elif run.old.read(path) != frozen:
            raise ValueError("Prespecified source or panel drift")
    else:
        main(version)


if __name__ == "__main__":
    launch(VERSION)
