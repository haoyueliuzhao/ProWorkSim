"""Isolated SDK replay of the Sphinx routing failure with an artificially small final budget."""

# ruff: noqa: E402
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from check_v352r import ROOT, Script, answer, check_surface, execute, opening, public_task


class Routing(Script):
    def __init__(self, plan, used):
        super().__init__(used)
        self.plan = plan
        self.mail = False
        self.released = False
        self.ending = False

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 10
        if m == "OSA":
            return answer("BUILD", self.plan)
        s = check_surface(wire)
        if m == "A":
            if n == 1:
                assert s["waiting_for"]
            if n == 2:
                assert s[
                    "dependency_status"
                ] == "receive_and_continue" and "unrelated_delivery" in json.dumps(wire)
                self.mail = True
            if n == 3:
                assert not s["waiting_for"] and "required_delivery" in json.dumps(wire)
                self.released = True
                self.used = 4900000
            if n == 4:
                assert s["coordination"]["owner_window"]
                self.ending = True
                return answer("finish", dict(message="Controlled export."))
        if m == "C" and n == 2:
            target = s["independent_question"]["consumer"]
            assert target == "A" and target in s["capabilities"]["recipients"]
            return answer("share", dict(recipient=target, message="required_delivery"))
        if m == "D" and n == 1:
            return answer("share", dict(recipient="A", message="unrelated_delivery"))
        return answer("terminal", dict(command="pwd"))


def run():
    iid = "sphinx-doc__sphinx-7889"
    task = public_task(ROOT / "artifacts/local-v351/panel.json", iid)
    task["reliable"] = True
    original = json.loads(
        (ROOT / "runs/local-v351/generation/D2" / iid / "timeline.json").read_bytes()
    )[389]
    assert original["event_type"] == "proposal"
    graph = original["graph"]
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        s = Routing(dict(team=graph["team"], integrator=graph["integrator"]), 0)
        point = opening(task, s, tmp / "open")
        assert len(point["states"]) == 4
        end, t = execute(task, "G00", s, tmp / "branch", boundary=point)
        assert s.mail and s.released and s.ending and end["delivery_status"] == "DELIVERED"
        assert max(s.calls[m] for m in "BCD") == 3
        return dict(
            scripted=True,
            original_proposal=390,
            reconstructed_on_fresh_checkout=True,
            unrelated_presented_while_waiting=s.mail,
            required_released=s.released,
            low_budget_owner_only=s.ending,
            owner=end["delivery_status"],
            calls=s.calls,
        )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
