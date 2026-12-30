"""Offline regressions for the changing OSA menu and pre-reassignment receipts."""

import pytest
from pydantic import ValidationError
from proworksim_coding import handoff, pool
from proworksim_coding.temporal import Timeline


def team():
    t = Timeline(dict(base_tree="base", gap_assignment=True, requirements={"R1": "public"}))
    t.package = {"A": "root"}
    t.current = {"A": "base"}
    t.parked = {}
    t.plan = {"work": {}}
    t.registry = {"items": {}}
    return t


def test_live_menu_is_the_action_contract():
    t = team()
    for left in (0, 5000000):
        menu = pool.registry(t, left)
        prompt = pool.wire(menu, {"pending_returns": []})
        text = prompt["messages"][0]["content"]
        assert [x["function"]["name"] for x in prompt["tools"]] == list(menu)
        assert ("ADD_MEMBER" in text) == bool(left)
        assert "REVISE_ASSIGNMENT" not in text
        for item in prompt["tools"]:
            f = item["function"]
            assert f["parameters"] == pool.rendered(menu[f["name"]].schema)
            assert "\n" + f["name"] + " " in text
        assert menu["KEEP"].apply(t, menu["KEEP"].schema(reason="ok").model_dump()) == (None, [])
    add = menu["ADD_MEMBER"].schema
    fields = prompt["tools"][-1]["function"]["parameters"]["properties"]["assignments"]["items"][
        "properties"
    ]
    for field in ("job", "input_case", "need"):
        for opt in fields[field]["enum"]:
            assert opt in text
            add(
                assignments=[
                    dict(
                        {"job": "boundary", "need": "independent", "input_case": "issue"},
                        **{field: opt},
                    )
                ]
            )
        with pytest.raises(ValidationError):
            add(
                assignments=[
                    dict(
                        {"job": "boundary", "need": "independent", "input_case": "issue"},
                        **{field: "unknown"},
                    )
                ]
            )


def test_private_and_unused_material_is_not_adoption():
    t = team()
    t.current["B"] = "peer"
    t.package["B"] = "old"
    t.registry["items"]["P"] = {"author": "B", "package": "old"}
    t.messages["F1"] = dict(author="B", recipient="A", package="old", artifact="P")
    t.emit("independent_inspection", "B", text="PRIVATE")
    t.emit("check_result", "B", tests=2, target="suite", status="failed")
    assert handoff.preview(t)[0]["last_receipt"] == 2
    handoff.preserve(t, "B", "old", "reassign")
    t.package["B"] = "new"
    assert not handoff.preview(t)
    shown = handoff.receipts(t)
    assert len(shown) == 1 and not shown[0]["same_as_owner"] and "PRIVATE" not in str(shown)
    t.emit("context_presented", "A", visible_evidence_ids=["E2"])
    assert not handoff.receipts(t)
    handoff.close(t)
    assert t.events[-1]["work_package"] == "old"
    assert t.events[-1]["items"] == dict(
        E1="not_presented",
        E2="presented_use_unknown",
        P="retained_without_presentation",
        F1="not_presented",
    )


def test_experience_trace_matches_request_and_new_work(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from evidence_v376 import join, rates

    t = team()
    t.package["B"] = "p"
    win = t.emit("decision_window", "controller", matched_ids=["C1", "C2"], experience_ids=["C1"])
    dec = t.emit(
        "partner_decision",
        "OSA",
        source=win,
        request="u",
        schema_hash="s",
        prompt_version="v",
        operation="ADD_MEMBER",
        experience_ids=["C1"],
    )
    t.emit(
        "organization_result",
        "controller",
        source=dec,
        operation="ADD_MEMBER",
        members=["B"],
        bindings={"B": "p"},
        status="activated",
    )
    t.emit("action", "B")
    t.emit("send", "B", "A", finding="F1")
    t.emit("context_presented", "A", request="a")
    t.emit("action", "B", package="replacement")
    requests = {
        "u": dict(schema="s", version="v", experience=["C1"]),
        "a": dict(agent="A", visible=["F1"]),
    }
    terminal = dict(finished=True, explicit_finish=True, tokens=50)
    z = join(t.events, requests, terminal)
    assert z["decisions"][0]["worker_actions"] == [4]
    assert z["decisions"][0]["evidence"] == [5]
    assert z["findings"][0]["presented"] == 6 and z["findings"][0]["usage"] is None
    with pytest.raises(ValueError):
        rates(z["findings"])
    requests["u"]["experience"] = ["C2"]
    with pytest.raises(ValueError):
        join(t.events, requests, terminal)
    r = rates([dict(effective=True, timely=False, presented=3, usage=None), dict(effective=None)])
    assert r["complement"]["denominator"] == 2 and r["timely"]["confirmed"] == 0
    assert r["use"]["unknown"] == 1 and r["closure"]["denominator"] == 0


def test_only_retry_unstarted_git(monkeypatch):
    import subprocess
    from unittest.mock import patch
    from proworksim_coding import worker

    with (
        patch.object(worker.time, "sleep"),
        patch.object(
            worker.subprocess, "check_output", side_effect=[BlockingIOError(11, "busy"), b"done"]
        ) as started,
    ):
        assert worker.git("write-tree") == b"done"
        assert started.call_count == 2
    with patch.object(
        worker.subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "git")
    ) as failed:
        with pytest.raises(subprocess.CalledProcessError):
            worker.git("write-tree")
        assert failed.call_count == 1


def test_shell_execution_does_not_prove_version_comparison():
    from types import SimpleNamespace

    out = handoff.terminal_receipt(
        SimpleNamespace(base_tree="base", image="image"),
        "cd /app && make test | head",
        dict(initial_observation=[dict(exit_code=0)], before="v1", after="v1"),
    )
    assert not out["paired"] and out["status"] == "exit_only" and out["collected_cases"] is None
