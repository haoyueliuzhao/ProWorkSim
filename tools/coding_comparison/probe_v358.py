"""Local OSA-only wire control. Replay the SDK fixture up to its first public draft; no grades."""

# ruff: noqa: E402
from copy import deepcopy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from check_v35611 import task
from proworksim_coding import structured, partner_policy
from proworksim_coding.temporal import Timeline
from proworksim_coding.model import Local


def prefix(folder):
    t = Timeline(
        dict(
            task("django__django-11880", "D"),
            flow=True,
            verification=True,
            unified=True,
            arm="K",
            four_views=True,
            structured=True,
        )
    )
    structured.base.opening(t)
    data = json.loads((folder / "timeline.json").read_bytes())
    for row in data[4:]:
        if row["event_type"] == "decision_window":
            break
        m = row["actor"]
        t.events.append(row)
        t.clock = row["observed_time"]
        if row["event_type"] == "action":
            t.last_action[m] = row["event_id"]
            t.cost[m].append(row["tokens"])
            t.current[m] = row["project_version"]
        if row["event_type"] == "artifact_checkpoint":
            t.registry["current_files"][m] = {name: True for name in row["paths"]}
        if row["event_type"] == "send":
            assert row["has_patch"] and m == "A"
            t.messages[row["finding"]] = dict(
                sent=row["event_id"],
                author=m,
                recipient="B",
                patch=True,
                tree=row["project_version"],
                claim=row["claim"],
                artifact=row["artifact"],
                seen=None,
            )
    assert len(t.messages) == 1 and not any(e["event_type"] == "partner_decision" for e in t.events)
    return t


def main(fixture, socket, out):
    t = prefix(fixture)
    out.mkdir(mode=0o700)
    audit = dict(
        scripted_workers=True,
        real_local_osa=True,
        scored=False,
        public_events=len(t.events),
        arms={},
    )
    for key in ("C", "D"):
        state = deepcopy(t)
        model = Local(socket, out / key, 5000000, seed=35801)
        if key == "C":
            state.task.pop("structured")
            state.task.pop("four_views")
            choice = partner_policy.assess(SimpleNamespace(), state, model)
        else:
            choice = structured.decide(state, model)
        attempts = [e for e in state.events if e["event_type"] == "partner_decision"]
        assert attempts
        audit["arms"][key] = dict(
            tokens=model.used,
            attempts=len(attempts),
            first_status=attempts[0]["status"],
            decision=choice,
            graph_version=state.graph_version,
        )
        (out / key / "events.json").write_text(json.dumps(state.events[len(t.events) :]))
    print(audit)
    (HERE.parents[2] / "artifacts/local-v358/probe.json").write_text(
        json.dumps(audit, indent=2) + "\n"
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
