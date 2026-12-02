"""Test public section provenance and replay the failure transcripts as their own negative controls."""

from copy import deepcopy
import json
from pathlib import Path
import sys

from proworksim import software_osa_reference_v255_5 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan_dispatch_v255 import run as sdk

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-verification-v256-4"
ART = ROOT / "artifacts"


def main():
    fake = "~~~\n### Expected output\nbad\n~~~\n<!--\n### Expected behavior\nbad\n-->\n**Expected results**\r\n\r\n  3 units\r\nActual results:\n1 unit"
    assert policy.passages({"project_graph": {"issue_source": {"text": fake}}}) == {
        "@expected:L9": "  3 units"
    }
    states = {p.parent.name: json.loads(p.read_bytes()) for p in BASE.glob("*/state.json")}
    assert len(states) == 12
    inventory = {task: list(policy.passages(state)) for task, state in states.items()}
    results = json.loads((ART / "osa-verification-v256-4/results.json").read_bytes())
    task = "sympy__sympy-11618"
    state = states[task]
    a = deepcopy(results[task]["B"][0]["answer"])
    wrong = next(row for row in a["work_plan"]["checks"] if row["reference"] == "1")
    assert not inventory[task] and wrong["basis"] == "issue"
    del wrong["basis"]
    a["work_plan"]["checks"] = [wrong]
    rejected = {}
    for ref in ("1", "@expected:L1"):
        wrong["reference"] = ref
        try:
            policy.intent(state, a)
        except ValueError as exc:
            rejected[ref] = str(exc)
        else:
            raise AssertionError(ref)
    wrong["reference"] = (
        "Pad the shorter coordinate tuple with zero, sum squared coordinate differences and take the square root."
    )
    compile_intent(state, policy.intent(state, a))

    # Reuse a plan that originally failed only because its paraphrase did not
    # match literally. Explicitly select the real intended paragraph in this control.
    task = "astropy__astropy-13033"
    state = states[task]
    b = deepcopy(results[task]["B"][0]["answer"])
    (key,) = inventory[task]
    cases = b["work_plan"]["checks"]
    assert cases[0]["basis"] == "issue"
    cases[0]["reference"] = key
    for row in cases:
        del row["basis"]
    compile_intent(state, policy.intent(state, b))
    packet = policy.paired.unpack(state, policy.translate(state, b))["work_plan"]["expected_result"]
    assert "An exception that informs the users required columns are missing." in packet
    assert "TimeSeries object is invalid - expected" not in packet
    out = ART / "osa-verification-v256-5"
    out.mkdir(exist_ok=True)
    data = dict(
        available_sections=inventory,
        wrong_observed_value_and_unknown_source_rejections=rejected,
        independent_derivation_compiles=True,
        astropy_first_reply_authored_source_selection=key,
        sdk=sdk(paired_checks=True, section_refs=True),
        paid_calls=0,
    )
    (out / "regression.json").write_text(json.dumps(data, indent=2) + "\n")
    print(inventory)


if __name__ == "__main__":
    main()
