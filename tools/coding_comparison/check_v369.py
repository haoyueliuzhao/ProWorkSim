"""Exercise real OpenHands mail, assignment turnover and public tests with scripted calls."""

import json
from pathlib import Path
import sys
from check_v364 import Demo, answer, check_surface, r, run

ART = r.CODE / "artifacts/local-v369"


class Exchange(Demo):
    def __init__(self, group):
        super().__init__(group)
        self.returned = self.handed = self.cleared = self.revised = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 23, (m, n)
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if n == 1:
                return answer(
                    "ADD_MEMBER",
                    dict(
                        assignments=[
                            dict(job="cause", input_case="issue"),
                            dict(job="entrypoint", input_case="issue"),
                        ]
                    ),
                )
            if not self.revised and any(
                c["member"] == "C" and c["cases"] and c["status"] == "passed"
                for c in state["checks"]
            ):
                self.revised = True
                return answer(
                    "REVISE_ASSIGNMENT", dict(member="C", job="boundary", input_case="issue")
                )
            return answer("KEEP", {})
        state = check_surface(wire)
        if m == "A":
            if n == 1:
                return answer(
                    "terminal", dict(command="echo '# script' >> django/db/models/base.py")
                )
            for h in state.get("handoffs", []):
                if h["member"] == "C":
                    assert not self.handed
                    self.handed = True
                    assert (
                        h["status"] == "unreturned"
                        and h["receipts"][0]["target"] == "from_db_value"
                    )
            if "assignment_evidence" in str(wire["messages"]) and "observed_checks" in str(
                wire["messages"]
            ):
                self.returned = True
            if self.returned and self.cleared and (self.arm == "F3" or self.handed):
                return answer("finish", dict(message="script only"))
            return answer("terminal", dict(command=f"echo tick-{n}"))
        if n == 1:
            return answer("terminal", dict(command="ls django/db"))
        if n == 2:
            return answer("public_test", dict(mode="run", target="from_db_value"))
        if m == "B" and n == 3:
            assert state["report_due"]
            return answer(
                "share", dict(recipient="A", message="Ran the public check. Scope remains limited.")
            )
        if m == "B" and n == 4:
            assert not state["report_due"]
            self.cleared = True
        return answer("finish", dict(message="Done."))


class Fixture(Demo):
    """A missing fixture module and a separate assertion must have different priorities."""

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        if m == "OSA":
            return answer("KEEP", {})
        s = check_surface(wire)
        assert m == "A" and n <= 6
        if n == 1:
            return answer("terminal", dict(command="echo '# control' >> sphinx/util/typing.py"))
        if n in (2, 4):
            if n == 4:
                board = s["evidence_board"]
                assert (
                    not board["open_failures"]
                    and board["pending_rechecks"][0]["priority"] == "import_needs_diagnosis"
                ), board
                assert s["primary_goal"] != "repair"
            stmt = "import missing_control_fixture" if n == 2 else "assert False"
            return answer(
                "terminal",
                dict(command=f"echo 'def test_trial(): {stmt}' > tests/test_v369_trial.py"),
            )
        if n in (3, 5):
            return answer("terminal", dict(command="python -m pytest tests/test_v369_trial.py -q"))
        assert (
            s["primary_goal"] == "repair"
            and s["evidence_board"]["open_failures"][0]["status"] == "failed"
        ), s["evidence_board"]
        return answer(
            "finish", dict(message="End of scripted control; assertion intentionally fails.")
        )


if __name__ == "__main__":
    folder, arm = Path(sys.argv[1]), sys.argv[2]
    if arm == "fixture":
        task = r.base.public_task(
            r.CODE / "artifacts/local-v368/panel.json", "sphinx-doc__sphinx-9658"
        )
        model = Fixture("D2")
        result = run(task, "D2", model, folder)
        assert result["finished"] and model.calls["A"] == 6
        r.write(
            ART / "sdk-fixture.json",
            dict(
                scripted=True,
                model_calls=0,
                missing_module="import_needs_diagnosis",
                assertion="repair",
                scored=False,
            ),
        )
        print("fixture control passed")
        sys.exit()
    assert arm in ("F3", "D0", "D2")
    model = Exchange(arm)
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    result = run(task, arm, model, folder)
    assert result["finished"] and model.returned and model.cleared
    if arm != "F3":
        assert model.handed and model.revised
    events = r.read(folder / "timeline.json")
    item = next(
        e
        for e in events
        if e["event_type"] == "send" and e["actor"] == "B" and e["mode"] == "explicit"
    )
    proof = item["provenance"]
    (checked,) = proof["observed_checks"]
    assert (
        not proof["claimed_snapshot"]
        and checked["tree"] == task["base_tree"]
        and checked["cases"] > 0
    )
    assert checked["event"] < item["event_id"] and checked["status"] == "passed"
    rec = dict(
        group=arm,
        scripted=True,
        model_calls=0,
        owner_received=model.returned,
        cleared=model.cleared,
        reassignment_received_once=model.handed if arm != "F3" else None,
        receipt=checked,
    )
    r.write(ART / f"sdk-{arm}.json", rec)
    print(rec)
