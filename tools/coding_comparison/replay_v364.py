"""Replay public inputs and tool outputs only. No model calls or historical score access."""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v363 import base  # noqa: E402
from proworksim_coding import (  # noqa: E402
    evidence,
    public_checks,
    pool,
    pool_feedback,
    independence,
    incident_response,
)
from proworksim_coding.temporal import Timeline  # noqa: E402

OLD = base.DATA / "runs/local-v363/generation/D"
ART = base.CODE / "artifacts/local-v364"


def read(path):
    return json.loads(path.read_bytes())


def task(folder):
    public = base.public_task(base.CODE / "artifacts/local-v363/panel.json", folder.name)
    t = Timeline(
        dict(
            public,
            flow=True,
            pool="D",
            panel3562="A1",
            trial356=True,
            sfd="pool",
            structured=True,
            contract_v354=True,
            four_views=True,
            evidence_arm="pair",
        )
    )
    pool.opening(t)
    return t


def actions(folder, events, ids):
    """Join each recorded action to its own tool result, never to a later test."""
    wanted = {r: e for e in events if e["event_id"] in ids for r in e["requests"]}
    matched = {}
    for f in (folder / "calls/A").glob("*/response.json"):
        data = read(f)
        if data["id"] not in wanted:
            continue
        for c in data["choices"][0]["message"].get("tool_calls") or []:
            fn = c["function"]
            if fn["name"] in ("terminal", "public_test"):
                matched[c["id"]] = (wanted[data["id"]], json.loads(fn["arguments"]))
    found = {}
    for f in sorted((folder / "calls/A").glob("*/request.json"), key=lambda p: p.stat().st_mtime):
        for msg in read(f)["messages"]:
            if msg["role"] != "tool" or msg.get("tool_call_id") not in matched:
                continue
            e, args = matched[msg["tool_call_id"]]
            body = msg["content"]
            found.setdefault(
                e["event_id"], (args, body if isinstance(body, str) else body[0]["text"])
            )
    assert set(found) == set(ids)
    return found


def replay_feedback(folder, ids):
    ev = read(folder / "timeline.json")
    t = task(folder)
    entry = t.task["public_tests"]
    observations = actions(folder, ev, ids)
    checks = {}
    warnings = []
    for e in ev:
        if e["actor"] != "A" or e["event_type"] != "action":
            continue
        i = e["event_id"]
        tree = e["project_version"]
        t.current["A"] = tree
        t.last_action["A"] = t.emit("action", "A", tools=e["tools"], archive_event=i)
        if i not in observations:
            continue
        args, text = observations[i]
        if e["tools"] == ["terminal"]:
            command = args["command"]
            obs = dict(
                output=text[:3000],
                output_tail=text[-3000:],
                exit_code=e["exit_codes"][0],
                tool="terminal",
            )
            before = evidence.check_result(command, obs, tree, tree, entry)
            check = evidence.terminal_blocker(before, command, obs, entry)
            miss = pool_feedback.search_miss(
                command, dict(before=tree, after=tree, initial_observation=[obs], check=check)
            )
            if miss:
                pool_feedback.observe(t, "A", dict(search_miss=miss))
                if t.events[-1]["event_type"] == "repeated_no_progress":
                    assert "repeated_no_progress" in {
                        x["kind"] for x in pool.triggers(t, 4000000).values()
                    }
                    warnings.append(dict(original_action=i, count=t.events[-1]["count"]))
                continue
        else:
            shown = json.loads(text)
            assert not shown["executed"]
            record, _ = public_checks.check_public(
                entry,
                t.task["base_tree"],
                tree,
                args["mode"],
                args["target"],
                [a["target"] for a in shown["available"]],
            )
            check = evidence.structured_check(record, entry, tree, tree)
        if check is None:
            assert args["command"].startswith("grep")
            continue
        t.emit(
            "check_result",
            "A",
            tree=tree,
            status=check["status"],
            test_target=check.get("target"),
            tests=check["tests"],
            available=check.get("available", []),
            exit_code=check["exit_code"],
            load_failure=check.get("load_failure"),
            probe_failure=check.get("probe_failure"),
        )
        incident_response.record(t, "A", dict(check=check, status="paused"))
        assert not evidence.check_feedback(check)["counted"]
        checks[i] = pool_feedback.summary(t)["blocked_attempts"][-1]
    return dict(receipts=checks, alerts=warnings)


def historical_assignment_surface():
    old = read(base.CODE / "artifacts/local-v363/loss-audit.json")["actual_worker_exposure"]
    attempted = 0
    for iid, row in old.items():
        t = task(OLD / iid)
        spec = pool.registry(t, 5000000)["ADD_MEMBER"].schema
        for e in row["expectations"]:
            # Test the archived strings at both possible injection points.
            baseline = dict(input_case="issue", product="diagnosis", question="cause")
            for k in ("expected_observation", "question", "input_case"):
                try:
                    spec.model_validate(dict(assignments=[dict(baseline, **{k: e["prediction"]})]))
                except ValueError:
                    pass
                else:
                    raise AssertionError("free-form outcome accepted")
            clean = spec.model_validate(dict(assignments=[dict(baseline, reason=e["prediction"])]))
            work, _ = pool.add(t, clean.model_dump())
            assert e["prediction"] not in json.dumps(work)
            attempted += 1
    return attempted


def bindings(folder, after, focus):
    # A controlled assignment against the archived owner tree. Do not impute a historical decision.
    t = task(folder)
    src = read(folder / "timeline.json")[after - 1]
    assert src["event_type"] == "produced" and src["actor"] == "A"
    t.current["A"] = src["project_version"]
    work, _ = pool.add(
        t, dict(assignments=[dict(product="diagnosis", input_case="issue", question=focus)])
    )
    t.graph(pool.compile_plan(t, work), 2)
    assert not independence.routes(t, "A", [])
    t.emit("independent_inspection", "B")
    assert independence.routes(t, "A", []) == ["B"]
    return dict(
        candidate=src["project_version"],
        focus=focus,
        initially_private=True,
        eligible_after_inspection=True,
    )


def history(folder):
    # Last saved boundary, never an oracle input to the running team.
    from proworksim_coding.flow_runtime import restore

    t, _, _ = restore(read(folder / "inflight.json"))
    view = pool_feedback.summary(t, viewer="A")
    assert [x["id"] for x in view["candidates"]] == ["V124", "V220", "V357"]
    assert {x["id"]: bool(x["current"]) for x in view["candidates"]} == {
        "V124": False,
        "V220": False,
        "V357": True,
    }
    early, _, latest = view["candidates"]
    assert any("None" in x["claim"] for x in early["claims_by_sender_checkout"])
    assert any(
        "True" in x["claim"] or "True" in x.get("latest", {}).get("claim", "")
        for x in latest["claims_by_sender_checkout"]
    )
    return [
        dict(
            id=x["id"],
            current=x["current"],
            claim_ids=[r["id"] for r in x["claims_by_sender_checkout"]],
            targets=[r["target"] for r in x["counted_checks"]],
        )
        for x in view["candidates"]
    ]


def sdk_proof(folder):
    from collections import Counter

    term = read(folder / "terminal.json")
    events = read(folder / "timeline.json")
    restored = [x for x in events if x["event_type"] == "restored_from"]
    roles = {x["actor"] for x in events if x["event_type"] == "assigned"}
    assert term["finished"] and not term["empty_candidate"]
    claims = Counter(e["status"] for e in events if e["event_type"] == "assignment_result")
    incoming = [e for e in events if e["event_type"] == "pool_input"]
    controls = dict(
        source=folder.name,
        members=sorted(roles),
        scripted=True,
        model_calls=0,
        finished=term["finished"],
        unread=term["unread"],
        inspections=sorted(
            {x["actor"] for x in events if x["event_type"] == "independent_inspection"}
        ),
        accepted=Counter(
            x["operation"]
            for x in events
            if x["event_type"] == "partner_decision" and x["status"] == "accepted"
        ),
        handoff_events=[x["event_id"] for x in incoming],
        results=claims,
        bindings_closed_by_transfer=sum(e.get("reason") == "input_rebound" for e in events),
    )
    if restored:
        boundary = read(folder.with_name(folder.name.removesuffix("-continued")) / "consumed.json")
        prefix = boundary["timeline"]["events"]
        assert prefix == events[: len(prefix)]
        checks = [
            (x["event_id"], x.get("result", x).get("available"))
            for x in events
            if x["event_type"] in ("artifact_review", "check_result")
            and x["status"] == "invalid_target"
        ]
        assert len(checks) == 2 and all(c for _, c in checks)
        previous = next(
            x
            for x in events[restored[0]["event_id"] :]
            if x["event_type"] == "action" and x["actor"] == "A"
        )
        assert previous["exit_codes"] == [0]
        controls.update(
            restored=sorted(boundary["states"]),
            previous_tree_read=previous["event_id"],
            rejected_test_selections=checks,
        )
    return controls


if __name__ == "__main__":
    paths = {k: next(OLD.glob("*" + k)) for k in ("15599", "15875", "11815")}
    grep = next(
        x["repeated_grep"]["actions"]
        for x in read(base.CODE / "artifacts/local-v363/loss-audit.json")["trials"]
        if "repeated_grep" in x
    )
    samples = {
        "15599": [78, 83, 124, *grep],
        "15875": [137, 241, 479, 715, 840],
        "11815": [781, 806],
    }
    results = {k: replay_feedback(paths[k], ids) for k, ids in samples.items()}
    mod = results["15599"]
    assert mod["receipts"][78]["setup"]["module"] == "pytest"
    assert mod["receipts"][83]["status"] == "no_cases"
    assert mod["receipts"][124]["available"] == ["sympy/core/tests/test_arit.py"]
    assert results["11815"]["receipts"][781]["probe"] == "printed_failure_marker"
    assert results["11815"]["receipts"][806]["probe"] == "SyntaxError"
    assert mod["alerts"] and mod["alerts"][0]["original_action"] < 367
    output = dict(
        scope="Offline projections of public observations. No model, grading, or outcome changes. Row event IDs inside receipts are local to replay. Dictionary keys are archived actions.",
        expectations_tested=historical_assignment_surface(),
        feedback=results,
        owner_versions=history(paths["15875"]),
        binding_probes=[
            bindings(paths["11815"], 646, "compatibility"),
            bindings(paths["15599"], 68, "cause"),
        ],
    )
    ART.mkdir(exist_ok=True)
    (ART / "replay.json").write_text(json.dumps(output, indent=2) + "\n")
    if len(sys.argv) > 1:
        controls = {
            arm: sdk_proof(Path(folder))
            for arm, folder in zip(("S", "F3", "D"), sys.argv[1:], strict=True)
        }
        assert controls["D"]["restored"] == ["A", "B", "C", "D"]
        assert all(not c["bindings_closed_by_transfer"] for c in controls.values())
        (ART / "sdk.json").write_text(json.dumps(controls, indent=2) + "\n")
    print(output["expectations_tested"], mod["alerts"], output["owner_versions"])
