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


def test_activity_hints_are_symmetric_and_never_upgrade_an_equal_assertion():
    from proworksim.software_public_call_activity import contrasts

    file = "example/operations.py"
    old = {file: "def process():\n    return 1\n\ndef removed():\n    return 2\n"}
    new = {file: "def process():\n    return 1\n\ndef removed():\n    return 3\n"}
    goal = {"activity_modules": ["example.operations"]}

    def trace(**calls):
        return dict(
            activity_complete=True,
            activity={"example.operations:" + line: number for line, number in calls.items()},
        )

    baseline = {"zero": trace(**{"1": 2, "4": 1}), "nonzero": trace(**{"1": 3, "4": 1})}
    candidate = {"zero": trace(), "nonzero": trace(**{"1": 3, "4": 1})}
    cases = [observed("zero", "target_passes_both"), observed("nonzero", "positive_control")]
    output = contrasts(goal, baseline, candidate, cases, old, new)
    assert [
        (
            r["function"],
            r["target_original"],
            r["target_candidate"],
            r["working_original"],
            r["working_candidate"],
        )
        for r in output
    ] == [("process", 2, 0, 3, 3)]
    assert cases[0]["evidence"] == "target_passes_both"
    candidate["zero"]["activity_complete"] = False
    assert not contrasts(goal, baseline, candidate, cases, old, new)


def test_old_receipts_and_identical_product_trees_cannot_establish_a_current_fix():
    cases = [observed("zero", "target_assertion_changed"), observed("positive", "positive_control")]
    r = receipt(cases)
    control = r["baseline_comparison"]["test_file_control"]
    control["repair_verification"].pop("revision")
    assert repair.assess([r], "candidate", GOAL, "original")["status"] == "open"
    control["repair_verification"]["revision"] = 2
    control["reference_tree"] = "candidate"
    assert repair.assess([r], "candidate", GOAL, "original")["status"] == "open"


def test_examples_follow_public_reexports_without_confusing_like_named_commands():
    from proworksim.software_public_probe_examples import usage_examples

    route = dict(module="demo.lint.run", callable="Run.__init__", option="--config")
    sources = {
        "demo/lint/__init__.py": "from .run import Run\n",
        "tests/test_right.py": "from demo.lint import Run as Go\ndef test_public():\n    Go(['--config', 'project.ini'])\n",
        "tests/test_wrong.py": "from demo.formatter import Run as Go\ndef test_other():\n    Go(['--config', 'project.ini'])\n",
    }
    assert [v["path"] for v in usage_examples(sources, route)] == ["tests/test_right.py"]


def test_empty_observed_scope_is_a_real_zero(tmp_path, monkeypatch):
    from proworksim.software_public_call_activity import edited_modules

    goal = dict(GOAL, activity_modules=["fixturecache"])
    spec = importlib.util.spec_from_file_location(
        "public_empty_runner", TOOLS / "public_test_execution_v175.py"
    )
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    observer = tmp_path / "empty_observer.py"
    observer.write_bytes(
        runner.helper_path().read_bytes()
        + b"\n_PWS_REPAIR_OBJECTIVE = "
        + repr(goal).encode()
        + b"\n"
        + (TOOLS / "public_test_repair_inputs.py").read_bytes()
    )
    monkeypatch.setattr(runner, "helper_path", lambda: observer)
    old_src = "def work(): return 'cold'\ndef lookup(mode): return work()\n"
    new_src = "def work(): return 'cold'\ndef lookup(mode): return 'warm' if mode==0 else work()\n"
    assert edited_modules(
        {"fixturecache.py": old_src}, {"fixturecache.py": new_src}, "fixturecache"
    ) == ["fixturecache"]
    old, original = run_pytest(tmp_path / "before", old_src, runner)
    new, fixed = run_pytest(tmp_path / "after", new_src, runner)
    fields = dict(
        nodes=original[0],
        errors=original[1],
        repair_inputs=repair.observed_inputs(old),
        source="original_code_with_candidate_tests",
    )
    report = repair.compare(
        goal,
        fields,
        new,
        fixed[0],
        {"test_behavior.py": SCRIPT, "fixturecache.py": new_src},
        {"test_behavior.py": SCRIPT, "fixturecache.py": old_src},
    )
    assert any(
        r["function"] == "work"
        and (
            r["target_original"],
            r["target_candidate"],
            r["working_original"],
            r["working_candidate"],
        )
        == (1, 0, 1, 1)
        for r in report["activity_contrasts"]
    )


def test_scoped_native_turns_reuse_permissions_and_end_after_one_revision():
    from contextlib import nullcontext
    from types import SimpleNamespace
    from proworksim import software_focused_public_check as focus
    from proworksim.software_public_test_assignment import concrete_view
    import json

    actor = "member_001"
    src = "tests/test_behavior.py"
    files = {src: SCRIPT}
    state = {"tests": {}}
    work = {"work_root": {"scope": ["R"], "completion": None, "children": []}}

    def target():
        return repair.digest(files)

    world = SimpleNamespace(
        repair_verification_goal=GOAL,
        audit_state=lambda: state,
        dynamic=lambda: dict(active_work={actor: "work_root"}, work=work),
        _editable_packages=lambda a: ["work_root"] if a == actor else [],
        org_current_identity=lambda a: {
            "source_reference": {"object_id": "member", "version_id": target()}
        },
        _tree_hash=lambda a, r: target(),
        _bundle=lambda a: (None, None, dict(files=files)),
        repair_verification=lambda a, ident, tid: dict(
            status="open",
            tree=target(),
            public_invocation="fixturecache.lookup",
            observed_parameter="mode",
            activity_contrasts=[
                dict(target_node=src + "::test_both_pass", working_node=src + "::test_control")
            ],
        ),
        store=SimpleNamespace(lock=nullcontext, load=lambda: state, save=lambda s: None),
    )
    tools = [
        {
            "type": "function",
            "function": {"name": k, "parameters": {"properties": {"path": {}, "text": {}}}},
        }
        for k in ("create_file", "write_file", "run_tests", "dynamic_status")
    ]
    shown = {"tools": tools}

    def response(tool, args):
        return {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {"id": "ID", "function": {"name": tool, "arguments": json.dumps(args)}}
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }

    text = "\n".join("def " + n + "():\n    assert True" for n in focus.NAMES)
    assert focus.offer(world, "member_002", shown) is None
    wire, first = focus.offer(world, actor, shown)
    assert [t["function"]["name"] for t in wire["tools"]] == ["create_file", "dynamic_status"]
    view, single = concrete_view((wire, first), world, actor)
    assert [t["function"]["name"] for t in view["tools"]] == ["create_file"]
    assert json.loads(view["messages"][1]["content"])["assigned_work_package"] == "work_root"
    assert concrete_view((view, single), world, actor) == (view, single)
    assert not state.get("public_check_focus")  # token counting cannot consume a turn.
    dest = first["case"]["path"]
    edit = response("create_file", {"path": dest, "text": text})
    assert focus.record(world, first, edit, "r1") is edit
    files[dest] = text
    _, test = focus.offer(world, actor, shown)
    assert test["stage"] == "run_tests"
    run = response("run_tests", {"selection": test["selection"]})
    focus.record(world, test, run, "r2")
    assert focus.offer(world, actor, shown) is None
    state["tests"]["1"] = dict(
        worker_id=actor, tree_hash=target(), selection=test["selection"], test_sequence=1
    )
    _, second = focus.offer(world, actor, shown)
    assert second["stage"] == "write_file"
    revised = text + "\n"
    focus.record(world, second, response("write_file", {"path": dest, "text": revised}), "r3")
    files[dest] = revised
    _, last = focus.offer(world, actor, shown)
    focus.record(world, last, run, "r4")
    assert focus.offer(world, actor, shown) is None

    state.clear()
    state["tests"] = {}
    files.pop(dest)
    declined = {"choices": [{"message": {"content": "I need a public example first."}}]}
    assert focus.record(world, single, declined, "decline") is declined
    assert focus.offer(world, actor, shown) is None
    state.clear()
    state["tests"] = {}
    unpublished = response("dynamic_status", {"target": "work_root"})
    rejected = focus.record(world, single, unpublished, "unpublished")
    assert not rejected["choices"][0]["message"].get("tool_calls")
    state.clear()
    state["tests"] = {}
    first = focus.offer(world, actor, shown)[1]
    invalid = response("create_file", {"path": "src/product.py", "text": text})
    out = focus.record(world, first, invalid, "invalid")
    assert (
        not out["choices"][0]["message"].get("tool_calls")
        and "tool_calls" in invalid["choices"][0]["message"]
    )
    assert focus.offer(world, actor, shown) is None
