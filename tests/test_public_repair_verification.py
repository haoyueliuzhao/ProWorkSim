"""Paired public observations remain bound to the input, named test, original product and final tree."""

import importlib.util
import os
from pathlib import Path
import sys

import pytest

from proworksim import software_public_regressions as regressions
from proworksim import software_repair_verification as repair

TOOLS = Path(__file__).resolve().parents[1] / "tools"
GOAL = repair.objective(
    {
        "requirements": [
            {
                "id": "R",
                "exact_public_quote": "lookup(0) should return warm; other modes still return cold.",
            }
        ],
        "repair_verification": {
            "requirement": "R",
            "public_entry": "lookup",
            "target": "0",
            "control": "different",
            "route": {"module": "fixturecache", "callable": "lookup", "parameter": "mode"},
        },
    }
)
SCRIPT = """
import fixturecache
def test_target():
    assert fixturecache.lookup(0) == "warm"
def test_control():
    assert fixturecache.lookup(2) == "cold"
def test_unrelated():
    assert "warm" != "cold"
def test_both_pass():
    assert isinstance(fixturecache.lookup(0), str)
def test_vacuous_positive():
    fixturecache.lookup(2)
    assert True
def test_skips_assertion_on_candidate():
    value = fixturecache.lookup(0)
    if value == "cold":
        assert value == "warm"
def test_unexecuted_positive():
    value = fixturecache.lookup(2)
    if value != "cold":
        assert value == "cold"
"""


def run_pytest(tmp, product, core):
    tmp.mkdir()
    (tmp / "fixturecache.py").write_text(product)
    (tmp / "test_behavior.py").write_text(SCRIPT)
    vals = core.execute_public_entry(
        {"argv": [sys.executable, "-m", "pytest", "-q", "test_behavior.py"]},
        root=tmp,
        environment={
            **os.environ,
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONPATH": str(Path(pytest.__file__).resolve().parent.parent)
            + os.pathsep
            + str(tmp),
        },
        timeout_seconds=25,
    )
    raw = {
        "execution": dict(
            vals,
            executed=True,
            hidden_evaluator=False,
            stdout_sha256=vals["output_sha256"],
            source_reference={"object_id": "w", "version_id": tmp.name},
        ),
        "groups": {"public_repository_tests": {"output": vals["output"]}},
    }
    return raw, regressions.case_facts(raw, {"test_behavior.py": SCRIPT})


def test_generic_public_api_pair(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "repair_public_runner", TOOLS / "public_test_execution_v175.py"
    )
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    observer = tmp_path / "public_observer.py"
    observer.write_bytes(
        runner.helper_path().read_bytes()
        + b"\n_PWS_REPAIR_OBJECTIVE = "
        + repr(GOAL).encode()
        + b"\n"
        + (TOOLS / "public_test_repair_inputs.py").read_bytes()
    )
    monkeypatch.setattr(runner, "helper_path", lambda: observer)
    old, original = run_pytest(tmp_path / "original", "def lookup(mode): return 'cold'\n", runner)
    new, fixed = run_pytest(
        tmp_path / "candidate",
        "def lookup(mode): return 'warm' if mode == 0 else 'cold'\n",
        runner,
    )
    before = dict(
        nodes=original[0],
        errors=original[1],
        repair_inputs=repair.observed_inputs(old),
        source="original_code_with_candidate_tests",
    )
    evidence = repair.compare(GOAL, before, new, fixed[0], {"test_behavior.py": SCRIPT})
    assert {x["node"].partition("::")[2]: x["evidence"] for x in evidence["cases"]} == {
        "test_target": "target_assertion_changed",
        "test_control": "positive_control",
        "test_unrelated": "unbound_input",
        "test_both_pass": "target_passes_both",
        "test_vacuous_positive": "control_not_demonstrated",
        "test_unexecuted_positive": "control_not_demonstrated",
        "test_skips_assertion_on_candidate": "target_not_demonstrated",
    }
    original_error = before["errors"]["test_behavior.py::test_target"]
    original_error["phase"] = "setup"
    assert all(
        x["evidence"] != "target_assertion_changed"
        for x in repair.compare(GOAL, before, new, fixed[0], {"test_behavior.py": SCRIPT})["cases"]
    )


def receipt(cases, tree="candidate", base="original", seq=1):
    return dict(
        tree_hash=tree,
        test_sequence=seq,
        selection={"node": "test"},
        baseline_comparison=dict(
            baseline_tree=base,
            candidate_tree=tree,
            selection={"node": "test"},
            test_file_control=dict(
                status="compared",
                reference_tree="overlay",
                comparison_id="ref",
                changed_definitions={"passes_on_both": 1},
                repair_verification=dict(revision=2, objective=GOAL["id"], cases=cases),
            ),
        ),
    )


def observed(node, status):
    return dict(node=node, evidence=status)


def test_independent_control_and_same_version():
    target = observed("target", "target_assertion_changed")
    control = observed("positive", "positive_control")
    good = receipt([target])
    positive = receipt([control], seq=2)

    def assess(rows):
        return repair.assess(rows, "candidate", GOAL, "original")["status"]

    assert assess([good, positive]) == "demonstrated"
    assert assess([good]) == "open"
    assert assess([good, receipt([control], tree="colleague-v1")]) == "open"
    assert assess([good, receipt([control], base="another-baseline")]) == "open"
    assert assess([good, positive, receipt([observed("target", "target_passes_both")])]) == "open"
    assert assess([positive, receipt([observed("positive", "target_assertion_changed")])]) == "open"
    different = receipt([target, control])
    different["selection"] = {"node": "another"}
    assert assess([different]) == "open"


def test_fixture_overlay_preserves_original_product():
    original = {
        "files": {
            "src/app.py": "old",
            "tests/fixtures/a": "old",
            "tests/obsolete": "gone",
            "test_s.py": "old",
        }
    }
    candidate = {
        "src/app.py": "new",
        "tests/fixtures/a": "new",
        "tests/more": "extra",
        "test_s.py": "new",
    }
    original["entry_metadata"] = {p: {"kind": "file"} for p in original["files"]}
    metadata = {p: {"kind": "file"} for p in candidate}
    files, meta, assets = regressions.original_with_test_assets(
        original, candidate, metadata, ["test_s.py"]
    )
    assert files == dict(candidate, **{"src/app.py": "old"})
    assert set(meta) == set(files) and assets["removed"] == ["tests/obsolete"]
    metadata["tests/more"] = {"kind": "symlink"}
    with pytest.raises(ValueError):
        regressions.original_with_test_assets(original, candidate, metadata, ["test_s.py"])


def test_nominal_green_and_missing_original_never_certify_a_fix():
    r = receipt([])
    assert repair.public_assessment([r], "candidate")["status"] == "regression_only"
    r["baseline_comparison"]["test_file_control"]["status"] = "reference_unavailable"
    assert repair.public_assessment([r], "candidate") is None
    assert repair.assess([r], "candidate", GOAL, "original")["status"] == "open"
    assert repair.objective({"requirements": []}) is None
