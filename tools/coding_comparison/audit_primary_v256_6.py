"""Fixed-response interventions on every primary-dispatchable reply; keep original scores intact."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from jsonschema import ValidationError
from proworksim import software_osa_primary_v256_6 as policy
from proworksim.software_organization_intent_v248_6 import compile_intent

ROOT = Path(__file__).resolve().parents[2]
V = "osa-verification-v256-6"
ART = ROOT / "artifacts" / V
RUN = ROOT / "runs/coding-baselines-25-20261130/generation" / V


def run():
    plan = json.loads((ART / "protocol.json").read_bytes())
    results = json.loads((ART / "results.json").read_bytes())
    totals = Counter()
    by_task = []
    for case in plan["cases"]:
        task = case["task"]
        state = json.loads((RUN / task / "state.json").read_bytes())
        tally = Counter()
        wire = json.loads((RUN / task / "B-wire.json").read_bytes())
        enum = wire["tools"][0]["function"]["parameters"]["properties"]["work_plan"]["properties"][
            "primary_check"
        ]["properties"]["source"]["enum"]
        assert list(policy.catalog(state)) == [key for key in enum if key != "independent"]
        for r in results[task]["B"]:
            tally["planned"] += 1
            tally["strict"] += r["valid"]
            if not r.get("dispatchable"):
                continue
            tally["dispatchable"] += 1
            args = r["answer"]
            normalized, bundle = policy.prepare(state, args)
            orig = compile_intent(state, policy.preflight.intent(state, normalized))
            tally[
                "primary_"
                + ("derive" if bundle["primary"]["source"] == "independent" else "public")
            ] += 1
            tally["optional_ready"] += len(bundle["additional"])
            tally["optional_deferred"] += len(bundle["deferred"])
            bad = deepcopy(args)
            extra = deepcopy(args["work_plan"]["primary_check"])
            extra["source"] = "@expected:unknown"
            if not isinstance(bad["work_plan"].get("additional_checks", []), list):
                bad["work_plan"]["additional_checks"] = []
            bad["work_plan"].setdefault("additional_checks", []).append(extra)
            normalized2, modified = policy.prepare(state, bad)
            nxt = compile_intent(state, policy.preflight.intent(state, normalized2))
            assert bundle["primary"] == modified["primary"] and orig["decision"] == nxt["decision"]
            assert bundle["additional"] == modified["additional"] and modified["deferred"]
            tally["bad_optional_isolated"] += 1
            bad = deepcopy(args)
            bad["work_plan"]["primary_check"] = extra
            try:
                policy.intent(state, bad)
            except (ValueError, ValidationError):
                tally["bad_primary_stopped"] += 1
            else:
                raise AssertionError("Invalid primary was promoted")
        totals.update(tally)
        by_task.append(dict(task=task, stratum=case["stratum"], counts=dict(tally)))
    data = dict(
        totals=dict(totals),
        tasks=by_task,
        unit="Offline perturbations of original dispatchable answers; no new model draws.",
    )
    (ART / "isolation-audit.json").write_text(json.dumps(data, indent=2) + "\n")
    print(dict(totals))


if __name__ == "__main__":
    run()
