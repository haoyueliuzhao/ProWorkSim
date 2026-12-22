"""A real SDK service, isolated filesystems and scripted actions. No Qwen requests."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from check_v354_sdk import Script, answer, execute, check_surface
from native_v3562 import task_for
from owner_v3566 import branch
from measure_v3565 import coverage


class Gate(Script):
    def __init__(self, g):
        super().__init__()
        self.group = g
        self.visible = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 16
        state = check_surface(wire)
        if n == 1:
            return answer("terminal", dict(command="head -2 django/forms/fields.py"))
        private = self.group != "B0"
        if private and (n == 2 and m == "B" or n == 5 and m == "A"):
            data = dict(source=state["own_recent_sources"][0]["event"])
            if self.group == "B2":
                data.update(
                    expected="Check public behavior",
                    observation="read repository",
                    hypothesis="unknown",
                )
            return answer("record_evidence", data)
        if m == "B" and n == 3:
            return answer(
                "terminal", dict(command="echo '# SDK fixture' >> django/forms/fields.py")
            )
        if m == "B" and n == 4:
            return answer(
                "share",
                dict(recipient="A", attach_patch=True, message="fixture_public_observation"),
            )
        if m == "A":
            if private and n < 5:
                assert (
                    "fixture_public_observation" not in json.dumps(wire)
                    and "peer_activity" not in state["coordination"]
                )
            if "fixture_public_observation" in json.dumps(wire):
                if not self.visible:
                    self.visible = True
                    if self.group == "B0":
                        return answer("finish", dict(message="end script"))
                    f = next(x for x in state["pending_comparison"])
                    return answer(
                        "assess_finding",
                        dict(
                            finding=f,
                            decision="defer",
                            changed=False,
                            observation="check fixture",
                        ),
                    )
                return answer("finish", dict(message="end script"))
        if m == "B" and n >= 9:
            return answer("finish", dict(message="done"))
        return answer("terminal", dict(command=f"echo observe-{n}"))


def run(group):
    task = task_for("django__django-11880", "A1", "ABCD")
    task.update(evidence_arm=group, run_id="script/" + group, save_exchange=group == "B2")
    with TemporaryDirectory() as tmp:
        w = Path(tmp)
        d = w / "pair"
        model = Gate(group)
        term, t = execute(task, "K", model, d)
        facts = coverage(t.events, term)
        assert (
            term["finished"]
            and model.visible
            and facts["counts"].get("dispositions", 0) == int(group != "B0")
        )
        if group != "B0":
            assert len(facts["first"]) == 2 and not facts["early"]
        result = dict(
            group=group,
            closed=term["finished"],
            initial=facts["first"],
            first_delivery=facts["first_delivery"],
        )
        if group == "B2":
            point = json.loads((d / "before_exchange.json").read_bytes())
            forks = {}
            for cond in ("C0", "C1", "C2"):

                class Fork(Script):
                    def __call__(self, m, wire):
                        assert m == "A"
                        self.used += 100
                        s = check_surface(wire)
                        assert s["current_tree"] == point["owner_state"]["candidate"]["tree"]
                        assert ("fixture_public_observation" in json.dumps(wire)) == (cond != "C0")
                        assert bool(s["capabilities"]["apply_artifact"]) == (cond == "C2")
                        return answer("finish", dict(message="end control"))

                r, _ = branch(task, point, cond, Fork(5000000 - point["remaining"]), w / cond)
                assert r["finished"]
                forks[cond] = r["tree"]
            assert len(set(forks.values())) == 1
            result["forks"] = forks
        return result


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        print(
            json.dumps(dict(model_calls=0, rows=list(pool.map(run, ("B0", "B1", "B2")))), indent=2)
        )
