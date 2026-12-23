"""Actual SDK transport. Forced responses are never counted as task successes."""

from check_v3569 import task as previous_task, Probe, Script, answer, check_surface, execute
from pathlib import Path
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from jsonschema import Draft7Validator


def task(iid, group):
    return dict(previous_task(iid, group), owner_feedback=True, run_id=f"v356r10/{group}/{iid}")


class FeedbackProbe(Probe):
    def __init__(self, group, real=None):
        super().__init__(group, real)
        self.shown = False

    def __call__(self, m, wire):
        if m == "OSA":
            content = json.loads(wire["messages"][1]["content"])
            assert all(
                "owner_response" in x
                for x in content["results"]
                if x["kind"] in ("send", "artifact_review")
            )
            if self.real is None:
                self.calls[m] += 1
                self.used += 100
                kinds = [e["kind"] for e in content["results"]]
                if "first_published_source" in kinds:
                    return answer("REASSIGN", dict(gap="candidate", requirement="R1"))
                return answer("END_B" if self.shown else "KEEP", dict(reason="fixture"))
            return super().__call__(m, wire)
        state = check_surface(wire)
        assert not {"record_evidence", "assess_finding"} & {
            f["function"]["name"] for f in wire["tools"]
        }
        n = self.calls[m] + 1
        if m == "A":
            if n == 1:
                # Only a new probe file. An early candidate trigger would be a false positive.
                super().__call__(m, wire)
                return answer("terminal", dict(command="echo '# fixture' > test_probe.py"))
            if n == 4:
                self.calls[m] += 1
                self.used += 100
                return answer(
                    "terminal", dict(command="echo '# fixture' >> django/forms/fields.py")
                )
            return super().__call__(m, wire)
        if n == 1:
            return super().__call__(m, wire)
        self.calls[m] += 1
        self.used += 100
        if n == 2:
            return answer(
                "share",
                dict(
                    recipient="A",
                    message="paired_public_fact: Reproduced the issue. No evidence on a candidate yet.",
                ),
            )
        if "candidate" in state["assignment"]:
            self.shown = True
            assert (
                state["assignment"]["tree"] == state["coordination"]["verification_target"]["tree"]
            )
        if state["capabilities"]["apply_artifact"]:
            self.received = True
        if n == 5:
            return answer(
                "share", dict(recipient="A", message="Candidate received, no additional finding.")
            )
        if n >= 6:
            return answer("finish", dict(message="diagnosis complete"))
        return answer("terminal", dict(command=f"echo inspecting-{n}"))


def control(root, group, real=None, *, task_factory=task, probe_class=FeedbackProbe):
    t = task_factory("django__django-11880", group)
    probe = probe_class(group, real)
    term, tl = execute(t, "S" if group == "S" else "K", probe, root / group)
    assert term["finished"]
    decisions = [
        e["operation"]
        for e in tl.events
        if e["event_type"] == "partner_decision" and e["status"] == "accepted"
    ]
    windows = [e for e in tl.events if e["event_type"] == "feedback_window"]
    if group != "S":
        assert probe.arrived
    if group == "D":
        assert decisions
        if real is None:
            assert decisions == ["KEEP", "REASSIGN", "END_B"] and probe.shown and probe.received, (
                decisions
            )
            assert not windows[0]["source_files"] and windows[1]["available_candidate"]
        else:
            assert probe.sampled
    else:
        assert not windows and not decisions
    return dict(
        group=group,
        initial=probe.opening,
        base_tools=probe.core,
        system=probe.first,
        decisions=decisions,
        received_by_A=probe.arrived,
        received_by_B=probe.received,
        candidate_question=probe.shown,
        windows=[e["sources"] for e in windows],
    )


def check_test(root, *, task_factory=task, timeout="60"):
    class Tests(Script):
        def __call__(self, m, wire):
            self.calls[m] += 1
            n = self.calls[m]
            self.used += 100
            api = next(
                f["function"]["parameters"]
                for f in wire["tools"]
                if f["function"]["name"] == "public_test"
            )
            assert not api["additionalProperties"]
            if n == 1:
                return answer("public_test", dict(mode="run", command="false", timeout="60"))
            if n == 2:
                assert "Use mode and target only" in json.dumps(wire)
                self.args = dict(
                    mode="compare", target="sympy/core/tests/test_numbers.py", timeout=timeout
                )
                Draft7Validator(api).validate(self.args)
                return answer("public_test", self.args)
            return answer("finish", dict(message="fixture done"))

    term, t = execute(task_factory("sympy__sympy-24562", "S"), "S", Tests(), root / "public")
    rows = [e for e in t.events if e["event_type"] == "public_test_arguments"]
    assert [e["status"] for e in rows] == ["rejected", "valid"]
    checks = [e for e in t.events if e["event_type"] == "check_result" and e.get("tests")]
    assert len(checks) == 1 and checks[0]["status"] == "passed", checks
    return dict(arguments=rows, tests=checks[0]["tests"])


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=False)
    with ThreadPoolExecutor(2) as pool:
        test = pool.submit(check_test, root)
        rows = list(pool.map(lambda k: control(root, k), ["D", "F", "S"]))
        outcome = test.result()
    assert rows[0]["initial"] == rows[1]["initial"]
    assert (
        len({r["system"]["A"] for r in rows})
        == len({tuple(r["base_tools"]["A"]) for r in rows})
        == 1
    )
    out = Path(__file__).resolve().parents[2] / "artifacts/local-v35610/sdk.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(dict(rows=rows, public_test=outcome, model_calls=0), indent=2) + "\n")
    print([r["decisions"] for r in rows], outcome["tests"])
