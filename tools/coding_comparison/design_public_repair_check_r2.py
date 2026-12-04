"""First usable test-generation contract. Test identifiers are owned by the executor."""

import fcntl
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from initial_budget_v266 import usage
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_osa_decision_v263 import request
from validate_adaptation_decisions import DecisionClient
import qualify_public_call_activity as activity
import design_public_repair_check as prior

ART = activity.ART / "test-design"
D = activity.GEN / "test-design"
LANE = "osa-public-repair-design-api-r2"
NAMES = ["test_pws_public_reported_input", "test_pws_public_working_control"]
SYSTEM = (
    prior.SYSTEM
    + " The executor has already selected the destination file and function identifiers. "
    "Write the Python SOURCE CODE itself, including definitions named test_pws_public_reported_input and test_pws_public_working_control. "
    "The public activity comparison reports what actually happened, not an expected solution. Verify which operation measures the requested effect. "
    "Do not submit a file path or the name of an implementation method in place of Python code."
)
SCHEMA = dict(
    type="object",
    additionalProperties=False,
    properties={
        "python_test_code_to_append": dict(
            type="string",
            minLength=100,
            description="The complete executable Python text, including any test-only helpers and both specified def test_pws_... definitions. No Markdown fences and no filename.",
        )
    },
    required=["python_test_code_to_append"],
)


def run():
    f = ART / "results.json"
    p = activity.design()
    spec = p["case"]
    area = D
    area.mkdir(parents=True, exist_ok=True)
    with (area / "guard").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if f.is_file():
            return
        comparison = read(activity.ART / "prior-selection.json")
        if not comparison["qualified"]:
            raise ValueError("Prior selection requires bound actual activity")
        model = DecisionClient(D / "model", spec["row"], LANE, 60000, p["cash_ceiling"])
        original = prior.materials(spec)
        original.update(actual_public_comparison=comparison["state"], function_names=NAMES)
        if not (ART / "protocol.json").is_file():
            save(area / "public-input.json", original)
            save(
                ART / "protocol.json",
                dict(
                    source=digest(__file__),
                    schema=SCHEMA,
                    system=SYSTEM,
                    input=rel(area / "public-input.json"),
                    input_sha256=digest(area / "public-input.json"),
                    fixed_test_identifiers=NAMES,
                    predecessor=rel(prior.ART / "test-design-result.json"),
                    max_model_calls=2,
                    model_tokens=60000,
                    receipt=rel(activity.ART / "prior-selection.json"),
                    separate="One verification-only diagnosis using public receipts. No model-generated tests were available from the malformed original schema. Neither run constitutes a team delivery.",
                ),
            )
        stored = read(ART / "protocol.json")
        if stored["source"] != digest(__file__) or stored["input_sha256"] != digest(
            area / "public-input.json"
        ):
            raise ValueError("Changed predeclared interface")
        ctx = read(area / "public-input.json")
        attempts = []
        checked = clone_function(prior.verify, {**vars(prior), "D": D})
        for slot in ("design", "repair"):
            dest = D / slot / "evaluation.json"
            if dest.exists():
                result = read(dest)
            else:
                wire = request(SYSTEM, ctx, SCHEMA, "write_public_pytest_code")
                wire["max_tokens"] = 4400
                reply = model.ask(wire, slot)
                calls = reply["choices"][0]["message"].get("tool_calls") or []
                try:
                    if (
                        len(calls) != 1
                        or calls[0]["function"]["name"] != "write_public_pytest_code"
                    ):
                        raise ValueError("Missing test source tool")
                    code = json.loads(calls[0]["function"]["arguments"])[
                        "python_test_code_to_append"
                    ]
                    save(
                        D / slot / "proposal.json",
                        dict(source=code, target_node=NAMES[0], control_node=NAMES[1]),
                    )
                    result = checked(spec, code, NAMES, slot)
                except (ValueError, SyntaxError, TypeError, KeyError) as e:
                    result = dict(met=False, error=str(e)[:400])
                save(dest, result)
            attempts.append(result)
            if result["met"]:
                break
            ctx = dict(
                public_input=original,
                previous=read(D / slot / "proposal.json")
                if (D / slot / "proposal.json").exists()
                else None,
                observed={
                    k: v
                    for k, v in result.items()
                    if k
                    in (
                        "cases",
                        "candidate_errors",
                        "reference_errors",
                        "collection_detail",
                        "error",
                        "validation",
                    )
                },
                repair="Return the corrected complete Python SOURCE for the same two named tests.",
            )
        save(
            f,
            dict(
                met=attempts[-1]["met"],
                observations=attempts,
                usage=usage(prior.TASK, LANE, path=ROOT / account()["ledger"]),
                native_team_outcome=None,
            ),
        )
        for slot in ("design", "repair"):
            if (D / slot / "proposal.json").exists():
                save(ART / (slot + "-proposal.json"), read(D / slot / "proposal.json"))


if __name__ == "__main__":
    run()
