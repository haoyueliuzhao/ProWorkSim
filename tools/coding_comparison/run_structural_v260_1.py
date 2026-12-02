"""Freeze the single work-order interface against exactly the v260 states and menu choices."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from proworksim import software_osa_structural_v260_1 as policy
from proworksim.software_fixed_organization_clone_v131 import clone_function

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_structural_v260 as original

V = "osa-structural-v260-1"
ART = original.ROOT / "artifacts" / V
OUT = original.parent.q.RUN / "generation" / V
read, save, digest = original.read, original.save, original.digest
api = clone_function(original.parent.api, {**original.parent.api.__globals__, "V": V, "OUT": OUT})
run = clone_function(
    original.run,
    {**original.run.__globals__, "V": V, "OUT": OUT, "ART": ART, "policy": policy, "api": api},
)


def freeze():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    spec = read(original.ART / "protocol.json")
    OUT.mkdir(parents=True, exist_ok=True)
    state_dir = OUT / "states"
    if not state_dir.exists():
        state_dir.symlink_to(original.OUT / "states", target_is_directory=True)
    assert state_dir.resolve() == (original.OUT / "states").resolve()
    checked = Counter()
    for task, row in spec["cases"].items():
        for arm, case in row["arms"].items():
            s = read(OUT / "states" / task / (arm + ".json"))
            assert case["state_hash"] == digest(s)
            req = policy.wire(s)
            upper = len(json.dumps(req, ensure_ascii=False).encode()) + req["max_tokens"] + 2048
            assert upper <= original.parent.MAX_BOUND, upper
            case["request_hash"] = digest(req)
            allchoices = policy.options(s)
            selectable = {v[0] for v in allchoices.values()}
            case["unselectable_candidates"] = sorted(set(s["candidates"]) - selectable)
            for token, (cid, _, _) in allchoices.items():
                c = s["candidates"].get(cid, {})
                if row["kind"] != "fixture" or not c.get("family"):
                    continue
                args = dict(
                    choice=token,
                    reason="Exercise the dependency or exact-version work boundary",
                    assessment=dict(
                        anomaly_type="UNKNOWN",
                        evidence_refs=["structural_facts"],
                        current_organization_blocker="Inspect public progress",
                    ),
                    coordination_cost=dict(
                        estimated_input_tokens=200,
                        estimated_output_tokens=100,
                        reason="One scheduled handoff",
                    ),
                    reevaluation=dict(
                        trigger="Named receipt arrives", required_evidence=["version and result"]
                    ),
                    work_plan=dict(
                        first_tool=policy.first_tool(c),
                        first_action=c["next_action"],
                        competing_behavior="The public value is still 1",
                        primary_check=dict(
                            input="from sample import value",
                            source="independent",
                            expected="2",
                            method="Read the public issue and compare sample.value against its stated constant",
                        ),
                        outcome_actions={
                            k: "Report the observed outcome to the current owner"
                            for k in policy.prior.paired.original.OUTCOMES
                        },
                        reevaluate_when="The recipient reports a conflict or an observed test result",
                    ),
                )
                full = policy.compile_choice(s, args)
                assert full["organization_patch"]["operations"] == c["operations"]
                checked[c["family"]] += 1
    assert len(checked) == 4
    spec.update(
        version=V,
        parent=original.V,
        controls=dict(checked),
        design="Same 21 frozen states and old/expanded menus as v260. Fresh independent model decisions, one per arm and state, both using one work-plan format and fully bound option identifiers. No repair calls. SDK fixtures have their own denominator. Compare acceptance and actual selections; changes across versions include presentation and generation variability.",
        code_sha256={
            str(p.relative_to(original.ROOT)): sha256(p.read_bytes()).hexdigest()
            for p in (
                Path(__file__),
                Path(policy.__file__),
                Path(original.__file__),
                Path(policy.structural.__file__),
            )
        },
    )
    save(ART / "protocol.json", spec)


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
