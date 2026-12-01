"""Replay the two audited failures and verify that legal first actions actually run."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_membership_v247 import exercise
from run_dynamic_panel_v248 import Signals
from proworksim import software_osa_preflight_v255_3 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent
from jsonschema import ValidationError


BASE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-verification-v256-2"
ART = ROOT / "artifacts/osa-preflight-v256-3"
read = lambda p: json.loads(p.read_bytes())


def rejected(fn, message):
    try:
        fn()
    except (ValueError, ValidationError) as exc:
        assert message in str(exc), str(exc)
        return str(exc).splitlines()[0]
    raise AssertionError("Expected rejection: " + message)


def archive():
    rows = []
    for f in sorted(BASE.glob("*/r*/B/result.json")):
        task = f.parents[2].name
        original = read(f)
        s = read(f.parents[2] / "state.json")
        args = original.get("answer")
        if args is None:
            ok = False
            reason = "no parsed answer"
        else:
            try:
                compile_intent(s, policy.intent(s, args))
                ok = True
                reason = None
            except (ValidationError, ValueError) as exc:
                ok = False
                reason = str(exc).splitlines()[0]
        rows.append(
            dict(
                task=task, rep=f.parents[1].name, original=original["valid"], now=ok, reason=reason
            )
        )
    assert len(rows) == 36
    return rows


def sdk():
    calls = []

    def worker(actor, wire):
        msg = json.dumps(wire["messages"])
        assert "Verification work order" in msg
        calls.append(actor)
        return (
            ("begin_work", {"task_id": "work_root"})
            if actor == "member_001" and len(calls) == 2
            else ("read_file", {"path": "sample.py"})
        )

    def check(w, rt, root):
        ob = policy.Observer(None, "coverage", 5)
        ob.attach(
            w,
            rt,
            {
                "requirements": [
                    {"id": "behavior", "exact_public_quote": "The public output is sqrt(5)."}
                ]
            },
            root,
            Signals(),
            {"problem_statement": "The public output is sqrt(5)."},
        )
        hist = read(BASE / "pallets__flask-5014/r3/B/result.json")["answer"]
        steps = []
        for decision in ("CHANGE", "KEEP", "ABSTAIN"):
            owner = decision != "CHANGE"
            state = policy.public_state(w, rt, {"coverage": ob.envelope(decision)}, "O-DYNAMIC")
            key = (
                decision
                if owner
                else next(
                    k
                    for k, c in state["candidates"].items()
                    if any(o.get("role") == "independent_test_designer" for o in c["operations"])
                )
            )
            target = next(iter(policy.original.targets(state)))
            option = next(
                k
                for k, v in policy.prior.options(state).items()
                if v == (key, target, "member_001")
            )
            args = deepcopy(hist)
            args["choice"] = option
            args["assessment"]["evidence_refs"] = ["coverage"]
            plan = args["work_plan"]
            plan.update(
                public_input="inspect sample.py",
                first_action="Begin the owned package" if owner else "Inspect sample.py",
                expected_result={"public_scalar": "sqrt(5)"},
            )
            plan.setdefault("expected_artifact", "Version-bound evidence")
            if decision == "ABSTAIN":
                plan.update(first_action="Read sample.py", first_tool="read_file")
            if not owner:
                before = policy.snapshot(w)
                error = rejected(lambda: policy.apply(w, rt, state, args), "not_owner")
                assert before == policy.snapshot(w) and not ob.pending_plans and not calls
                plan["first_tool"] = "read_file"
            rec = policy.apply(w, rt, state, args)
            assert policy.apply(w, rt, state, args) == rec
            rt.select_next()
            out = rt.step()
            ob.track_product(out)
            assert out["response"]["ok"] and out["decision"]["action"] == plan["first_tool"], out
            steps.append(
                dict(
                    choice=decision,
                    actor=out["worker_id"],
                    tool=plan["first_tool"],
                    receipt=out["response"]["command_id"],
                )
            )
        return dict(rejected_before_mutation=error, actual_worker_steps=steps)

    with TemporaryDirectory() as tmp:
        return exercise(Path(tmp), graph_control=check, scripted_action=worker)


def controls():
    s = read(BASE / "sympy__sympy-11618/state.json")
    a = read(BASE / "sympy__sympy-11618/r1/B/result.json")["answer"]
    reason = rejected(lambda: policy.intent(s, a), "Inconsistent numeric expectation")
    target = policy.prior.options(s)[a["choice"]][1]
    check = lambda x: policy.render_expected(x, s, target)
    canonical = check({"public_scalar": "sqrt(5)"})
    rejected(lambda: check("sqrt(5) = 5.0"), "Inconsistent numeric expectation")
    assert check("sqrt(4) = 2") == "sqrt(4) = 2"
    assert "2.23606797750" in canonical
    rejected(lambda: check({"public_scalar": "sqrt(6)"}), "absent")
    rejected(lambda: check({"public_scalar": "sqrt(-1)"}), "Undefined")
    rejected(lambda: check({"public_scalar": "x()"}), "Unsupported")
    for text in (
        "2.236 (sqrt(5))",
        "sqrt(5) (2.2360679...)",
        "Case A returns sqrt(5); case B returns 5.0.",
    ):
        assert check(text) == text
    bad = deepcopy(a)
    bad["work_plan"]["expected_result"] = {"public_scalar": "sqrt(5)"}
    compile_intent(s, policy.intent(s, bad))
    # Distinguish a real OWNER transition from a TURN or a role description.
    f = read(BASE / "pallets__flask-5014/state.json")
    c = next(iter(f["candidates"].values()))
    t = next(iter(policy.original.targets(f)))
    tid = policy.original.targets(f)[t]["package"]
    test = deepcopy(c)
    test["producer"] = "member_002"
    test["operations"] = [dict(operation="OWNER", task=tid, member="member_002")]
    f["candidates"]["owner_control"] = test
    assert "begin_work" not in policy.blocked_tools(f, "owner_control", t)
    return dict(original_numeric_error=reason, canonical=canonical, projected_owner_allowed=True)


if __name__ == "__main__":
    ART.mkdir(exist_ok=True)
    results = dict(cpu=controls(), replay=archive(), sdk=sdk(), paid_calls=0)
    (ART / "regression.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results["sdk"])
