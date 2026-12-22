"""Short isolated SDK tests. A non-null local model exercises real OSA and B calls."""

from check_v354_sdk import Script, answer, check_surface
from native_v3562 import task_for, execute
from pathlib import Path
import json
import sys
import hashlib
from concurrent.futures import ThreadPoolExecutor


def task(iid, group):
    assert group in ("S", "F", "D")
    t = task_for(iid, "A0" if group == "S" else "A1", "ABCD")
    t.update(sfd=group, run_id=f"v356r9/{group}/{iid}", passive_evidence=True)
    if group != "S":
        t.update(evidence_arm="pair")
    return t


class Probe(Script):
    def __init__(self, group, real=None):
        super().__init__()
        self.group = group
        self.real = real
        self.arrived = False
        self.sampled = False
        self.reassigned = False
        self.received = False
        self.opening = {}
        self.core = {}
        self.first = {}

    def __call__(self, m, wire):
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 13
        if m == "OSA":
            assert self.group == "D"
            if self.real is not None:
                result = self.real(m, wire)
                self.used += result["usage"]["total_tokens"]
                return result
            self.used += 100
            if n == 1:
                return answer("REASSIGN", dict(gap="candidate", requirement="R1"))
            return answer("END_B", dict(reason="test complete"))
        self.used += 100
        state = check_surface(wire)
        names = {t["function"]["name"] for t in wire["tools"]}
        assert not names.intersection({"assess_finding", "record_evidence"})
        if n == 1:
            self.first[m] = hashlib.sha256(
                json.dumps(wire["messages"][0], sort_keys=True).encode()
            ).hexdigest()
            self.opening[m] = state["assignment"]
            self.core[m] = sorted(names - {"share", "apply_artifact"})
        if m == "A":
            if n == 1:
                return answer(
                    "terminal",
                    dict(command="echo '# verification fixture' >> django/forms/fields.py"),
                )
            if "paired_public_fact" in json.dumps(wire):
                self.arrived = True
            if self.real is not None and self.arrived and not self.sampled:
                self.sampled = True
                res = self.real(m, dict(wire, max_tokens=4096))
                self.used += res["usage"]["total_tokens"] - 100
                return res
            if self.group == "S" or n >= 7:
                return answer("finish", dict(message="end"))
            return answer("terminal", dict(command=f"echo owner-{n}"))
        if n == 1:
            assert "share" not in names and "peer_activity" not in state["coordination"]
            return answer(
                "file_editor",
                dict(command="view", path="/testbed/django/forms/fields.py", view_range=[1, 10]),
            )
        assert "share" in names
        if n == 2:
            self.received = bool(state["capabilities"]["apply_artifact"])
            return answer(
                "share",
                dict(
                    recipient="A",
                    message="paired_public_fact: The previous inspection identified implementation context, but the new candidate still needs an independent boundary check.",
                ),
            )
        if "candidate" in state["assignment"]:
            self.reassigned = True
            assert (
                state["assignment"]["tree"] == state["coordination"]["verification_target"]["tree"]
            )
        if n == 3:
            return answer(
                "share",
                dict(
                    recipient="A", message="second_result: No independent counterexample available."
                ),
            )
        return answer("finish", dict(message="checked"))


def control(root, group, real=None):
    t = task("django__django-11880", group)
    probe = Probe(group, real)
    term, timeline = execute(t, "S" if group == "S" else "K", probe, root / group)
    assert term["finished"]
    if group != "S":
        assert probe.arrived and probe.received
    if group == "D":
        if real is None:
            assert probe.reassigned and probe.calls["B"] == 3
        else:
            assert probe.sampled
        assert any(
            e["event_type"] == "partner_decision" and e["status"] == "accepted"
            for e in timeline.events
        )
    else:
        assert not probe.calls["OSA"]
    return dict(
        condition=group,
        requests=probe.calls,
        submitted=term["finished"],
        initial=probe.opening,
        system=probe.first,
        base_tools=probe.core,
        received_by_B=probe.received,
        received_by_A=probe.arrived,
        new_question_seen=probe.reassigned,
        decisions=[
            e["operation"]
            for e in timeline.events
            if e["event_type"] == "partner_decision" and e["status"] == "accepted"
        ],
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=False)
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda g: control(root, g), ["S", "F", "D"]))
    assert rows[1]["initial"] == rows[2]["initial"]
    assert (
        len({r["system"]["A"] for r in rows})
        == len({tuple(r["base_tools"]["A"]) for r in rows})
        == 1
    )
    p = Path(__file__).resolve().parents[2] / "artifacts/local-v3569/sdk.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(dict(model_calls=0, rows=rows), indent=2) + "\n")
    print(rows)
