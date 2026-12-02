"""Zero-provider admission tests through the same OpenHands worker and world as paid branches."""

import json, sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from proworksim import software_evidence_v262 as core
from proworksim import software_organization_patch_v262 as graph
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT = HERE.parents[1]
ART = ROOT / "artifacts/osa-contract-v262"
A, B, C = fixture.POOL
T = "work_root"
SCENES = ("third-member", "dependency", "final-integration")


def scenario(folder, scene):
    queue = {}
    log = []
    transitions = []
    wires = {}

    def scripted(member, wire):
        wires[member] = {t["function"]["name"] for t in wire["tools"]}
        return queue.pop(member, ("list_files", {}))

    def experiment(w, rt, root):
        core.configure_risks(
            w,
            {
                "requirements": [
                    {"id": "behavior", "exact_public_quote": "Make value 2"},
                    {"id": "regression", "exact_public_quote": "Preserve behavior"},
                ]
            },
        )
        w.freeze_worker_graph()

        def step(m, name, ok=True, **args):
            queue[m] = name, args
            for _ in range(25):
                rt.select_next()
                o = rt.step()
                if o["worker_id"] != m:
                    continue
                r = o.get("response") or {}
                if o.get("decision", {}).get("action") != name or r.get("ok") != ok:
                    raise AssertionError((name, ok, o.get("status"), o.get("reason"), r))
                v = r.get("result") or {}
                log.append(
                    dict(
                        member=m,
                        tool=name,
                        accepted=ok,
                        command=r["command_id"],
                        error=(r.get("error") or {}).get("message"),
                        **{
                            k: v[k]
                            for k in (
                                "patch_id",
                                "source_reference",
                                "delivery_id",
                                "conflict_count",
                                "reviewed_tasks",
                                "matches_delivery_candidate",
                                "strategy_request",
                                "final_validation",
                                "versioned_test",
                            )
                            if k in v
                        },
                    )
                )
                assert "assign_verification" not in wires[m] and (
                    m == A or "submit_integration" not in wires[m]
                )
                return v
            raise AssertionError(("scheduler", m))

        def change(ops, producer=A, receiver=B, candidate=None):
            s = graph.ctrl.public_state(
                w, rt, {"control": {"case": scene, "ordinal": len(transitions)}}, "O-DYNAMIC"
            )
            c = candidate or graph.candidate(ops, producer, receiver, "specified fixture product")
            k = graph.sha(ops)[:16]
            s["candidates"][k] = c
            proposal = fixture.answer(s, k)
            receipt = graph.activate(w, rt, s, proposal)
            assert (
                receipt["status"] == "CHANGE"
                and receipt["completed"] == ops
                and graph.activate(w, rt, s, proposal) == receipt
            )
            j = w.audit_state()["patch_journal"][s["decision_key"]]
            assert j["source"]["version"] + len(ops) == j["observed"]["version"]
            transitions.append(
                dict(
                    operations=ops,
                    source=j["source"]["version"],
                    target=j["observed"]["version"],
                    receipt=receipt["key"],
                )
            )

        def review(m, patch):
            step(m, "open_patch_review", patch_id=patch)
            r = step(m, "run_patch_review_tests", patch_id=patch)
            assert (
                r["versioned_test"]["patch_id"] == patch
                and r["versioned_test"]["execution_status"] == "PASSED"
            )
            return step(
                m,
                "org_review_patch",
                patch_id=patch,
                decision="accept",
                reason="Inspected this published version and executed its public test",
            )

        children = [
            {"task_id": t, "scope": [t], "description": t} for t in ("behavior", "regression")
        ]
        if scene == "third-member":
            request = step(
                B,
                "send_message",
                recipient=core.OSA,
                task_id=T,
                organization_request={
                    "blocker": "Current members are occupied",
                    "needed_change": "Assign an independent owner",
                    "expected_product": "tested behavior patch",
                },
            )
            assert request["strategy_request"]["status"] == "pending" and len(w.live_members()) == 2
            change(
                [
                    graph.op("JOIN", member=C),
                    graph.op("OWNER", member=C, task=T, role="implement"),
                    graph.op("LINK", member=C, peer=A, task=T),
                    graph.op("TURN", member=C),
                ],
                C,
                A,
            )
            assert len(rt.policies) == 3 and w._task(T)["owner"] == C
            step(C, "write_file", path="sample.py", text="value = 2\n")
            assert step(C, "run_tests")["versioned_test"]["execution_status"] == "PASSED"
            pid = step(C, "complete_work", task_id=T)["patch_id"]
            if sys.argv[2:] == ["integration-duty"]:
                c = next(
                    c
                    for c in graph.alternatives(w, rt, "O-DYNAMIC").values()
                    if c["operations"][0]["operation"] == "HANDOFF" and c["consumer"] == A
                )
                change(c["operations"], C, A, candidate=c)
            step(C, "handoff_patch", to_member=A, patch_id=pid, message="Adopt the checked patch")
            if sys.argv[2:] == ["integration-duty"]:
                change(
                    [
                        graph.op("INTEGRATE", member=A, task=T, role="integrate:" + pid),
                        graph.op("TURN", member=A),
                    ],
                    A,
                    C,
                )
            assert step(A, "integrate_patch", patch_id=pid)["conflict_count"] == 0
            step(A, "run_tests")
            final = step(A, "submit_integration", message="Exact integrated version")
            assert final["delivery_id"] and final["final_validation"]["stage"] == "SUBMITTED"
        else:
            change([graph.op("SPLIT", member=A, task=T, children=children)])
            ops = [
                graph.op("OWNER", member=B, task="regression", role="implement"),
                graph.op("LINK", member=A, peer=B, task="behavior"),
                graph.op("LINK", member=B, peer=A, task="regression"),
            ]
            if scene == "dependency":
                ops.append(graph.op("DEPEND", member=B, task="regression", upstream="behavior"))
            else:
                ops.extend(
                    [
                        graph.op("VERIFY", member=B, task="behavior", role="verify"),
                        graph.op("VERIFY", member=A, task="regression", role="verify"),
                    ]
                )
            ops.append(graph.op("TURN", member=A))
            change(ops)
            if scene == "dependency":
                step(B, "begin_work", False, task_id="regression")
            step(A, "write_file", path="sample.py", text="value = 2\n")
            step(A, "run_tests")
            p = step(A, "complete_work", task_id="behavior")["patch_id"]
            if scene == "dependency":
                step(B, "begin_work", False, task_id="regression")
            step(
                A,
                "handoff_patch",
                to_member=B,
                patch_id=p,
                message="Published exact upstream version",
            )
            if scene == "final-integration":
                review(B, p)
            step(B, "integrate_patch", patch_id=p)
            step(B, "begin_work", task_id="regression")
            if scene == "dependency":
                assert step(B, "run_tests")["passed"]
            else:
                step(B, "create_file", path="second.py", text="covered = True\n")
                tested = step(B, "run_tests")
                assert tested["matches_delivery_candidate"] is False
                registered = step(
                    B,
                    "record_public_check",
                    requirement_id="regression",
                    public_input="sample.value",
                    expected_result="2",
                    test_sequence=tested["versioned_test"]["test_sequence"],
                )
                assert registered["versioned_test"]["semantic_status"] == "UNVERIFIED"
                q = step(B, "complete_work", task_id="regression")["patch_id"]
                step(
                    B,
                    "handoff_patch",
                    to_member=A,
                    patch_id=q,
                    message="Combined version for integration",
                )
                review(A, q)
                step(A, "integrate_patch", patch_id=q)
                step(A, "submit_integration", False, message="No final integrator test yet")
                tested = step(A, "run_tests")["versioned_test"]
                final = step(A, "submit_integration", message="Submit the exact tested integration")
                assert (
                    final["final_validation"]["tree_hash"] == tested["tree_hash"]
                    and final["final_validation"]["exact_final_test"] == tested["test_sequence"]
                )
        return dict(scene=scene, steps=log, graph_patches=transitions, passed=True)

    return clone_function(fixture.exercise, {**vars(fixture), "install": core.install})(
        folder, graph_control=experiment, scripted_action=scripted, execution_factory=core.Execution
    )


if __name__ == "__main__":
    scene = sys.argv[1]
    if scene not in SCENES:
        raise SystemExit(2)
    with TemporaryDirectory() as tmp:
        data = scenario(Path(tmp), scene)
    target = (
        ART / "integration-duty"
        if sys.argv[2:] == ["integration-duty"]
        else ART / "release-controls"
        if sys.argv[2:] == ["final"]
        else ART
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / (scene + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    print(scene, len(data["steps"]), flush=True)
