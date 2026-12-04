"""Pass the independently model-authored check through native edit, test, fix, completion and submit."""

from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, read, rel, save
import qualify_public_call_activity as trial
import design_public_repair_check_r2 as design
from verify_public_repair_probe import PATH
from close_organization_admission_v273_2 import bundle
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_evidence_v262 import configure_risks
from proworksim.tool_outcomes import ToolRejection
import qualify_adaptation_helpers as archive
import run_managed_coding as managed


def run():
    dest = trial.ART / "controlled-closeout.json"
    if dest.exists():
        return
    spec = trial.design()["case"]
    src = ROOT / spec["episode"]
    data = read(design.ART / "results.json")
    if not data["met"]:
        raise ValueError("No model-supplied, independently validated public check")
    stage = "design" if data["observations"][0]["met"] else "repair"
    code = read(design.ART / (stage + "-proposal.json"))["source"]
    root = trial.GEN / "scripted-positive-control"
    actor = managed.ComparedActor(spec["row"], root / "actor")
    actions = []
    result = dict(
        steps=actions,
        passed=False,
        new_model_calls=0,
        source=rel(design.ART / (stage + "-proposal.json")),
        scope="Private independent controller control. Only test code came from the model; the following actions were explicitly scripted. It cannot replace the native team outcome.",
    )
    try:
        actor.start()
        M = managed.runtime.first.M
        dl = M.DispatchDeadline(soft_seconds=240, hard_seconds=300)
        actor.bind_deadline(dl)
        prepared = managed.runtime.prepare_case(
            root / "actor/source-manifest.json",
            root / "prepared",
            organization_id="FREE2",
            public_test_callback=actor.test,
            deadline=dl,
            public_test_entry=actor.entry,
        )
        M.natural.attach(prepared, [r["id"] for r in spec["row"]["requirements"]], condition="G")
        w = managed.workflow.install(
            prepared, SimpleNamespace(observation=SimpleNamespace(log=SimpleNamespace()))
        )
        clone = clone_function(
            archive.gate.prior.old.clone_business_world,
            {**vars(archive.gate.prior.old), "GEN": root},
        )
        clone(w, SimpleNamespace(sync_members=lambda: None), spec)
        configure_risks(w, spec["row"])
        w.scheduled_member = "member_001"
        w.require_scheduled_actions = True

        def step(tool, **args):
            w._operation_context = {
                "operation_id": "public-repair-sdk-control-" + str(len(actions) + 1)
            }
            try:
                v = w._tool_project_action("member_001", managed.workflow.PROJECT, tool, args)
            except ToolRejection as exc:
                actions.append(dict(tool=tool, accepted=False, reason=exc.rejection["code"]))
                return {}
            actions.append(
                dict(
                    tool=tool,
                    accepted=True,
                    **{
                        k: v[k]
                        for k in ("patch_id", "submitted", "delivery_id", "executed")
                        if k in v
                    },
                )
            )
            return v

        step("submit_integration", message="Control before supplying distinguishing evidence.")
        if actions[-1].get("reason") != "repair_verification_open":
            raise ValueError("Unproven closeout was accepted")
        if w.dynamic()["active_work"].get("member_001") != "work_root":
            step("begin_work", task_id="work_root")
        original = bundle(src, spec["source"], spec["tree"])["files"][PATH]
        suffix = original[-330:]
        assert original.count(suffix) == 1
        step("replace_file", path=PATH, old=suffix, new=suffix + "\n\n" + code + "\n")
        test = step(
            "run_tests",
            selection=dict(kind="pytest", targets=[PATH], keyword=" or ".join(design.NAMES)),
        )
        proof = test.get("repair_verification") or {}
        if proof.get("status") != "demonstrated":
            raise ValueError("Authenticated comparison did not qualify")
        patch = step(
            "fix_patch",
            task_ids=["work_root"],
            message="Pin the observed public repair and its working control.",
        )
        if not patch.get("patch_id"):
            raise ValueError("No fixed patch")
        step("complete_work", task_id="work_root", patch_id=patch["patch_id"])
        sent = step(
            "submit_integration", message="Deliver the version with a distinguishing public check."
        )
        final = w.final_validation("member_001")
        result.update(
            passed=bool(sent.get("delivery_id"))
            and final["stage"] == "SUBMITTED"
            and sent["source_reference"] == final["source_reference"]
            and final["tree_hash"] == proof["tree"],
            delivery_id=sent.get("delivery_id"),
            tree=final["tree_hash"],
            validated_tree=proof["tree"],
            proof=proof,
            public_test_count=len(list((root / "public-test-rpc").glob("*/response.json"))),
        )
    except Exception as exc:
        result["error"] = type(exc).__name__ + ": " + str(exc)[:370]
    finally:
        actor.close()
        result["removed"] = read(root / "actor/cleanup.json")["owned_actor_removed"]
        save(dest, result)


if __name__ == "__main__":
    run()
