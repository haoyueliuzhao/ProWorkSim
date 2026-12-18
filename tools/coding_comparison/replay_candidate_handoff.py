"""Replay observed edits and public test receipts. Never use official results as runtime signals."""

from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_versions_v333 import CUTS, GEN, ROOT, restore, identity
from proworksim import software_candidate_history as h
from proworksim import software_coding_surface as coding
from proworksim import software_team_v328_3 as evidence
from proworksim import software_work_scope as scope
from proworksim.software_collaboration_v027 import _merge_file

A, B, C, D = [f"member_{i:03d}" for i in range(1, 5)]


def load(suffix):
    (path,) = GEN.glob("*" + suffix)
    ep = path / "episode"
    tree = json.loads((ep / "actor/initial-tree.json").read_bytes())
    steps = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
    return tree, steps


def args(steps, i):
    return steps[i - 1]["decision"]["arguments"]


def reply(steps, i):
    return steps[i - 1]["response"]["result"]


def edited(files, steps, i):
    k = args(steps, i)
    name = k["path"]
    assert files[name].count(k["old"]) == 1
    files[name] = files[name].replace(k["old"], k["new"], 1)


def audit_world(tree):
    state = dict(tests={})
    return SimpleNamespace(
        audit_state=lambda: state,
        _software=lambda: {"patches": {}},
        _conflicts=lambda actor: [],
        _bundle=lambda actor, baseline: (None, None, tree),
    )


def earlier():
    base, steps = load("11179")
    w = audit_world(base)
    files = base["files"].copy()
    for step in (82, 104):
        edited(files, steps, step)
        r = reply(steps, step)
        assert identity(files) == r["files_sha256"]
        h.record(w, B, dict(base, files=files, included_patch_ids=[]), r["paths"], r)
    for step in (83, 125):
        test = reply(steps, step)["versioned_test"]
        w.audit_state()["tests"][str(test["test_sequence"])] = test
    info = h.inventory(w, B, True)
    saved = info["alternatives"][0]
    assert saved["version"] == "v4" and saved["checks"][-1]["result"] == "PASSED"
    assert not h.inventory(w, A, True)
    return dict(current=info["current"], earlier=saved, private_history_visible_to_signer=False)


def conflict():
    tree, steps = load("7233")
    left = tree["files"].copy()
    right = tree["files"].copy()
    for step in (73, 81):
        edited(left, steps, step)
    edited(right, steps, 82)
    path = "xarray/core/rolling.py"
    body, conflicted = _merge_file(tree["files"][path], left[path], right[path])
    assert conflicted
    merged = tree["files"].copy()
    merged[path] = body
    for step in (12, 44):
        k = args(steps, step)
        merged[k["path"]] = k["text"]
    edited(merged, steps, 49)
    assert identity(merged) == reply(steps, 98)["files_sha256"]
    assert h.resolve_text(body, "incoming") == right[path]
    assert h.resolve_text(body, "local") == left[path]
    blocked = scope.scope_conflict(
        None, "partner_implementation", C, args(steps, 57)["file_scope"]["paths"]
    )
    assert blocked and "Workspace IDs" in blocked
    return dict(
        source_step=98,
        verified_original_conflict=True,
        local_matches=True,
        incoming_matches=True,
        comparison_scope=path,
        invalid_file_grant=blocked,
        whole_tree_rescored=False,
    )


def changed_test():
    base, steps = load("11141")
    files = base["files"].copy()
    edited(files, steps, 36)
    first = reply(steps, 79)["versioned_test"]
    second = reply(steps, 81)["versioned_test"]
    assert first["executed_case_count"] == second["executed_case_count"] == 1
    assert first["selection"] == second["selection"]
    node = first["named_failures"][0]["node"]
    seq = str(first["test_sequence"])
    journals = {
        seq: dict(
            failed={node: dict(sequence=first["test_sequence"], classification="regression")}
        ),
        str(second["test_sequence"]): dict(passed=[node]),
    }
    old = evidence.evidence([first, second], journals, A, second)
    for receipt in (first, second):
        if receipt is second:
            edited(files, steps, 66)
        assert identity(files) == receipt["files_sha256"]
        receipt["test_basis"] = h.test_basis(
            dict(base, files=files), base, receipt["selected_files"]
        )
    new = evidence.evidence([first, second], journals, A, second)
    assert not old["risks"] and new["risks"][0]["test_change"]
    return dict(
        node=node,
        steps=[79, 81],
        prior_risks=old["total_risks"],
        retained=new["risks"][0]["sequence"],
        note="Rebuilt named-case journal from same single-case public selection.",
    )


def release():
    task = next(t for t in CUTS if t.endswith("25232"))
    _, meta = restore(task)
    path = GEN / task
    calls = [
        c for c in json.loads((path / "local-calls.json").read_bytes()) if c["role"] == "worker"
    ]
    steps = json.loads((path / "episode/boundary.json").read_bytes())["outcomes"]
    assert any(not h.test_asset(p) for p in meta["paths"])
    publication = []
    for step in (176, 177, 178):
        c = calls[step - 1]
        assert c["member"] == B
        wire = json.loads((path / "episode/api" / c["request"] / "http_request.raw").read_bytes())
        names = {t["function"]["name"] for t in wire["tools"]}
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        assert ctx["workspace"]["version"] == reply(steps, 175)["source_reference"]
        prior = ctx["next_choice"]
        h.release_prompt(ctx, dict(kind="non_test_changes"), names)
        assert "fix_patch" in names and ctx["next_choice"] != prior
        publication.append(step)
    _, negative = load("7454")
    assert h.test_asset(args(negative, 101)["path"])
    return dict(
        available=publication,
        current=meta["version"],
        test_only_control="Sphinx-7454 step 101",
        new_action_predicted=False,
    )


if __name__ == "__main__":
    out = ROOT / "artifacts" / coding.VERSION
    out.mkdir(exist_ok=True)
    result = dict(
        scope="Historical public and file controls only. No model run, no new official grade.",
        earlier=earlier(),
        conflict=conflict(),
        changed_test=changed_test(),
        release=release(),
    )
    (out / "historical.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
