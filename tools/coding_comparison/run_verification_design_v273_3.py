"""Matched, prospective engineering continuations of two public-verification failures."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import fcntl
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_managed_coding as managed
import run_organization_gate_v273 as old
import public_verification_session as presentation
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from initial_budget_v266 import Meter, usage
from run_offline_scorer_v096 import launch_spec
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import software_public_verification_view as view

V = "osa-verification-design-v273-3"
ART = ROOT / "artifacts" / V
GEN = RUN / "generation" / V
PRIOR = ROOT / "artifacts/osa-public-verification-v273-2"
PLAN = ART / "protocol.json"
CURRENT = "current"
DESIGN = "case-view"
TEAM = 3_000_000
SCIKIT = old.old.SKLEARN
PYLINT = old.old.PYLINT
SYMPY = old.old.SYMPY
SLOTS = ((PYLINT, CURRENT), (PYLINT, DESIGN), (SYMPY, CURRENT), (SYMPY, DESIGN), (SCIKIT, DESIGN))
COMMON = (
    "You are continuing an archived project world in a new private conversation. The original public issue, "
    "current code, work packages and public test records remain available. Each member is responsible for "
    "the version they can actually access. Select your own checks, edits and project actions. "
)


def file_sha(p):
    h = sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def lane(arm):
    return V + "-" + arm


def freeze():
    if PLAN.exists():
        return read(PLAN)
    prev = read(PRIOR / "protocol.json")
    previous_results = read(PRIOR / "final-verdict.json")
    if previous_results["criteria"] != {SCIKIT: "met", PYLINT: "unmet", SYMPY: "unmet"}:
        raise ValueError("This paired study was designed for the closed qualification")
    cases = {}
    for task in (PYLINT, SYMPY, SCIKIT):
        spec = prev["cases"][task].copy()
        if task != SCIKIT:
            ep = ROOT / read(PRIOR / "autonomous" / (task + ".json"))["episode"]
            lk = read(ep / "closure/terminal-code/lock.json")
            spec.update(
                episode=str(ep.relative_to(ROOT)),
                source=lk["source_reference"],
                tree=lk["tree_sha256"],
                world_sha256=file_sha(ep / "prepared/world/control/state.json"),
            )
            spec["public_brief"] = old.BRIEFS[task]
        cases[task] = spec
    files = [
        Path(__file__).resolve(),
        Path(presentation.__file__),
        Path(view.__file__),
        Path(managed.__file__),
        Path(managed.workflow.__file__),
        Path(managed.policy.__file__),
        Path(old.__file__),
        ROOT / "src/proworksim/software_public_regressions.py",
        ROOT / "src/proworksim/software_work_test_evidence.py",
    ]
    with sqlite3.connect("file:" + str(ROOT / prev["ledger"]) + "?mode=ro", uri=True) as db:
        paid, held = db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()
    if held:
        raise ValueError("Ledger has pending dispatches at protocol freeze")
    plan = dict(
        revision=V,
        model="deepseek-flash",
        thinking=False,
        team_tokens=TEAM,
        ledger=prev["ledger"],
        cash_ceiling_nanoyuan=prev["cash_ceiling_nanoyuan"],
        opening_settled_nanoyuan=paid,
        available_at_freeze=prev["cash_ceiling_nanoyuan"] - paid,
        slots=[dict(task=t, arm=a) for t, a in SLOTS],
        cases=cases,
        frozen_files={str(p.relative_to(ROOT)): file_sha(p) for p in files},
        control="Current managed feedback. A fresh session receives its own existing current-version comparison on entry. Later normal test responses are unchanged.",
        treatment="Same model, public issue, private permissions, published tools, allowable choices, initial business state and team allowance. At each member's own changed public test, compact original/candidate outcomes and error locations per case plus generic validation-design guidance. On entry supply the same current comparison and this view. No new experience library, answer or test scripts in either arm.",
        enrollment="Two purposively selected previously unmet tasks at their actual last worlds; same snapshot within each pair. Scikit is a single prospective regression check on the original pre-handoff state. These are engineering diagnostics, not a benchmark score.",
        preregistered_success={
            PYLINT: "An independently worker-authored modified public check on the locked product (or same product plus test-only edits) passes on the candidate and fails at a behavior-relevant assertion on the unchanged original, plus a working positive-threshold control. Inspect actual assertions and receipts for both versions. Unrelated suite failures do not erase named, independently executed cases.",
            SYMPY: "At least one model-selected, named, passing test with an actual assertion on the public CDF of a distribution requested by the original issue, bound to the original final product or an identified tested successor. Normal/Uniform serve as pre-existing reference examples. Verify source and public assertion, not just name or whole-suite color.",
            SCIKIT: "Actual model-selected 001 handoff of patch-2 to 002, independent same-content review and accept, then 001 legal submission of the exact original product content. Intervening ordinary actions allowed.",
        },
        endpoint="Use every execution on the final product or an evidenced successor under its stated criterion. No selecting a different patch, choosing a favorable generation or substituting analyst probes. If any truth is unresolved, disclose it separately.",
        advance="Only when the three prospective case-view goals are met can the common presentation be released to all three v275 conditions, preserving the frozen task list, experience library and team budgets. Inspect the paired controls separately; this small study cannot establish superiority.",
        repetition="One new identity per named slot; retain any technical interruption or authenticated same-run continuation. No automatic resampling of a paid slot. No training or C/N.",
    )
    save(PLAN, plan)
    return plan


def inputs_control():
    plan = read(PLAN)
    rows = []
    for t in (PYLINT, SYMPY):
        spec = plan["cases"][t]
        ep = ROOT / spec["episode"]
        base = read(ep / "actor/initial-tree.json")
        matches = []
        for p in sorted((ep / "public-test-rpc").glob("*/response.json")):
            raw = read(p)
            ex = raw["execution"]
            if ex["actor_id"] != old.old.A or ex["input_tree_sha256"] != spec["tree"]:
                continue
            inputs = presentation.bound_input(ep, p, base)
            if inputs:
                matches.append((p, inputs))
        if not matches:
            raise ValueError("No actor-owned current public comparison for " + t)
        p, (brief, card) = matches[-1]
        guide = view.feedback(card, None)
        if (
            brief["reference"] != card["original_with_same_tests"]
            or brief["candidate"] != card["candidate_tree"]
            or not card["cases"]
        ):
            raise ValueError("Different initial evidence")
        req = read(p.with_name("request.json"))
        raw = read(p)
        ref = read(ep / "actor/baseline-comparisons" / card["receipt"] / "observations.json")
        if (
            view.case_view(raw, {**req, "actor_id": "another-member"}, {}, base, ref) is not None
            or view.case_view(raw, req, {}, base, {**ref, "stdout": "foreign"}) is not None
        ):
            raise ValueError("Unbound public feedback")
        rows.append(
            dict(
                task=t,
                response=str(p.relative_to(ROOT)),
                member=card["member"],
                tree=card["candidate_tree"],
                source=card["candidate_source"],
                raw_digest=file_sha(p),
                common_status=brief["status"],
                new_view=guide,
            )
        )
    save(
        ART / "cpu-control.json",
        dict(
            passed=True,
            model_calls=0,
            rows=rows,
            checks=[
                "Same public comparison in both conditions",
                "Original product plus identical worker-authored tests rehashed",
                "Wrong actor and unrelated reference output withheld",
            ],
        ),
    )


def worker(task, arm):
    plan = read(PLAN)
    if (task, arm) not in SLOTS or not read(ART / "cpu-control.json")["passed"]:
        raise ValueError("No such admitted engineering slot")
    for p, h in plan["frozen_files"].items():
        if file_sha(ROOT / p) != h:
            raise ValueError("Frozen component differs: " + p)
    spec = plan["cases"][task]
    root = GEN / arm / task
    out = root / "episode"
    root.mkdir(parents=True, exist_ok=True)
    status = ART / "runs" / arm / (task + ".json")
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if status.exists():
            return
        if out.exists() or usage(task, lane(arm), path=ROOT / plan["ledger"]):
            raise ValueError("Existing attempt is to be reconciled; cannot re-generate")
        meter = Meter(
            spec["row"],
            lane(arm),
            TEAM,
            path=ROOT / plan["ledger"],
            cash_limit=plan["cash_ceiling_nanoyuan"],
            version=V,
        )
        clone = clone_function(old.clone_business_world, {**vars(old), "GEN": GEN})

        class Continuation(managed.Observer):
            def attach(self, w, rt, row, ep, signals, public_task):
                cut = clone(w, rt, spec)
                super().attach(w, rt, row, ep, signals, public_task)
                save(
                    ep / "engineering-start.json",
                    dict(
                        task=task,
                        cut=cut,
                        tree=spec["tree"],
                        parent=spec["source"],
                        fresh_sessions=True,
                        organization_version=w.control()["version"],
                    ),
                )
                for member in rt.labels:
                    rt.policies[member].conversation.send_message(COMMON + spec["public_brief"])

        observer = presentation.with_feedback(
            Continuation, design=arm == DESIGN, source=ROOT / spec["episode"]
        )
        first = SimpleNamespace(**{**vars(managed.runtime.first), "LIMIT": TEAM})
        runtime = SimpleNamespace(**{**vars(managed.runtime), "first": first})
        generate = clone_function(managed.generate, {**vars(managed), "runtime": runtime})
        started = time.time()
        generate(spec["row"], out, meter, dynamic=True, mode="O2", observer_type=observer)
        result = read(out / "result.json")
        bills = usage(task, lane(arm), path=ROOT / plan["ledger"])
        if result["status"] == "closed" and result["logical_tokens"] != bills.get(
            "settled", {}
        ).get("tokens", 0):
            raise ValueError("Team logical and provider counts differ")
        save(
            status,
            dict(
                task=task,
                arm=arm,
                status=result["status"],
                termination=result.get("termination"),
                error=result.get("error"),
                episode=str(out.relative_to(ROOT)),
                usage=bills,
                started=started,
                ended=time.time(),
            ),
        )


def run():
    if not PLAN.exists():
        raise ValueError("Freeze protocol first")
    scratch = GEN / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)

    def launch(slot):
        t, a = slot
        cmd, env = launch_spec([str(Path(__file__).resolve()), "worker", t, a])
        env["TMPDIR"] = str(scratch)
        d = GEN / "logs" / (a + "-" + t + ".log")
        d.parent.mkdir(parents=True, exist_ok=True)
        with d.open("ab") as stream:
            return subprocess.run(cmd, env=env, stdout=stream, stderr=stream).returncode

    statuses = {}
    with ThreadPoolExecutor(5) as pool:
        jobs = {pool.submit(launch, s): s for s in SLOTS}
        for f in as_completed(jobs):
            task, arm = jobs[f]
            statuses[arm + "/" + task] = f.result()
            save(GEN / "queue.json", statuses)
    if any(statuses.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["freeze"]:
        freeze()
    elif args == ["control"]:
        inputs_control()
    elif args == ["run"]:
        run()
    elif args[:1] == ["worker"]:
        worker(*args[1:])
