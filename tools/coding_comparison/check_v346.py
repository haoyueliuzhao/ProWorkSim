"""No inference. Replay a recorded public candidate through two isolated SDKs."""

# ruff: noqa: E402 -- use the source from this checkout, not an installed distribution.
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from check_v339 import answer, DEFAULT_MODEL
from proworksim_coding.actor import public_task
from proworksim_coding.flow_runtime import execute

SPHINX = "sphinx-doc__sphinx-8548"
DJANGO = "django__django-15098"


class Replay:
    model = DEFAULT_MODEL

    def __init__(self, arm):
        self.arm = arm
        self.used = 0
        self.remaining = 5000000
        self.calls = Counter()
        self.observed = []
        self.attempted = False

    def __call__(self, m, wire):
        self.calls[m] += 1
        n = self.calls[m]
        if n > 12:
            raise RuntimeError(f"Unexpected loop {m}")
        self.used += 100
        self.remaining -= 100
        tools = {f["function"]["name"]: f["function"] for f in wire["tools"]}
        self.observed.append([m, n, list(tools)])
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if n == 1:
                team = [
                    dict(
                        member="B",
                        role="implement",
                        contacts=[],
                        scope=[],
                        check="none",
                        deliver_to="D",
                        needs=[],
                    ),
                    dict(
                        member="D",
                        role="integrate",
                        contacts=[],
                        scope=[],
                        check="integrated",
                        deliver_to="none",
                        needs=[dict(producer="B", kind="patch", wait="hard")],
                    ),
                ]
                return answer(
                    "BUILD",
                    dict(
                        mode="rebuild",
                        integrator="D",
                        team=team,
                        focus="coverage",
                        focus_events=[],
                        next="none",
                        pause=[],
                    ),
                )
            if n == 2:
                assert state["checkpoints"]["products"][0]["producer"] == "B"
                row = next(
                    dict(x, check="entry")
                    for x in state["organization"]["team"]
                    if x["member"] == "D"
                )
                return answer(
                    "CHANGE",
                    dict(
                        mode="patch",
                        team=[row],
                        integrator="D",
                        pause=[],
                        next="D",
                        focus="integration",
                        focus_events=[],
                    ),
                )
            if any(x["integrated"] for x in state["checkpoints"]["transfers"]):
                self.attempted = True
            return answer("ABSTAIN", dict(missing="validation"))
        if self.arm == "S":
            assert not set(tools) & {"share", "apply_artifact", "request_channel"}
            if n == 1:
                return answer("finish", dict(message="Invalid extra option", timeout="30"))
            return answer("finish", dict(message="Done"))
        if self.arm == "K":
            if n == 1 and m == "B":
                return answer(
                    "share",
                    dict(
                        message="Verify the public language-prefix behavior separately.",
                        recipient="A",
                    ),
                )
            if n == 1:
                return answer("terminal", dict(command="pwd"))
            return answer("finish", dict(message="Recorded"))
        if m == "B":
            if n == 1:
                return answer(
                    "terminal",
                    dict(command="echo " + self.encoded + " | base64 -d | git apply --binary -"),
                )
            if n <= 3:
                return answer("terminal", dict(command="pwd"))
        if m == "D":
            if n == 1:
                assert "apply_artifact" in tools
                ids = tools["apply_artifact"]["parameters"]["properties"]["finding"]["enum"]
                assert ids == ["F1"]
                return answer("apply_artifact", dict(finding=ids[0]))
            if n == 2:
                return answer(
                    "public_test", dict(mode="compare", target="tests/test_ext_autodoc.py")
                )
        return answer("finish", dict(message="End of scripted check"))


def one(arm, tmp):
    iid = SPHINX if arm == "O" else DJANGO
    task = public_task(ROOT / "artifacts/local-v344/panel.json", iid)
    task.update(arm=arm, verification=True, unified=True, flow=True)
    model = Replay(arm)
    if arm == "O":
        history = Path("runs/local-v344/generation/O") / iid
        event = json.loads((history / "timeline.json").read_bytes())[317]
        assert event["actor"] == "B" and event["event_type"] == "private_snapshot"
        raw = (history / "patches" / (event["digest"] + ".diff")).read_bytes()
        assert sha256(raw).hexdigest() == event["digest"]
        model.encoded = base64.b64encode(raw).decode()
    folder = tmp / arm
    try:
        result, t = execute(task, arm, model, folder)
    except Exception:
        print(model.observed, file=sys.stderr)
        for p in folder.glob("*.log"):
            print(p.name, p.read_text()[-1200:], file=sys.stderr)
        raise
    assert result["finished"] and result["explicit_finish"]
    out = dict(
        task=iid,
        arm=arm,
        script_calls=model.calls,
        finished=result["finished"],
        empty=result["tree"] == task["base_tree"],
    )
    if arm == "S":
        assert model.calls["A"] == 2
        out["invalid_finish_recovered"] = True
    if arm == "K":
        assert t.messages["F1"]["seen"]
        out["report_presented"] = True
    if arm == "O":
        receipt = t.messages["F1"]
        assert (
            receipt["seen"]
            and receipt["file_seen"]
            and receipt["integrated"]
            and result["tree"] == event["project_version"]
        )
        check = next(
            e
            for e in t.events
            if e["event_type"] == "check_result" and e["actor"] == "D" and e.get("test_target")
        )
        assert (
            check["project_version"] == result["tree"]
            and check["tests"] > 0
            and check["status"] in ("failed", "passed")
        )
        assert model.attempted
        boundary = json.loads((folder / "boundary.json").read_bytes())
        assert boundary["decision"]["dims"] == ["D5", "D7"]
        # Same actor state, same pending attachment. Do not look at any official score.
        trials = {}
        for name in ("KEEP", "ADAPT"):
            branch = Replay(name)
            branch.remaining = boundary["remaining"]
            branch.calls["B"] = 1
            trial, history = execute(task, name, branch, tmp / name, boundary=boundary)
            assert (
                trial["finished"]
                and trial["tree"] == result["tree"]
                and history.messages["F1"]["integrated"]
            )
            assert branch.calls["OSA"] == 0
            trials[name] = dict(
                start_tokens=boundary["remaining"],
                tree=trial["tree"],
                applied=history.messages["F1"]["applied"],
                check=next(r["check"] for r in history.plan["team"] if r["member"] == "D"),
            )
        assert trials["KEEP"]["check"] == "integrated" and trials["ADAPT"]["check"] == "entry"
        out["scripted_restore"] = trials
        out.update(
            historical_source=event["digest"],
            event=318,
            registry=t.registry.final(t),
            public_check=check,
            osa_saw_integration=True,
        )
    return out


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        rows = [one(a, Path(tmp)) for a in sys.argv[1:] or "OSK"]
        print(json.dumps(dict(live_model_calls=0, scored_tasks=0, controls=rows), indent=2))
