"""Replay the audited decision boundaries without provider calls or writes to historical episodes."""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import sys

if __name__ == "__main__":
    import atexit
    import os

    profile = TemporaryDirectory()
    atexit.register(profile.cleanup)
    os.environ.update(
        OH_PERSISTENCE_DIR=profile.name,
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        OPENHANDS_SUPPRESS_BANNER="1",
    )

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_opening_experience_v296 import example, fixture, pilot
from prepare_experience25_v295 import ROOT, DEST as OLD, GEN as OLD_GEN, read
from prepare_initial_panel_v266 import save
from validate_adaptation_decisions import opening_decision
from proworksim import software_adaptive_opening as opening
from proworksim import software_public_regressions as regressions
from proworksim import software_assignment_contract as contract
from proworksim.software_work_notices import closing_notice
from proworksim.software_delivery_steps import explain_vacant_reviews
from proworksim.software_submission_receipts import submission_receipts
from proworksim.model_policy import _strict_json
from proworksim.format_diagnostics import schema_conflicts
from jsonschema import Draft202012Validator

BATCH = "osa-original25-online-v297"
AUDIT = ROOT / "artifacts" / BATCH / "fallback-delivery-audit.json"


def executable(plan):
    return {k: deepcopy(v) for k, v in plan.items() if k not in ("reason", "simpler_alternative")}


def response(plan):
    return {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "submit_initial_graph",
                                "arguments": json.dumps(plan),
                            }
                        }
                    ]
                }
            }
        ]
    }


def openings(rows):
    counts = Counter()
    for task, row in rows.items():
        packet = read(OLD / "inputs" / (task + ".json"))
        spec = opening.execution_schema(packet)["properties"]
        assert "reason" not in spec and "simpler_alternative" not in spec
        assert "must_wait" not in spec["relations"]["items"]["properties"]["kind"]["enum"]
        for ph in row["opening"]["phases"]:
            body = read(ROOT / ph["file"])
            args = body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            if ph.get("raw_file"):
                recovered = executable(example(packet))
                result = opening_decision(
                    packet, [], lambda _, stage: body if stage == "draft" else response(recovered)
                )
                assert [(v["complete_arguments"], v["compiled"]) for v in result["attempts"]] == [
                    (False, False),
                    (True, True),
                ]
                counts["truncated_raw_followed_by_scripted_repair"] += 1
            elif ph["error"] is None:
                plan, ops = opening.compile_execution(packet, executable(json.loads(args)))
                assert opening.compile_plan(packet, plan) == (plan, ops)
                counts["original_valid_executable_graphs"] += 1
        ph = row["opening"]["phases"][-1]
        if ph["error"] == "Blocking dependencies require confirmed public evidence":
            plan = executable(
                json.loads(
                    read(ROOT / ph["file"])["choices"][0]["message"]["tool_calls"][0]["function"][
                        "arguments"
                    ]
                )
            )
            try:
                opening.compile_execution(packet, plan)
            except ValueError as e:
                assert "relations[0]" in str(e) and "coordinate" in str(e)
            else:
                raise AssertionError("unconfirmed wait accepted")
            for edge in plan["relations"]:
                if edge["kind"] == "must_wait":
                    edge["kind"] = "coordinate"
            opening.compile_execution(packet, plan)
            counts["unconfirmed_wait_rejected_explicit_coordination_allowed"] += 1
    p = executable(example(packet))
    p["packages"][0]["reviewer"] = p["packages"][0]["owner"]
    p["packages"][1]["support"] = [dict(member=p["packages"][1]["owner"], role="handoff")]
    try:
        opening.compile_execution(packet, p)
    except ValueError as e:
        assert "reviewer" in str(e) and "support[0]" in str(e)
    else:
        raise AssertionError("conflicting roles accepted")
    a, b = [x["id"] for x in packet["obligations"]]
    packet = dict(
        packet,
        confirmed_prerequisites=[
            dict(id="confirmed", upstream_obligation=a, downstream_obligation=b)
        ],
    )
    p = executable(example(packet))
    p["packages"][0]["accountable_for"] = [a]
    p["packages"][1]["accountable_for"] = [b]
    p["relations"] = [
        dict(
            upstream="implementation",
            downstream="public_check",
            kind="must_wait",
            evidence="confirmed",
        )
    ]
    assert any(o["operation"] == "DEPEND" for o in opening.compile_execution(packet, p)[1])
    no_capacity = opening.execution_schema(dict(packet, team_tokens=1000))
    assert (
        opening.C not in no_capacity["properties"]["members"]["items"]["enum"]
        and "newcomer" not in no_capacity["properties"]
    )
    broken = deepcopy(p)
    broken["relations"].append(
        dict(
            upstream="public_check",
            downstream="implementation",
            kind="must_wait",
            evidence="reverse",
        )
    )
    reverse = dict(id="reverse", upstream_obligation=b, downstream_obligation=a)
    try:
        opening.compile_execution(
            dict(packet, confirmed_prerequisites=packet["confirmed_prerequisites"] + [reverse]),
            broken,
        )
    except ValueError as exc:
        assert "Cyclic" in str(exc)
    else:
        raise AssertionError("cycle accepted")
    return counts


def sdk(world, runtime, root):
    world.freeze_worker_graph()
    packet = dict(
        obligations=[dict(id=k) for k in world.dynamic()["work"]["work_root"]["scope"]],
        confirmed_prerequisites=[],
        candidate_member={"eligible": True},
        team_tokens=5000000,
        code=[],
    )
    p = executable(example(packet))
    p["packages"][0]["recipient"] = opening.B
    p["relations"] = [
        dict(
            upstream="implementation",
            downstream="public_check",
            kind="handoff_before_verification",
            evidence=packet["obligations"][0]["id"],
        )
    ]
    plan, ops = opening.compile_execution(packet, p)
    actual = opening.activate(world, runtime, packet, plan)
    assert not actual["after"]["work"]["public_check"]["dependencies"]
    view = pilot.worker_view(packet, plan, opening.B, actual["after"]["version"])
    assert (
        view["product_handoffs"][0]["producer"] == opening.A
        and view["product_handoffs"][0]["receiver"] == opening.B
    )
    runtime.select_next()
    step = runtime.step()
    assert step["worker_id"] == opening.B and step["response"]["ok"]
    return dict(
        ops=[o["operation"] for o in ops],
        handoffs=view["product_handoffs"],
        first_worker=step["worker_id"],
    )


def params(audit):
    originals = audit["requests_2317_submission_parameters"]
    spec = Draft202012Validator(originals[0]["schema"]["parameters"])

    def raw(row):
        return read(ROOT / row["original"])["choices"][0]["message"]["tool_calls"][0]["function"][
            "arguments"
        ]

    first = _strict_json(raw(originals[0]))
    err = next(spec.iter_errors(first))
    diagnosed = schema_conflicts("submit_integration", spec, first, err)
    assert diagnosed["actual_length"] == 990 and diagnosed["limit"] == 600
    try:
        _strict_json(raw(originals[1]))
    except ValueError as e:
        assert "failure_disposition" in str(e)
    else:
        raise AssertionError("duplicate key accepted")
    first["failure_disposition"]["reason"] = "Please examine the current public comparison receipt."
    spec.validate(first)
    no_groups = deepcopy(first)
    no_groups["failure_disposition"]["groups"] = []
    assert next(spec.iter_errors(no_groups)).validator == "minItems"

    def reject(msg, code, **kwargs):
        raise ValueError(code)

    world = SimpleNamespace(
        _guard=lambda *_: None,
        _validate_arguments=lambda _, v: spec.validate(v),
        org_current_identity=lambda _: dict(
            source_reference={"version_id": "v4"}, files_sha256="a", entry_metadata_sha256="b"
        ),
        org_reject=reject,
        audit_state=lambda: {
            "tests": {
                "80": {
                    "source_reference": {"version_id": "v3"},
                    "files_sha256": "a",
                    "entry_metadata_sha256": "b",
                }
            }
        },
    )
    with patch.object(
        regressions,
        "pending",
        return_value=[dict(id=k, disposition=None) for k in first["failure_disposition"]["groups"]],
    ):
        try:
            contract.World._explain_failures(world, opening.A, "submit_integration", first, None)
        except ValueError as e:
            assert str(e) == "invalid_disposition_evidence"
        else:
            raise AssertionError("wrong-version evidence accepted")
    # Verify the error actually survives the SDK and enters the very next request.
    sys.path.insert(0, str(ROOT / "tests"))
    from test_harness_sdk_v016 import CONFIG, FixtureTransport, call
    from proworksim.harness_sdk import HarnessWorker

    original_calls = read(ROOT / originals[0]["original"])["choices"][0]["message"]["tool_calls"]
    transport = FixtureTransport([original_calls, call("submit_integration", first, "repaired")])
    executed = []
    with TemporaryDirectory() as tmp:
        import os

        with patch.dict(
            os.environ,
            dict(
                OH_PERSISTENCE_DIR=tmp,
                LITELLM_LOCAL_MODEL_COST_MAP="True",
                OPENHANDS_SUPPRESS_BANNER="1",
            ),
        ):
            worker = HarnessWorker(
                opening.A,
                [originals[0]["schema"]],
                {**CONFIG, "format_error_policy": "format_feedback_continue"},
                transport,
                lambda *args: executed.append(args) or {"ok": True},
                directory=Path(tmp) / "sdk",
            )
            assert (
                worker.step({}, dict(run_id="cpu", opportunity_id="1"))["kind"]
                == "protocol_rejection"
                and not executed
            )
            worker.step({}, dict(run_id="cpu", opportunity_id="2"))
            assert len(executed) == 1
            messages = transport.requests[1]["messages"]
            assert any(
                m["role"] == "user"
                and '"actual_length": 990' in m.get("content", "")
                and '"limit": 600' in m.get("content", "")
                for m in messages
            )
    diagnosed["sdk_delivered_in_next_request"] = True
    return diagnosed


def budget_for_responses(root):
    allocations = {}
    responses = {}
    with (root / "episode/runtime/experience.jsonl").open() as stream:
        for line in stream:
            if '"delivery_budget_v273"' not in line and '"model_response"' not in line:
                continue
            event = json.loads(line)
            data = event["payload"]
            if event["kind"] == "delivery_budget_v273":
                allocations[data["opportunity"]] = data
            elif event["kind"] == "model_response":
                responses[data["response"]["id"]] = int(data["opportunity_id"].rsplit("-", 1)[1])
    return {key: allocations[step] for key, step in responses.items() if step in allocations}


def observations(audit):
    counts = Counter()
    data = {}
    for task, row in audit["tasks"].items():
        root = OLD_GEN.parent / BATCH / "OE" / task
        receipts = submission_receipts(root / "episode/runtime/experience.jsonl")
        counts.update(receipts["counts"])
        trace = row.get("new_trace")
        if row["current"]["delivery"]:
            assert receipts["counts"].get("accepted") == 1
        if not trace:
            continue
        budgets = budget_for_responses(root)
        checked = []
        for item in trace["ready_final"] + trace["last_signer"]:
            payload = read(ROOT / item["file"])["payload"]["wire"]["messages"][-1]["content"]
            shown = json.loads(payload)
            obs = shown.get("observation") or shown["observation_delta"]["changed"]
            rd = obs["delivery_readiness"]
            if any(
                "independent_current_review" in q["missing"] and not q.get("reviewer")
                for q in rd["package_chain"]["packages"]
            ):
                world = SimpleNamespace(
                    dynamic=lambda: obs["dynamic_organization"],
                    available_workers=lambda: set(obs["member_availability"]),
                    runtime_availability=lambda: obs["member_availability"],
                )
                explain_vacant_reviews(world, rd)
            rid = read((ROOT / item["file"]).with_name("response.json"))["id"]
            allocation = budgets[rid]
            assert allocation["member"] == opening.A
            closing_notice(
                shown,
                rd,
                opening.A,
                dict(records={}, available_tokens=allocation["available"]),
                [opening.A, opening.B],
                allocation,
            )
            if "closing_budget" in shown:
                assert shown["closing_budget"]["held_for_later"] == allocation["held_for_later"]
            if item["ready"]:
                assert shown["submission_window"]["source"] == item["source"]
            checked.append(
                dict(
                    request=item["request"],
                    signing_offer="submission_window" in shown,
                    obligations=len(shown.get("delivery_obligations", [])),
                    vacant=[
                        o["vacant_review"]
                        for o in shown.get("delivery_obligations", [])
                        if o.get("vacant_review")
                    ],
                    closing=shown.get("closing_budget"),
                )
            )
        if task == "psf__requests-2317":
            assert receipts["counts"] == {"format_rejected": 2}
        data[task] = dict(windows=checked, submit=receipts["counts"])
    assert sum(any(w["vacant"] for w in r["windows"]) for r in data.values()) >= 3
    root = (
        OLD_GEN.parent / BATCH / "OE/psf__requests-1142/episode/prepared/world/control/state.json"
    )
    state = read(root)
    audit_state = next(p["software"] for p in state["projects"].values() if "software" in p)[
        "membership_v247"
    ]["contract_v262"]
    marker, seq = next(
        (n, int(s))
        for s, j in audit_state["public_case_journals"].items()
        for n in j["failed"]
        if n == "@selection/68884cde48a026b56738"
    )
    group = dict(
        id="example",
        node_sequences={marker: seq, "path/test.py::real": seq},
        disposition=None,
        classification="uncompared",
    )
    view = regressions.rerun_targets([group], {"version_id": "v2"}, audit_state["tests"])
    assert [c["node"] for c in view["named_checks"]] == ["path/test.py::real"]
    assert (
        view["incomplete_selections"][0]["rerun_arguments"]["selection"]
        == audit_state["tests"][str(seq)]["selection"]
    )
    assert all(case["windows"][-1]["closing"] for case in data.values())
    return dict(counts=counts, seven=data, selection_control=view)


def main():
    audit = read(AUDIT)
    result = dict(
        provider_calls=0,
        openings=openings(audit["tasks"]),
        format_feedback=params(audit),
        closeout=observations(audit),
    )
    with TemporaryDirectory() as temp:
        result["sdk"] = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": pilot.stream.managed.workflow.install}
        )(
            Path(temp),
            graph_control=sdk,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=pilot.stream.managed.workflow.Execution,
        )
    dest = ROOT / "artifacts/osa-contract-repairs-v298/offline.json"
    save(dest, result)
    print(dest, result["openings"], result["closeout"]["counts"])


if __name__ == "__main__":
    main()
