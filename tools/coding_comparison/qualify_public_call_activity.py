"""Replay the unchanged, inconclusive public selection and qualify a new, sourced verification intervention."""

from copy import deepcopy
import fcntl
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from close_organization_admission_v273_2 import bundle
from initial_budget_v266 import Meter, usage
from proworksim import software_repair_verification as repair
from proworksim.software_public_call_activity import edited_modules
from proworksim.software_public_probe_examples import usage_examples
from proworksim.software_fixed_organization_clone_v131 import clone_function
from qualify_public_repair import INTRO
from verify_public_repair_probe import ART as EARLIER, GEN as PREVIOUS, TASK, GOAL
import qualify_adaptation_helpers as archive
import public_example_session as views
import adaptation_runtime as runtime
from trace_adaptation_admission import VersionTrail
import run_managed_coding as managed

ART = EARLIER / "activity-revision"
GEN = PREVIOUS / "activity-revision"
LANE = "osa-public-repair-activity-v276-3"


def design():
    f = ART / "protocol.json"
    if f.exists():
        return read(f)
    previous = read(EARLIER / "result.json")
    rec = previous["generation"]
    if rec["termination"] != "budget_boundary_without_delivery":
        raise ValueError("Expected a still-open archived business state")
    ep = ROOT / rec["episode"]
    lock = read(ep / "closure/terminal-code/lock.json")
    request = next(
        r
        for r in reversed(previous["public_tests"])
        if r["tree"] == lock["tree_sha256"] and r["member"] == "member_001"
    )
    original = read(ep / "actor/initial-tree.json")
    candidate = bundle(ep, lock["source_reference"], lock["tree_sha256"])
    goal = deepcopy(GOAL)
    # This original repository explicitly loops over all config sections to dispatch options by key.
    parser = "pylint/config/option_manager_mixin.py"
    src = original["files"][parser]
    if (
        "for section in parser.sections():" not in src
        or "self.global_set_option(option, value)" not in src
    ):
        raise ValueError("Configuration dispatch is not verified for this pinned release")
    goal["route"]["ini"].update(globally_dispatched=True)
    goal["route"]["effective_setting"] = dict(
        module="pylint.checkers.similar",
        method="open",
        **{"class": "SimilarChecker"},
        attribute="min_lines",
    )
    goal["activity_modules"] = edited_modules(
        original["files"], candidate["files"], goal["public_entry"]
    )
    if not goal["activity_modules"]:
        raise ValueError("No public changed product modules for the diagnostic")
    old = read(EARLIER / "qualification-protocol.json")
    spec = dict(
        old["case"],
        episode=rel(ep),
        source=lock["source_reference"],
        tree=lock["tree_sha256"],
        world_sha256=digest(ep / "prepared/world/control/state.json"),
        row=dict(old["case"]["row"], repair_verification=goal),
    )
    files = [ROOT / f for f in old["inputs"] if f.endswith(".py")]
    files.extend(
        [
            Path(__file__),
            ROOT / "src/proworksim/software_public_call_activity.py",
            ROOT / "src/proworksim/software_public_probe_examples.py",
        ]
    )
    plan = dict(
        arm=LANE,
        case=spec,
        old_receipt=request["request"],
        initial_request_sha256=digest(ep / "public-test-rpc" / request["request"] / "request.json"),
        inputs={rel(q): digest(q) for q in files},
        opening_cash=account(),
        cash_ceiling=old["cash_ceiling"],
        team_tokens=old["team_tokens"],
        command_seconds=90,
        public_parser=dict(
            path=parser, source_sha256=__import__("hashlib").sha256(src.encode()).hexdigest()
        ),
        design="One independent native continuation from the actual stopped v23 with the issuer's exact prior selection. Present replayed target and positive counts only for unchanged functions in the worker's changed public modules, with source references and both inputs. Equal outputs and ancillary call differences cannot close the obligation. Require fresh, team-authored assertions and two original/candidate public runs; assess assertion meaning against the public issue. Include all costs and earlier unknowns. No hidden inputs or model sampling to select a favorable attempt.",
    )
    save(f, plan)
    return plan


def replay():
    p = design()
    f = ART / "prior-selection.json"
    if f.exists():
        return read(f)
    spec = p["case"]
    ep = ROOT / spec["episode"]
    reqfile = ep / "public-test-rpc" / p["old_receipt"] / "request.json"
    if digest(reqfile) != p["initial_request_sha256"]:
        raise ValueError("Archived selection changed")
    req = read(reqfile)
    assert req["tree_sha256"] == spec["tree"] and req["source_reference"] == spec["source"]
    contents = bundle(ep, spec["source"], spec["tree"])
    dirname = GEN / "prior-selection"
    actor = managed.ComparedActor(spec["row"], dirname / "actor")
    try:
        actor.start()
        dl = managed.runtime.first.M.DispatchDeadline(soft_seconds=220, hard_seconds=260)
        actor.bind_deadline(dl)
        actor.world = SimpleNamespace(
            scheduled_member=req["actor_id"], live_members=lambda: (req["actor_id"],)
        )
        r = actor.test(
            files=contents["files"],
            entry_metadata=contents["entry_metadata"],
            request=dict(req, call_index=1, hard_deadline_monotonic=dl.hard_at),
        )
        save(dirname / "response.json", r)
        c = r["baseline_comparison"]
        v = c["test_file_control"]
        selected = v["repair_verification"]
        old = read(
            dirname / "actor/baseline-comparisons" / v["comparison_id"] / "observations.json"
        )
        after = repair.observed_inputs(r)
        bycase = {
            n: dict(
                original=old["repair_inputs"][n].get("applied_values"),
                candidate=after[n].get("applied_values"),
            )
            for n in old["repair_inputs"]
            if n in after
        }
        state = repair.assess(
            [
                dict(
                    test_sequence=1,
                    tree_hash=spec["tree"],
                    baseline_comparison=c,
                    selection=req["public_test_selection"],
                )
            ],
            spec["tree"],
            repair.objective(spec["row"]),
            c["baseline_tree"],
        )
        entry = dict(
            source=spec["source"],
            tree=spec["tree"],
            member=req["actor_id"],
            selection=req["public_test_selection"],
            native_argv=r["execution"]["argv"],
            prior_identical_argv=r["execution"]["argv"]
            == read(reqfile.with_name("response.json"))["execution"]["argv"],
            original_selection_status=read(reqfile.with_name("response.json"))["execution"][
                "validation_status"
            ],
            native_status=r["execution"]["validation_status"],
            comparison_id=v["comparison_id"],
            cases=selected["cases"],
            activity=selected["activity_contrasts"],
            effective_values=bycase,
            candidate_stdout=r["execution"]["stdout_sha256"],
            baseline_stdout=v["baseline_stdout"],
            raw=rel(dirname / "response.json"),
            state=state,
            examples=usage_examples(
                actor.baseline["files"], spec["row"]["repair_verification"]["route"]
            ),
        )
    finally:
        actor.close()
    entry["removed"] = read(dirname / "actor/cleanup.json")["owned_actor_removed"]
    entry["qualified"] = bool(
        entry["removed"]
        and entry["prior_identical_argv"]
        and state["status"] == "open"
        and entry["activity"]
        and any(q["original"] == q["candidate"] == ["target"] for q in bycase.values())
        and any(
            q["original"] == q["candidate"]
            and any(x.startswith("control:") for x in q["original"] or [])
            for q in bycase.values()
        )
    )
    save(f, entry)
    return entry


def run():
    p = design()
    if any(digest(ROOT / k) != v for k, v in p["inputs"].items()):
        raise ValueError("Changed qualification sources")
    initial = read(ART / "prior-selection.json")
    if not initial["qualified"]:
        raise ValueError("Missing bound two-product, two-input public evidence")
    spec = p["case"]
    orig = ROOT / spec["episode"]
    out = GEN / "team/episode"
    out.parent.mkdir(parents=True, exist_ok=True)
    f = ART / "live.json"
    db = ROOT / p["opening_cash"]["ledger"]
    with (out.parent / "guard").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if f.exists():
            return
        if out.exists() or usage(TASK, LANE, path=db):
            raise ValueError("Preserve existing trial identity")
        clone = clone_function(
            archive.gate.prior.old.clone_business_world,
            {**vars(archive.gate.prior.old), "GEN": GEN},
        )

        class Active(managed.Observer):
            def attach(self, w, rt, row, ep, signals, public_task):
                cut = clone(w, rt, spec)
                super().attach(w, rt, row, ep, signals, public_task)
                goal = repair.objective(row)
                assert w.repair_verification_goal == goal
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(
                        archive.gate.prior.COMMON + spec["public_brief"] + "\n" + INTRO
                    )
                actor = initial["member"]
                identity = w.org_current_identity(actor)
                if (
                    identity["source_reference"] != initial["source"]
                    or w._tree_hash(actor, identity) != initial["tree"]
                ):
                    raise ValueError("Incorrect recipient or candidate")
                raw = dict(
                    archived_public_comparison="Same selection re-executed outside the current generation. This recorded activity is a clue. Newly authored and executed assertions are required.",
                    source=initial["source"],
                    candidate_tree=initial["tree"],
                    comparison=initial["comparison_id"],
                    verification=initial["state"],
                    public_usage_examples=initial["examples"],
                )
                encoded = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
                rt.policies[actor].conversation.send_message(encoded)
                save(
                    ep / "engineering-start.json",
                    dict(
                        cut=cut,
                        tree=spec["tree"],
                        source=spec["source"],
                        member=actor,
                        comparison=initial["comparison_id"],
                        message_sha256=__import__("hashlib").sha256(encoded.encode()).hexdigest(),
                    ),
                )

        trail = VersionTrail(out)
        fn, _ = runtime.runtime_generate(
            trail, seconds=p["command_seconds"], team_tokens=p["team_tokens"]
        )
        meter = Meter(
            spec["row"], LANE, p["team_tokens"], path=db, cash_limit=p["cash_ceiling"], version=LANE
        )
        begin = time.time()
        fn(
            spec["row"],
            out,
            meter,
            dynamic=True,
            mode="O2",
            observer_type=runtime.observed(
                views.with_feedback(Active, design=True, source=orig), trail
            ),
        )
        result = read(out / "result.json")
        save(
            f,
            dict(
                task=TASK,
                arm=LANE,
                status=result["status"],
                termination=result.get("termination"),
                error=result.get("error"),
                episode=rel(out),
                usage=usage(TASK, LANE, path=db),
                wall_seconds=time.time() - begin,
            ),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["replay"]:
        replay()
    elif sys.argv[1:] == ["run"]:
        run()
