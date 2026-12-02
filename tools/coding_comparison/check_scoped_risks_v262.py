"""A passed unrelated check or another workspace cannot close a scoped integration obligation."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from proworksim import software_evidence_v262 as core
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT = HERE.parents[1]
ACTOR = fixture.POOL[0]
NODE = "test_sample.py::test_value"


def exercise(root):
    queue = {}

    def choose(member, wire):
        return queue.pop(member, ("list_files", {}))

    def control(w, rt, folder):
        text = "The public value is 2; validate the integrated value."
        risks = [
            dict(kind="integration", requirement="behavior", quote=text, test_nodes=[NODE]),
            dict(
                kind="counterexample",
                requirement="behavior",
                quote=text,
                input="value",
                expected="2",
            ),
        ]
        core.configure_risks(
            w,
            {
                "requirements": [
                    {"id": "behavior", "exact_public_quote": text},
                    {"id": "regression", "exact_public_quote": "Keep previous behavior"},
                ],
                "review_risks": risks,
            },
        )
        w.freeze_worker_graph()

        def step(tool, **args):
            queue[ACTOR] = (tool, args)
            for _ in range(12):
                rt.select_next()
                out = rt.step()
                if out["worker_id"] == ACTOR:
                    assert out["decision"]["action"] == tool and out["response"]["ok"], out
                    return out["response"]["result"]
            raise AssertionError("Scheduled actor did not act")

        def coverage():
            return w._integration_coverage(w.org_current_identity(ACTOR), risks[0])

        step("begin_work", task_id="work_root")
        step("write_file", path="sample.py", text="value = 2\n")
        assert coverage()["missing"] == [NODE]
        test = step("run_tests")["versioned_test"]
        assert not coverage()["missing"]
        assert w._integration_coverage(w.org_current_identity(ACTOR), {"test_nodes": [NODE + "2"]})[
            "missing"
        ]
        claim = dict(
            requirement_id="behavior", expected_result="2", test_sequence=test["test_sequence"]
        )
        wrong = step("record_public_check", public_input="sample.value", **claim)["versioned_test"]
        assert wrong["semantic_status"] == "UNVERIFIED"
        right = step("record_public_check", public_input="value", **claim)["versioned_test"]
        assert right["semantic_status"] == "VERIFIED_FOR_RECORDED_CLAIM"
        assert w.final_validation(ACTOR)["verified_requirement_claims"] == ["behavior"]
        packages = w._action_delivery_checklist(ACTOR, core.PROJECT)["packages"]
        required = next(p for p in packages if "behavior" in p["scope"])
        assert "independent_requirement_counterexample" in required["missing"]
        assert "scoped_integration_test" not in required["missing"]
        step("write_file", path="sample.py", text="value = 2  # revised candidate\n")
        assert coverage()["missing"] == [NODE]
        assert w.final_validation(ACTOR)["semantic_status"] == "UNVERIFIED"
        return dict(
            positive_test_node=NODE,
            public_runner_status=test["execution_status"],
            tested_tree=test["tree_hash"],
            later_tree=w.final_validation(ACTOR)["tree_hash"],
            distinct_tree_invalidates=True,
            different_node_does_not_count=True,
            unsupported_claim=wrong["semantic_status"],
            supported_claim=right["semantic_status"],
            author_check_still_requires_independent_evidence=True,
        )

    harness = clone_function(fixture.exercise, {**vars(fixture), "install": core.install})
    return harness(
        root, graph_control=control, scripted_action=choose, execution_factory=core.Execution
    )


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        receipt = exercise(Path(folder))
    receipt["release_sha256"] = sha256(Path(core.__file__).read_bytes()).hexdigest()
    (ROOT / "artifacts/osa-contract-v262/scoped-risk-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n"
    )
    print(json.dumps(receipt))
