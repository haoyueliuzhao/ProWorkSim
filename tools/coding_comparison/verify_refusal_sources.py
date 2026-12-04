"""Reproduce the six native guards behind historical unspecified or generic codes, without rewriting old receipts."""

from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, read, save
from verify_coordination_observer import ART
from proworksim import software_organization_v038 as org
from proworksim import software_benchmark_world_v054 as workspace
from proworksim.harness_port import HarnessPort
from proworksim.software_public_actions import public_action
from proworksim.software_public_requirement_evidence_v221 import bind_check
from proworksim.tool_outcomes import ToolRejection, rejection_error


def run():
    counts = Counter()
    source = {}
    predictions = read(ART / "predictions.json")
    archives = {}
    for w in read(ART / "protocol.json")["historical"]:
        for p in predictions[w["id"]]["projections"]:
            if p["after"] not in {"harness_tool_rejected", "unclassified_exception"}:
                continue
            path = w["source"]
            if path not in archives:
                archives[path] = read(ROOT / path)["outcomes"]
            raw = archives[path][int(p["id"][1:]) - 1]
            key = raw["response"]["error"]["message"]
            counts[key] += 1
            source.setdefault(key, dict(original_code=p["after"], source=path, event=p["id"]))
    world = SimpleNamespace(
        state={"software_events": [dict(kind="edit", sequence=1, actor_id="other")]}
    )
    rejectors = [
        (
            "unknown_work_event",
            lambda: org.SoftwareCollaborationWorld._action_read_work_event(
                world, "actor", "project", 2
            ),
        ),
        (
            "work_event_not_visible",
            lambda: org.SoftwareCollaborationWorld._action_read_work_event(
                world, "actor", "project", 1
            ),
        ),
        (
            "unknown_public_requirement",
            lambda: bind_check(
                actor="actor",
                requirement_id="missing",
                requirements={"real"},
                test_event={},
                check_path="",
                source_files={},
                public_input="",
                expected_result="",
            ),
        ),
        (
            "unchanged_workspace_edit",
            lambda: workspace.SoftwareCollaborationWorld._save_edit(
                world, "actor", {}, None, {}, {}, operation="replace", paths=["x"]
            ),
        ),
    ]
    replies = []
    for code, invoke in rejectors:
        try:
            invoke()
        except ToolRejection as exc:
            replies.append((code, dict(ok=False, error=rejection_error(exc))))
        else:
            raise AssertionError("Native guard did not reject the control")
    port = HarnessPort(
        SimpleNamespace(tools=lambda: []),
        "actor",
        project_id="project",
        public_sink=lambda *a: None,
        world_sink=lambda *a: None,
        harness_sink=lambda *a: None,
    )
    port.tools()
    for tool, maximum, more in (("work_note", 2000, {}), ("work_todo", 500, {"status": "open"})):
        result = port.call(
            tool, key="probe", text="x" * (maximum + 1), request_key=tool, association=None, **more
        )
        assert (
            result["error"]["code"] == "harness_tool_rejected" and result["world_effect"] is False
        )
        replies.append(
            ({"work_note": "private_note_limit", "work_todo": "private_todo_limit"}[tool], result)
        )
    rows = []
    for expected, reply in replies:
        fact = public_action(dict(worker_id="actor", response=reply), 1)
        assert fact["error"] == expected and fact["error_source"] == "response.error.rejection.code"
        message = reply["error"]["message"]
        rows.append(
            dict(
                historical_public_message=message,
                archived_occurrences=counts[message],
                first_archived_example=source[message],
                current_native_code=fact["error"],
                current_category=fact["rejection_category"],
            )
        )
    if sum(x["archived_occurrences"] for x in rows) != sum(counts.values()):
        raise ValueError("Historical generic reasons without a matching native source control")
    save(
        ART / "final/native-rejection-sources.json",
        dict(
            controls=rows,
            historical_outcomes_changed=0,
            model_calls=0,
            native_public_projection_verified=True,
        ),
    )


def replay_current():
    from confirm_scoped_refusals import OUT, PLAN, native_actions, predict
    from validate_coordination_transfer import PLAN as second

    previous = read(ART / "protocol.json")
    windows = (
        previous["historical"] + previous["fresh"] + read(second)["fresh"] + read(PLAN)["fresh"]
    )
    expected = {
        row["id"]: row["alerts"] for row in read(OUT / "final-audit.json")["relevant_windows"]
    }
    cases = {}
    changes = []

    def identities(alerts):
        return [(a["id"], a["step"], a["pattern"], a["observed"]) for a in alerts]

    for w in windows:
        if w["source"] not in cases:
            cases[w["source"]] = native_actions(w)
        values = cases[w["source"]][w["first"] - 1 : w["last"]]
        facts = [public_action(x, n) for n, x in enumerate(values, w["first"])]
        if identities(predict(facts)["alerts"]) != identities(expected.get(w["id"], [])):
            changes.append(w["id"])
    save(
        OUT / "deployed-replay.json",
        dict(
            windows=len(windows),
            changed=changes,
            compared="Every emitted alert's ID, issue scope, anchor receipts, and first available step; earlier frozen records are read-only.",
        ),
    )
    if changes:
        raise ValueError("Audited and deployed alerts differ")


if __name__ == "__main__":
    run()
    replay_current()
