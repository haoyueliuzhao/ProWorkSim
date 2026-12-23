"""Use the actual local SDK and isolated actors. No language model, score or historical resampling."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from time import sleep
from check_v35611 import Script, answer, task
from check_v354_sdk import check_surface
from proworksim_coding.delegation import run


class Fixture(Script):
    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.bound = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n <= 60, (m, n)
        if m == "OSA":
            assert self.arm == "D"
            state = json.loads(wire["messages"][1]["content"])
            kinds = {s["kind"] for s in state["signals"]}
            if n == 1:
                assert "adjustment_request" in kinds, kinds
                return answer(
                    "REASSIGN",
                    dict(
                        question="Does the next candidate cover the user entry point?",
                        inputs=["issue"],
                        expected_output="Version, observations and limitations",
                        recipient="A",
                        wait_for="next_candidate",
                        requirement="R1",
                        reason="private-audit-note",
                    ),
                )
            if "review" in kinds:
                return answer("END_B", dict(reason="check returned"))
            return answer("KEEP", {})
        state = check_surface(wire)
        assert "private-audit-note" not in json.dumps(wire)
        names = {x["function"]["name"] for x in wire["tools"]}
        if n == 1:
            self.first[m] = dict(
                assignment=state["assignment"], core=sorted(names - {"share", "apply_artifact"})
            )
        if m == "A":
            if state.get("partner_wait") or (self.arm != "D" and n == 2):
                return answer(
                    "terminal", dict(command="echo '# fixture' >> django/forms/fields.py")
                )
            if (
                self.arm == "S"
                and n >= 3
                or self.arm == "F"
                and n >= 6
                or self.arm == "D"
                and "share" not in names
            ):
                return answer("finish", dict(message="fixture complete"))
            if self.bound:
                sleep(1)
            return answer("terminal", dict(command=f"echo checking-{n}"))
        if n == 1:
            assert "share" not in names and "peer_activity" not in state["coordination"]
            return answer(
                "file_editor",
                dict(command="view", path="/testbed/django/forms/fields.py", view_range=[1, 10]),
            )
        if n == 2:
            return answer(
                "share",
                dict(
                    message="Inspected the original. No candidate check yet.",
                    adjustment="Check the next candidate against the issue.",
                ),
            )
        if self.arm == "F":
            return answer("finish", dict(message="No additional finding."))
        assignment = state["assignment"]
        if "candidate" in assignment and not self.bound:
            target = assignment["candidate"]
            assert state["assigned_inputs"][target]["tree"] == assignment["tree"]
            assert state["consumer"] == "A" and assignment["objective"].startswith("Does the next")
            assert target in state["capabilities"]["apply_artifact"]
            if not getattr(self, "searched", False):
                self.searched = True
                return answer(
                    "public_test", dict(mode="find", target="model_fields", finding=target)
                )
            assert "discovery" in json.dumps(wire) and "model_fields" in json.dumps(wire)
            self.bound = True
            return answer(
                "public_test", dict(mode="compare", target="model_fields", finding=target)
            )
        return answer("terminal", dict(command=f"echo inspecting-{n}"))


def control(root, arm):
    t = task("django__django-11880", arm)
    model = Fixture(arm)
    folder = root / arm
    result = run(t, arm, model, folder, save_revision=arm == "D")
    assert result["finished"]
    events = json.loads((folder / "timeline.json").read_bytes())
    assert [
        json.loads(x)["event_id"] for x in (folder / "events.jsonl").read_text().splitlines()
    ] == list(range(1, len(events) + 1))
    decisions = [e["operation"] for e in events if e["event_type"] == "partner_decision"]
    checks = [e for e in events if e["event_type"] == "artifact_review"]
    if arm == "D":
        assert (
            checks
            and checks[0]["result"]["tests"] > 0
            and checks[0]["result"]["reference"]["tests"] > 0
        )
        assert len(checks) == 1
        assert decisions[0] == "REASSIGN" and decisions[-1] == "END_B" and model.bound, decisions
        begin, end = [
            e["event_id"]
            for e in events
            if e["event_type"] in ("partner_reassigned", "input_binding")
        ]
        assert not any(
            e["actor"] == "B" and e["event_type"] == "action" for e in events[begin : end - 1]
        )
        assert any(
            e["event_type"] == "assignment_presented"
            and e["available"].get(checks[0]["target"], {}).get("tree")
            == checks[0]["project_version"]
            for e in events
        )
        assert any(
            e["event_type"] == "review_presented" and e["source_event"] == checks[0]["event_id"]
            for e in events
        )
    else:
        assert not decisions
    return dict(
        arm=arm,
        opening=model.first,
        decisions=decisions,
        checks=[
            dict(
                status=x["status"],
                tests=x["result"].get("tests"),
                baseline=x["result"]["reference"],
                tree=x["project_version"],
                finding=x["target"],
                target=x["result"]["target"],
            )
            for x in checks
        ],
        events=len(events),
        finished=True,
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=False)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda arm: control(root, arm), "SFD"))
    assert rows[1]["opening"] == rows[2]["opening"]
    assert rows[0]["opening"]["A"] == rows[1]["opening"]["A"]
    boundary = json.loads((root / "D" / "boundary.json").read_bytes())
    model = Fixture("D")
    model.used = 5000000 - boundary["remaining"]
    model.calls.update(A=3, B=2, OSA=1)
    resumed = run(
        task("django__django-11880", "D"),
        "D",
        model,
        root / "restored",
        boundary=boundary,
        save_revision=True,
    )
    events = json.loads((root / "restored" / "timeline.json").read_bytes())
    assert resumed["finished"] and model.bound
    assert [x["operation"] for x in events if x["event_type"] == "partner_decision"] == rows[2][
        "decisions"
    ]
    assert sum(x["event_type"] == "partner_resumed" for x in events) == 1
    out = Path(__file__).resolve().parents[2] / "artifacts/local-v357/sdk.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(dict(model_calls=0, scripted=True, restored_wait=True, rows=rows), indent=2)
        + "\n"
    )
    print([(r["arm"], r["decisions"], r["checks"]) for r in rows])
