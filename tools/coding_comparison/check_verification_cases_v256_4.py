"""Exercise the new contract on archived decisions and in the Worker SDK, without model calls."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from jsonschema import ValidationError
from proworksim import software_osa_verification_v255_4 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan_dispatch_v255 import run as sdk

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
BASE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-verification-v256-3"


def adapt(answer, checks):
    args = deepcopy(answer)
    plan = args["work_plan"]
    for field in ("public_input", "expected_result", "expected_artifact"):
        plan.pop(field, None)
    plan["checks"] = checks
    return args


def check():
    old = json.loads((ART / "osa-verification-v256-3/results.json").read_bytes())
    rows = []
    missing_product_controls = []
    oracle_controls = []
    permission_control = None
    references = {
        "sympy__sympy-11618": ("issue", "sqrt(5)"),
        "matplotlib__matplotlib-13989": (
            "issue",
            "Some array where the first value is 0 and the last one is 1.",
        ),
        "sphinx-doc__sphinx-10323": (
            "issue",
            "Expect leading white space to be preserved in output:",
        ),
        "scikit-learn__scikit-learn-10844": (
            "derive",
            "Count pairs within each labeling and both using arbitrary precision; divide the joint count by the geometric mean of the marginal counts.",
        ),
    }
    for task, results in old.items():
        state = json.loads((BASE / task / "state.json").read_bytes())
        for rep, z in enumerate(results["B"], 1):
            row = {"task": task, "rep": rep, "original_valid": z["valid"]}
            rows.append(row)
            answer = z.get("answer")
            if answer is None:
                row["status"] = "no_parsed_answer"
                continue
            plan = answer["work_plan"]
            literal = plan["public_input"]
            value = plan["expected_result"]
            if isinstance(value, dict) and set(value) == {"public_scalar"}:
                value = value["public_scalar"]
            _, target, recipient = policy.preflight.prior.options(state)[answer["choice"]]
            if isinstance(value, str):
                try:
                    policy.quoted_reference(state, target, value)
                except ValueError:
                    row["status"] = "needs_new_reference"
                else:
                    args = adapt(answer, [dict(input=literal, basis="issue", reference=value)])
                    try:
                        compile_intent(state, policy.intent(state, args))
                        row["status"] = "compiles_with_existing_public_text"
                    except (ValueError, ValidationError) as exc:
                        row.update(status="other_field_rejected", error=str(exc).splitlines()[0])
            else:
                row["status"] = "needs_new_reference"

            if z.get("error") == "'expected_artifact' is a required property":
                basis, reference = references[task]
                args = adapt(answer, [dict(input=literal, basis=basis, reference=reference)])
                compile_intent(state, policy.intent(state, args))
                product = policy.unpack(state, args)["work_plan"]["expected_artifact"]
                assert recipient in product and "work_root" in product
                missing_product_controls.append(
                    {"task": task, "rep": rep, "delivered_product": product}
                )

            if (task, rep) in {("scikit-learn__scikit-learn-10844", 3), ("sympy__sympy-12481", 1)}:
                args = adapt(answer, [dict(input=literal, basis="issue", reference=value)])
                try:
                    policy.intent(state, args)
                except ValueError as exc:
                    assert "not quoted" in str(exc)
                else:
                    raise AssertionError("Unsupported expected result was presented as public")
                method = (
                    references[task][1]
                    if task in references
                    else "Track the image of each element through the listed cycles from left to right."
                )
                args["work_plan"]["checks"][0].update(basis="derive", reference=method)
                compile_intent(state, policy.intent(state, args))
                order = policy.unpack(state, args)["work_plan"]["expected_result"]
                assert method in order and value not in order and "unknown" in order
                oracle_controls.append(
                    {
                        "task": task,
                        "rep": rep,
                        "unquoted_claim_rejected": True,
                        "pending_method": method,
                    }
                )

            if "not_owner" in z.get("error", ""):
                args = adapt(
                    answer,
                    [
                        dict(
                            input=literal,
                            basis="derive",
                            reference="Compare dtype with the original input before copying.",
                        )
                    ],
                )
                # Isolate the authority check from this answer's second, unrelated format error.
                removed_note = args.pop("choice_note", None) is not None
                try:
                    policy.intent(state, args)
                except ValueError as exc:
                    assert "not_owner" in str(exc)
                    permission_control = {
                        "task": task,
                        "rep": rep,
                        "choice_note_removed_in_control": removed_note,
                        "reason": str(exc),
                    }
                else:
                    raise AssertionError("Non-owner could start work")
    assert len(rows) == 36 and len(missing_product_controls) == 6 and len(oracle_controls) == 2
    assert permission_control is not None
    return dict(
        projection="Field projection of old answers using literal existing issue text only. No semantic grade.",
        projection_counts=Counter(row["status"] for row in rows),
        archived_cases=rows,
        authored_missing_product_controls=missing_product_controls,
        authored_reference_controls=oracle_controls,
        permission_control=permission_control,
        sdk=sdk(paired_checks=True),
        paid_calls=0,
    )


if __name__ == "__main__":
    data = check()
    out = ART / "osa-verification-v256-4"
    out.mkdir(exist_ok=True)
    (out / "regression.json").write_text(json.dumps(data, indent=2) + "\n")
    print(dict(data["projection_counts"]))
