"""Change only the decoder on frozen first replies; never regenerate or edit an answer."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys

from jsonschema import ValidationError
from proworksim import software_osa_source_binding_v255_5_1 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan_dispatch_v255 import run as sdk

ROOT = Path(__file__).resolve().parents[2]
VERSION = "osa-verification-v256-5"


def main():
    base = ROOT / "runs/coding-baselines-25-20261130/generation" / VERSION
    results = json.loads((ROOT / "artifacts" / VERSION / "results.json").read_bytes())
    rows = []
    controls = {}
    for task, arms in results.items():
        state = json.loads((base / task / "state.json").read_bytes())
        assert policy.wire(state) == json.loads((base / task / "B-wire.json").read_bytes())
        forms = policy.displayed_sources(state)
        for rep, response in enumerate(arms["B"], 1):
            a = response.get("answer")
            row = dict(task=task, rep=rep, original=response["valid"], now=False)
            rows.append(row)
            if a is None:
                row["error"] = "no parsed response"
                continue
            try:
                compile_intent(state, policy.intent(state, a))
                row["now"] = True
            except (ValueError, ValidationError) as exc:
                row["error"] = str(exc).splitlines()[0]
            if not row["now"] or not forms or controls:
                continue
            # Use a real offered label; controls do not depend on any repository or issue.
            key = next(iter(forms))
            for kind, ref in {
                "unknown": "@expected:L999999",
                "mixed": key + " @expected:L999999",
                "incorrect_scope": key + " [different_package]",
                "modified_preview": key + " [different_package] (unpublished text)",
            }.items():
                altered = deepcopy(a)
                altered["work_plan"]["checks"][0]["reference"] = ref
                try:
                    policy.intent(state, altered)
                except ValueError as exc:
                    controls[kind] = str(exc)
                else:
                    raise AssertionError(f"Accepted {kind}")
    assert (
        len(rows) == 36 and len(controls) == 4 and all(not r["original"] or r["now"] for r in rows)
    )
    tally = Counter((r["original"], r["now"]) for r in rows)
    out = ROOT / "artifacts/osa-verification-v256-5-1"
    out.mkdir(exist_ok=True)
    data = dict(
        source=VERSION,
        original_responses_unedited=True,
        wire_identical_on_all_states=True,
        rows=rows,
        counts={f"{k[0]}->{k[1]}": n for k, n in tally.items()},
        negative_source_controls=controls,
        sdk=sdk(paired_checks=True, section_refs=True, displayed_source=True),
        paid_calls=0,
    )
    (out / "regression.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data["counts"])


if __name__ == "__main__":
    main()
