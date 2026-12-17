"""No-provider replay of v295 and a native two-worker opening, with independent negative controls."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from jsonschema import ValidationError
from check_adaptation_pilot_entry import fixture, pilot
from organization_experience_v296 import cards, cases
from prepare_experience25_v295 import DEST as PRIOR, GEN, ROOT, read
from proworksim import software_adaptive_opening as opening
from proworksim import software_public_regressions as regressions
from proworksim import software_work_lifecycle as lifecycle
from validate_adaptation_decisions import opening_decision

OUT = ROOT / "artifacts/osa-opening-experience-v296/offline.json"


def example(packet):
    base = opening.fixed(packet)
    del base["final_signer"], base["newcomer"]
    main = base["packages"][0]
    main.update(id="implementation", requirement_refs=main.pop("scope"), recipient=opening.A)
    main["accountable_for"] = list(main["requirement_refs"])
    # This is also the live pair template. Never share the mutable duty lists.
    check = dict(
        deepcopy(main),
        id="public_check",
        owner=opening.B,
        recipient=opening.A,
        accountable_for=[],
        product="A public entrypoint regression and its result on the candidate.",
    )
    base["packages"].append(check)
    base["schedule"] = [opening.B]
    return base


def sdk_control(world, runtime, root):
    world.freeze_worker_graph()
    packet = dict(
        obligations=[dict(id=k) for k in world.dynamic()["work"]["work_root"]["scope"]],
        confirmed_prerequisites=[],
        candidate_member={"eligible": True},
        team_tokens=5000000,
    )
    proposal = example(packet)
    plan, ops = opening.compile_proposal(packet, proposal)
    receipt = opening.activate(world, runtime, packet, plan)
    assert receipt == opening.activate(world, runtime, packet, plan)
    graph = receipt["after"]["work"]
    assert graph["public_check"]["owner"] == opening.B and graph["public_check"]["scope"] == []
    assert graph["public_check"]["requirement_refs"] == graph["implementation"]["scope"]
    assert graph["public_check"]["product_recipient"] == opening.A
    assert receipt["after"]["priority"][0] == opening.B
    assert ["public_check", opening.B, opening.A] in receipt["after"]["collaboration"]
    assert any(o["operation"] == "OWNER" for o in ops)
    runtime.select_next()
    first = runtime.step()
    assert first["worker_id"] == opening.B and first["response"]["ok"]
    return dict(
        packages=graph,
        operations=[o["operation"] for o in ops],
        first_actor=first["worker_id"],
        first_action=first["decision"]["action"],
    )


def controls(packet):
    first = example(packet)
    invalid = {}
    p = deepcopy(first)
    p["packages"][1]["accountable_for"] = [p["packages"][0]["accountable_for"][0]]
    invalid["double_primary"] = p
    p = deepcopy(first)
    p["packages"][0]["accountable_for"].pop()
    invalid["missing_primary"] = p
    p = deepcopy(first)
    p.update(
        members=[*p["members"], opening.C],
        newcomer=dict(
            distinct_work="audit", recipient=opening.A, reserved_tokens=0, exit_condition="report"
        ),
        schedule=[opening.C],
    )
    p["packages"][0]["reviewer"] = opening.C
    invalid["unfunded_join"] = p
    p = deepcopy(first)
    p["newcomer"] = {"reserved_tokens": 900}
    invalid["two_person_reservation"] = p
    p = deepcopy(first)
    p["packages"][1]["recipient"] = opening.C
    invalid["inactive_receiver"] = p
    p = deepcopy(first)
    a, b = [x["id"] for x in packet["obligations"]][:2]
    p["packages"][0]["accountable_for"].remove(b)
    p["packages"][1]["accountable_for"] = [b]
    packet = dict(
        packet,
        confirmed_prerequisites=[
            dict(id="forward", upstream_obligation=a, downstream_obligation=b),
            dict(id="back", upstream_obligation=b, downstream_obligation=a),
        ],
    )
    p["relations"] = [
        dict(upstream=u, downstream=v, kind="must_wait", evidence=e)
        for u, v, e in [
            ("implementation", "public_check", "forward"),
            ("public_check", "implementation", "back"),
        ]
    ]
    invalid["cycle"] = p
    rejected = {}
    for k, v in invalid.items():
        try:
            opening.compile_proposal(packet, v)
        except (ValidationError, ValueError) as e:
            rejected[k] = opening.repair_hint(e)
        else:
            raise AssertionError(k)

    def ask(wire, phase):
        draft = phase == "draft"
        if not draft:
            reason = json.loads(wire["messages"][-1]["content"])["native_validation_error"]
            assert (
                "accountable_for" in reason
                and "public_check" in reason
                and "implementation" in reason
            )
        answer = invalid["double_primary"] if draft else first
        return {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "submit_initial_graph",
                                    "arguments": json.dumps(
                                        {
                                            k: v
                                            for k, v in answer.items()
                                            if k not in ("reason", "simpler_alternative")
                                        }
                                    ),
                                }
                            }
                        ]
                    }
                }
            ]
        }

    assert opening_decision(packet, [], ask)["status"] == "model_valid"
    fallback = opening_decision(packet, [], lambda *_: {"choices": []})
    assert (
        fallback["status"] == "controller_fallback"
        and opening.compile_plan(packet, fallback["plan"])[1] == fallback["operations"]
    )
    return rejected


def archived_answer(packet, phase):
    # An old valid graph can be preserved exactly using its original executable interpretation.
    # An overlap in the old, single scope field never identifies the intended primary owner.
    try:
        response = read(ROOT / phase["path"])
        proposal = json.loads(
            response["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
        )
    except (ValueError, KeyError, IndexError):
        return "reject_as_received", "incomplete or undecodable tool arguments"
    proposal.setdefault("final_signer", opening.A)
    try:
        opening.compile_plan(packet, proposal)
        return "lossless_existing_plan", None
    except (ValueError, ValidationError) as e:
        reason = opening.repair_hint(e)
        if reason in (
            "Resource reservation without a new member",
            "Support must have a distinct live member",
        ):
            return "reject_as_received", reason
        return "clarify", reason


def closing(task):
    # Only local public execution receipts enter the same pending() projection used by the worker.
    episode = GEN / "OE" / task["task"] / "episode"
    state = read(episode / "prepared/world/control/state.json")
    app = next(p["software"] for p in state["projects"].values() if "software" in p)
    data = app["membership_v247"]["contract_v262"]
    code = read(ROOT / task["endpoints"])["code"]
    src = code["source_reference"]
    version = [r for r in data["tests"].values() if r["source_reference"] == src]
    if not version:
        return dict(source=src, checked_on_final_version=False)

    world = SimpleNamespace(
        state=state, audit_state=lambda: data, _tree_hash=lambda *_: version[-1]["tree_hash"]
    )
    groups = regressions.pending(world, opening.A, dict(source_reference=src), include_nodes=True)
    return dict(
        checked_on_final_version=True, target=src, pending=regressions.rerun_targets(groups, src)
    )


def main():
    folder = PRIOR / "trajectory-audit"
    records = cases()
    out = dict(
        provider_calls=0,
        opening_answers={},
        tasks={},
        channel_routes=[],
        same_version_green_official_red=[],
        closing={},
    )
    for path in sorted((folder / "tasks").glob("*.json")):
        task = read(path)
        iid = task["task"]
        packet = read(ROOT / task["inputs"])
        starts = cards(records, "opening", packet, packet["repo"])
        phases = {name: archived_answer(packet, phase) for name, phase in task["phases"].items()}
        dynamic = []
        for d in task["decisions"]:
            if not d["wire"]:
                continue
            state = read((ROOT / d["decision"]).with_name("state.json"))
            rec = cards(records, "response", state, packet["repo"])
            assert all(c["choice"] in {"KEEP", *state["candidates"]} for c in rec)
            dynamic.append(
                dict(
                    step=d["step"],
                    old=d["card"]["family"] if d["card"] else None,
                    new=[c["family"] for c in rec],
                )
            )
            if d["match"] and d["status"] == "CHANGE" and d["card"]["family"] == "handoff":
                out["channel_routes"].append(
                    dict(task=iid, step=d["step"], followup=d["channel_followup"])
                )
        code = read(ROOT / task["endpoints"])["code"]
        if not task["grade"]["code"] and any(
            t.get("source") == code["source_reference"]
            and t.get("passed") is True
            and t.get("executed") is True
            for t in task["tools"]
        ):
            out["same_version_green_official_red"].append(iid)
        if task["grade"] == dict(code=True, delivery=False):
            out["closing"][iid] = closing(task)
        out["tasks"][iid] = dict(
            opening=[
                dict(id=c["id"], family=c["family"], support=c["evidence_level"]) for c in starts
            ],
            phases=phases,
            decisions=dynamic,
        )
    assert set(out["same_version_green_official_red"]) == set(
        read(folder / "summary.json")["failed_despite_final_version_public_pass"]
    )
    out["opening_answers"] = dict(
        Counter(p[0] for t in out["tasks"].values() for p in t["phases"].values())
    )
    out["negative_controls"] = controls(packet)
    task = "pylint-dev__pylint-4661"
    state = read(GEN / "OE" / task / "episode/prepared/world/control/state.json")
    events = state["software_events"]
    patch = next(e for e in events if e["kind"] == "patch_fixed" and e["patch_id"] == "patch-2")
    handed, uses = lifecycle.patch_route(events, patch, opening.B, opening.A)
    assert not handed and [e["sequence"] for e in uses] == [61]
    assert not any(lifecycle.patch_route(events, patch, opening.B, opening.C))
    app = next(p["software"] for p in state["projects"].values() if "software" in p)
    world = SimpleNamespace(
        state=state,
        audit_state=lambda: app["membership_v247"]["contract_v262"],
        dynamic=lambda: app["dynamic_v213"],
    )
    from proworksim.software_assignment_contract import event_key

    saved = read(GEN / "OE" / task / "episode/assignment-ledger.json")
    rows = [lifecycle.archive_product(world, deepcopy(row), event_key) for row in saved]
    actual = [p for r in rows for p in r["native_products"] if p["patch"] == "patch-2"]
    assert len(actual) == 1 and actual[0]["adoptions"] == [61] and not actual[0]["verified"]
    out["pylint_native_integration"] = dict(
        patch=patch["patch_id"],
        fixed=patch["sequence"],
        handoffs=[],
        adoptions=[61],
        causal_gain=None,
    )
    with TemporaryDirectory() as temp:
        out["sdk"] = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": pilot.stream.managed.workflow.install}
        )(
            Path(temp),
            graph_control=sdk_control,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=pilot.stream.managed.workflow.Execution,
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(out["opening_answers"], OUT)


if __name__ == "__main__":
    main()
