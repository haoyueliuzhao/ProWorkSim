"""Retrospective public graph review and isolated field-level checks on all 13 frozen rejections."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from proworksim import software_assignment_contract as contract, software_opening_planner as planner
from proworksim.software_initial_organization_v266 import baseline

ROOT = HERE.parents[1]
OLD = ROOT / "artifacts/osa-initial-v266"
OUT = ROOT / "artifacts/osa-contract-v267"


def read(p):
    return json.loads(p.read_bytes())


def assess_openings():
    records = []
    for entry in read(OLD / "intake.json")["rows"]:
        task = entry["instance_id"]
        packet = read(OLD / "inputs" / (task + ".json"))
        original = read(OLD / "bound-plans" / (task + ".json"))
        sequence = ["A", "B"] if sha256(task.encode()).digest()[0] % 2 else ["B", "A"]
        a, b = sequence
        checks, material = planner.review_material(
            packet, {a: baseline(packet), b: original["original_proposal"]}
        )
        assert all(x["exact_public_quote"] in packet["issue"] for x in packet["obligations"])
        assert checks[a]["legal"] and checks[b]["legal"] == (original["status"] == "compiled")
        assert (b in material["alternatives"]) == checks[b]["legal"]
        records.append(
            dict(
                task=task,
                anchors=[x["id"] for x in packet["obligations"]],
                candidate_compilable=checks[b]["legal"],
                error=checks[b].get("reason"),
                eligible_comparisons=len(material["alternatives"]) == 2,
                blind_input_sha256=contract.identity(material),
                positions={"baseline": a, "planner": b},
            )
        )
    return records


def refusals():
    frozen = read(OLD / "detailed-audit.json")
    rows = {(z["task"], z["arm"]): z for z in read(OLD / "results.json")["rows"]}
    result = []
    for episode in frozen["episodes"]:
        if not episode["refusals"]:
            continue
        task, arm = episode["task"], episode["arm"]
        ep = ROOT / rows[task, arm]["episode"]
        # Everything up to this decision is immutable; no hidden evaluation input is needed.
        decisions = {}
        for f in (ep / "decisions").glob("*/state.json"):
            state = read(f)
            decisions[state["decision_key"]] = state
        for r in episode["refusals"]:
            if r["code"] == "unknown_published_patch":
                files = (ep / "api").glob("*/request.json")
                req = next(v for f in files if (v := read(f))["physical_id"] == r["physical_id"])
                wire = req["payload"]["wire"]
                assert contract.identity(wire) == r["wire_sha256"]
                defs = {t["function"]["name"]: t["function"] for t in wire["tools"]}
                ids = (
                    defs["read_file"]["parameters"]["properties"]
                    .get("patch_id", {})
                    .get("enum", [])
                )
                new = deepcopy(defs[r["tool"]])
                contract.bind_patch_parameter(new, ids)
                args = {"patch_id": r["supplied"]}
                if r["tool"] == "read_file":
                    args["path"] = "sample.py"
                assert not Draft202012Validator(new["parameters"]).is_valid(args)
                basis = "patch_not_offered"
            else:
                state = decisions[r["order"]]
                proposal = next(
                    read(f.with_name("proposal.json"))
                    for f in (ep / "decisions").glob("*/state.json")
                    if read(f)["decision_key"] == r["order"]
                )
                c = state["candidates"][proposal["choice"]]
                packages = {
                    o["task"]
                    for o in c["operations"]
                    if o.get("task") in state["organization_graph"]["work"]
                }
                if r["code"] == "unbound_product":
                    assert not any(
                        t == r["task"]
                        and r["requirement"] in state["organization_graph"]["work"][t]["scope"]
                        for t in packages
                    )
                    basis = "package_or_requirement_outside_assignment"
                else:
                    assert r["cited_events"] and all(
                        not e["after_assignment"] for e in r["cited_events"]
                    )
                    basis = "background_only"
            result.append(
                dict(
                    task=task,
                    arm=arm,
                    step=r["step"],
                    call=r["tool_call"],
                    old_schema_valid=r["valid_under_shown_schema"],
                    new_ineligibility=basis,
                )
            )
    assert len(result) == 13
    return result


if __name__ == "__main__":
    records = assess_openings()
    cases = refusals()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "historical-controls.json").write_text(
        json.dumps(
            dict(
                scope="Offline structural replay and checks on the specific historical fields; no regenerated model answer or score.",
                provider_calls=0,
                openings=records,
                refusals=cases,
            ),
            indent=2,
        )
        + "\n"
    )
    print(len(records), "historical graph pairs;", len(cases), "historical refusals")
