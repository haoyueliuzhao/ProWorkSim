"""Audit the member's actual test, then exercise normal closeout on a disposable copy of its final world."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from audit_osa_closeout_v271 import frozen_world, probe_action
from close_organization_admission_v273_2 import bundle, changes
from initial_budget_v266 import usage
from proworksim.software_public_regressions import is_test_module
from proworksim.storage import Store
from verify_public_repair_probe import ART, PRIOR, TASK
import report_public_repair as report
import design_public_repair_check as first_design
import design_public_repair_check_r2 as second_design


def authored_witness(folder):
    live = read(folder / "live.json")
    ep = ROOT / live["episode"]
    final = read(folder / "actual-window.json")
    plan = read(folder / "protocol.json")
    proof, actor = final["proof"], final["actor"]
    if final["at"] != plan["opportunity_limit"] or proof["status"] != "demonstrated":
        raise ValueError("The recorded final verification window did not qualify")
    initial = plan["case"]
    start = bundle(ROOT / initial["episode"], initial["source"], initial["tree"])
    end = bundle(ep, final["source"], final["tree"])
    delta = changes(start, end)
    if not delta or not all(is_test_module(f) for f in delta):
        raise ValueError("Product code changed during the member's test design")
    (target,) = proof["target_witnesses"]
    (positive,) = proof["positive_controls"]
    module = target.partition("::")[0]
    if positive.partition("::")[0] != module:
        raise ValueError("Expected a pair in the member's selected file")
    code = end["files"][module]
    writes = []
    for path in sorted((ep / "api").glob("*/response.json")):
        cap = read(path.with_name("request.json"))
        if cap["payload"]["member_id"] != actor:
            continue
        for tool in read(path)["choices"][0]["message"].get("tool_calls") or []:
            fn = tool["function"]
            if fn["name"] not in ("create_file", "write_file"):
                continue
            args = json.loads(fn["arguments"])
            if args.get("path") == module and args.get("text") == code:
                writes.append(
                    dict(
                        tool=fn["name"],
                        physical=cap["physical_id"],
                        response=rel(path),
                        sha256=digest(path),
                        tool_id=tool["id"],
                    )
                )
    if len(writes) != 1:
        raise ValueError("Could not bind the exact test source to one paid worker response")
    sequence = []
    for path in sorted((ep / "public-test-rpc").glob("*/response.json")):
        pair = read(path)
        req = read(path.with_name("request.json"))
        c = pair["baseline_comparison"]["test_file_control"]
        original = read(
            ep / "actor/baseline-comparisons" / c["comparison_id"] / "observations.json"
        )
        if (
            original["stdout"] != c["baseline_stdout"]
            or req["actor_id"] != actor
            or pair["execution"]["hidden_evaluator"]
            or not pair["execution"]["command_executed"]
        ):
            raise ValueError("Unbound or incomplete public test comparison")
        sequence.append(
            dict(
                version=req["source_reference"]["version_id"],
                tree=req["tree_sha256"],
                request=rel(path),
                receipt_sha256=digest(path),
                cases=c["repair_verification"]["cases"],
                original_target_failure=original["errors"].get(target),
            )
        )
    if sequence[-1]["tree"] != proof["tree"] or not sequence[-1]["original_target_failure"]:
        raise ValueError("The final failing assertion and the verified tree must agree")
    data = dict(
        task=TASK,
        actor=actor,
        at=final["at"],
        source=final["source"],
        tree=final["tree"],
        changed_paths=delta,
        product_unchanged=True,
        authoring=writes[0],
        filename=module,
        source_text=code,
        target=target,
        positive=positive,
        sequence=sequence,
        natural_submission=final["terminal"] == "DELIVERED",
        natural_terminal=final["terminal"],
        window_end=live["status"],
    )
    save(folder / "witness.json", data)
    return ep, plan["case"]["row"], data


def copied_closeout(ep, row, witness):
    """Read the original world and run only the three outstanding delivery actions on its private copy."""
    state = ep / "prepared/world/control/state.json"
    starting_hash = digest(state)
    with TemporaryDirectory(prefix="pws-public-verification-") as tmp:
        w = frozen_world(ep, row)
        copy = Path(tmp) / "world"
        shutil.copytree(w.store.root, copy)
        w.store = Store(copy)
        w.state = w.store.load()
        actor = witness["actor"]
        source = w.org_current_identity(actor)
        proof = w.repair_verification(actor, source)
        if (
            proof["status"] != "demonstrated"
            or proof["tree"] != witness["tree"]
            or source["source_reference"] != witness["source"]
            or w.protocol()["terminal"]
        ):
            raise ValueError(
                "Closeout needs the exact unfinished world containing the member's witness"
            )
        package = w.dynamic()["active_work"][actor]
        fixed = probe_action(
            w, actor, "fix_patch", dict(task_ids=[package], message="Pin this verified source."), 1
        )
        steps = [fixed]
        if fixed.get("patch_id"):
            steps.append(
                probe_action(
                    w, actor, "complete_work", dict(task_id=package, patch_id=fixed["patch_id"]), 2
                )
            )
            steps.append(
                probe_action(
                    w,
                    actor,
                    "submit_integration",
                    dict(message="Deliver the version verified publicly."),
                    3,
                )
            )
        last = w.final_validation(actor)
        accepted = bool(
            steps[-1].get("delivery_id")
            and last["stage"] == "SUBMITTED"
            and last["tree_hash"] == witness["tree"]
            and last["source_reference"] == witness["source"]
        )
    if digest(state) != starting_hash:
        raise ValueError("Archived state changed during the isolated check")
    return dict(
        accepted=accepted,
        steps=steps,
        tree=last["tree_hash"],
        archived_state_sha256=starting_hash,
        scripted=True,
        new_model_calls=0,
        additional_tests=0,
        original_window_unchanged=True,
    )


def main():
    member, window = ART / "member-test-authoring", ART / "assigned-test-window"
    for f in (member, window):
        report.run(f)
    ep, spec, witness = authored_witness(window)
    copy = copied_closeout(ep, spec, witness)
    save(window / "copy-closeout.json", copy)
    cash = account()
    original = read(ART / "qualification-protocol.json")["account"]
    physical = {
        folder.name: read(folder / "live.json")["arm"]
        for folder in (ART, ART / "activity-revision", member, window)
    }
    physical.update(first_design=first_design.LANE, revised_design=second_design.LANE)
    amounts = {
        k: usage(TASK, v, path=ROOT / cash["ledger"])["settled"] for k, v in physical.items()
    }
    total = {k: sum(x[k] for x in amounts.values()) for k in ("tokens", "calls", "nanoyuan")}
    if cash["paid"] - original["paid"] != total["nanoyuan"] or cash["pending"]:
        raise ValueError("Stage costs do not reconcile with the physical account")
    prior = read(PRIOR / "engineering/admission-review.json")["cases"]
    result = dict(
        task=TASK,
        prior_cases=prior,
        current_task_witness=True,
        prior_unaffected_cases={t: v for t, v in prior.items() if t != TASK},
        final_attempt=dict(
            witness=rel(window / "witness.json"),
            natural_submission=witness["natural_submission"],
            copied_source_submitted=copy["accepted"],
            closeout=rel(window / "copy-closeout.json"),
            actor_removed=read(ep / "actor/cleanup.json")["owned_actor_removed"],
        ),
        actual_amounts=amounts,
        actual_total=total,
        remaining_nanoyuan=cash["remaining"],
        protected_nanoyuan=read(PRIOR / "protocol.json")["protected_nanoyuan"],
        pending_nanoyuan=cash["pending"],
        official_score=None,
        new_formal_episodes=0,
    )
    save(ART / "final-audit.json", result)


if __name__ == "__main__":
    main()
