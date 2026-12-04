"""One prospective native repair-verification run, with separate auditing of each exercised case."""

import fcntl
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from initial_budget_v266 import Meter, usage
from proworksim import software_repair_verification as repair
from proworksim.software_fixed_organization_clone_v131 import clone_function
import adaptation_runtime as runtime
import qualify_adaptation_helpers as archive
import public_example_session as views
from trace_adaptation_admission import VersionTrail
from verify_public_repair_probe import ART, GEN, GOAL, PRIOR, TASK

LANE = "osa-verified-public-repair-v276-2"
PRIOR_PLAN = PRIOR / "engineering/helper-qualification-r2/protocol.json"
INTRO = (
    "This work has a public defect-reproduction obligation. A green suite verifies compatibility. To demonstrate this repair, "
    "exercise the public entry and setting in the issue with separate named checks for the reported input and a working control. "
    "Use the repository's real public invocation (in-process or its normal direct command) and its actual user configuration. "
    "If an operation is meant to stop, an unchanged output can hide real work: observe execution while preserving the real implementation. "
    "First establish that your target assertion fails on the original for the reported reason. The harness automatically runs the same checks on both products. "
    "Inspect repair_verification in your public test result before closing. Select your own observable, fixtures and tests."
)


def design():
    path = ART / "qualification-protocol.json"
    if path.exists():
        return read(path)
    case = read(PRIOR_PLAN)["cases"][TASK]
    if (
        not read(ART / "contract-control.json")["passed"]
        or not read(ART / "public-control.json")["passed"]
        or not read(ART / "observed-control.json")["passed"]
    ):
        raise ValueError("Paired public engineering control did not qualify")
    modified = dict(case, row=dict(case["row"], repair_verification=GOAL))
    files = [
        ROOT / "src/proworksim" / (f + ".py")
        for f in (
            "software_repair_verification",
            "software_assignment_contract",
            "software_assignment_policy",
            "software_work_notices",
            "software_evidence_v262",
            "software_osa_events_v264",
            "software_public_regressions",
        )
    ]
    files.extend(
        [
            ROOT / "tools/run_managed_coding.py",
            ROOT / "tools/coding_comparison/public_verification_session.py",
            ROOT / "tools/public_test_repair_inputs.py",
            Path(__file__),
            PRIOR_PLAN,
        ]
    )
    p = dict(
        arm=LANE,
        case=modified,
        team_tokens=3_000_000,
        command_seconds=90,
        account=account(),
        cash_ceiling=read(PRIOR / "protocol.json")["spending_ceiling"],
        entry_instruction=INTRO,
        inputs={rel(f): digest(f) for f in files},
        authorization="One new independent engineering attempt of a revised interface, from the very same open v17 data as the prior helper trial, retaining all earlier outcomes. No formal worker pilot or additional generation attempts.",
        criteria="Actual independent public runs of the exact chosen checks on original product and candidate. Target must reach the stated original public route at the reported input and fail on the behavioral assertion in the original but pass in the candidate. A distinct working-input control must reach the same public route and pass on both versions. Check the worker's actual assertion and public entry, final-version ledger, receipt presentation, and eventual same-content legal delivery separately. No grading material or researcher-authored test enters the episode.",
    )
    save(path, p)
    return p


def run():
    p = design()
    if any(digest(ROOT / f) != h for f, h in p["inputs"].items()):
        raise ValueError("Frozen sources changed")
    spec = p["case"]
    orig = ROOT / spec["episode"]
    out = GEN / "team" / "episode"
    out.parent.mkdir(parents=True, exist_ok=True)
    path = ART / "live.json"
    with (out.parent / "guard").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists():
            return
        if out.exists() or usage(TASK, LANE, path=ROOT / p["account"]["ledger"]):
            raise ValueError("Existing paid identity; preserve its record")
        clone = clone_function(
            archive.gate.prior.old.clone_business_world,
            {**vars(archive.gate.prior.old), "GEN": GEN},
        )

        class Qualification(archive.gate.prior.managed.Observer):
            def attach(self, w, rt, row, ep, signals, public_task):
                cut = clone(w, rt, spec)
                super().attach(w, rt, row, ep, signals, public_task)
                expected = repair.objective(row)
                if (
                    w.repair_verification_goal != expected
                    or w.repair_verification("member_001", w.org_current_identity("member_001"))[
                        "status"
                    ]
                    != "open"
                ):
                    raise ValueError("Unexpected entry-state verification")
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(
                        archive.gate.prior.COMMON + spec["public_brief"] + "\n" + INTRO
                    )
                save(
                    ep / "engineering-start.json",
                    dict(
                        cut=cut, source=spec["source"], tree=spec["tree"], objective=expected["id"]
                    ),
                )

        # Present the same prior v17 helper evidence that the previous trial used to describe the initial public failure.
        class WithInitialReceipt(views.with_feedback(Qualification, design=True, source=orig)):
            def attach(self, w, rt, row, ep, signals, public_task):
                import json
                from qualify_adaptation_helpers_r2 import source_card

                super().attach(w, rt, row, ep, signals, public_task)
                for x in read(PRIOR_PLAN)["controls"][TASK]:
                    f = ROOT / x["response"]
                    actor = read(f)["execution"]["actor_id"]
                    i = w.org_current_identity(actor)
                    result = source_card(orig, f, i, w._tree_hash(actor, i))
                    if not result or result[0] != x["evidence"]:
                        raise ValueError("Unbound prior public check")
                    rt.policies[actor].conversation.send_message(
                        json.dumps(
                            dict(public_nested_assertion=result[0]),
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                    )

        trail = VersionTrail(out)
        generate, _ = runtime.runtime_generate(
            trail, seconds=p["command_seconds"], team_tokens=p["team_tokens"]
        )
        meter = Meter(
            spec["row"],
            LANE,
            p["team_tokens"],
            path=ROOT / p["account"]["ledger"],
            cash_limit=p["cash_ceiling"],
            version=LANE,
        )
        start = time.time()
        generate(
            spec["row"],
            out,
            meter,
            dynamic=True,
            mode="O2",
            observer_type=runtime.observed(WithInitialReceipt, trail),
        )
        res = read(out / "result.json")
        save(
            path,
            dict(
                task=TASK,
                arm=LANE,
                status=res["status"],
                termination=res.get("termination"),
                error=res.get("error"),
                episode=rel(out),
                usage=usage(TASK, LANE, path=ROOT / p["account"]["ledger"]),
                wall_seconds=time.time() - start,
            ),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        run()
