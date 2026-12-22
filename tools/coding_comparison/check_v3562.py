"""Scripted decisions and real offline SDK sessions. No Qwen or grading calls."""

# ruff: noqa: E402
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from check_v354_sdk import Script, answer, split, execute, check_surface
from proworksim_coding.reliability import TURN

from native_v3562 import ARMS, task_for

COMMON = {"terminal", "file_editor", "think", "task_tracker", "public_test", "finish"}


class Check(Script):
    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.notices = []
        self.live = False

    def __call__(self, m, wire):
        self.calls[m] += 1
        n = self.calls[m]
        self.used += 100
        assert n < 15
        names = [t["function"]["name"] for t in wire["tools"]]
        if m == "OSA":
            if names[0] == "PLAN_WORK":
                return answer(
                    "PLAN_WORK",
                    dict(
                        team=[
                            dict(member="A", objective="Repair", expected_output="Working code"),
                            dict(
                                member="B",
                                objective="Check alternative",
                                expected_output="Counterexample",
                            ),
                        ]
                    ),
                )
            if names[0] in ("SELECT_TEAM", "CONNECT_TEAM"):
                return split(
                    dict(
                        team=[
                            dict(member="A", role="implement", angle="behavior", contacts=["B"]),
                            dict(member="B", role="verify", angle="entry", contacts=["A"]),
                        ],
                        integrator="A",
                    ),
                    names[0],
                )
            assert "NEXT_A" in names and self.arm in ("A2", "A3")
            return answer("NEXT_A", {})
        s = check_surface(wire)
        assert COMMON <= set(names) and "request_channel" not in names
        if self.arm == "A0":
            assert set(names) == COMMON
        if self.arm != "A2":
            assert "assignment" in s and "package" not in s
        if m == "B" and n == 1:
            return answer(
                "share",
                dict(recipient="A", message="Need a baseline observation", needs_input="report"),
            )
        if m == "A":
            phase = s["coordination"]["delivery_phase"]
            self.notices.append(phase)
            if self.arm != "A0" and not self.live and s["capabilities"]["replies"]:
                self.live = True
                return answer(
                    "share",
                    dict(
                        recipient="B",
                        message="Observation recorded",
                        reply_to=next(iter(s["capabilities"]["replies"])),
                    ),
                )
            if n == 1:
                return answer("terminal", dict(command="echo check > pws_sdk_fixture"))
            if n == 2:
                return answer("terminal", dict(command="cat pws_sdk_fixture"))
            if n == 6:
                self.used = 5000000 - TURN * 2
            if n >= 7:
                return answer("finish", dict(message="End scripted SDK test."))
        if m == "B" and n >= 10:
            return answer("finish", dict(message="Probe complete."))
        return answer("terminal", dict(command=f"echo sdk-fixture-{m}-{n}"))


def run(arm):
    task = task_for("django__django-11880", arm, "ABCD")
    model = Check(arm)
    with TemporaryDirectory() as tmp:
        d = Path(tmp) / arm
        try:
            term, t = execute(task, ARMS[arm], model, d)
        except Exception:
            for f in d.glob("*.log"):
                print(arm, f.name, f.read_text(errors="replace")[-900:])
            raise
        assert (
            term["finished"]
            and term["explicit_finish"]
            and "pws_sdk_fixture" in (d / "prediction.json").read_text()
        )
        assert model.notices[-1] == "last_opportunity" and (arm == "A0" or model.live)
        from measure_v3562 import trace

        evidence = trace(t.events, json.loads((d / "organization.json").read_bytes()), term, None)
        assert evidence["counts"]["sealed"] == 1 and not evidence["counts"]["missed_priority"]
        if arm != "A0":
            assert evidence["counts"]["blockers"] == 1 and evidence["counts"]["returned"] == 1
        assert not any(e["event_type"] == "opening_fallback" for e in t.events)
        assert any(
            e["event_type"] == "owner_seal" and e["project_version"] == term["tree"]
            for e in t.events
        )
        return dict(
            arm=arm,
            phases=model.notices,
            calls=model.calls,
            delivered=term["finished"],
            shared=model.live,
            blockers=sum(e["event_type"] == "input_request" for e in t.events),
            schedules=sum(e["event_type"] == "graph_commit" for e in t.events),
        )


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        print(
            json.dumps(dict(scripted=True, inference=0, rows=list(pool.map(run, ARMS))), indent=2)
        )
