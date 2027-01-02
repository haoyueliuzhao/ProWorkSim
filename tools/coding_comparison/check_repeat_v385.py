"""Prove the feedback reaches an SDK request in a disposable public workspace."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from probe_v385 import OUT, affected
from check_v385 import Control, answer, pool, pro, read, fixed, r


class Fixture(Control):
    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n <= 10
        if m == "OSA":
            return answer("KEEP", {})
        assert m == "A"
        text = json.dumps(wire["messages"])
        path = "qutebrowser/__init__.py"
        if n == 1:
            cmd = f"""printf '\\nraise NameError("fixture_missing_symbol")\\n' >> {path}"""
        elif n == 2:
            assert all(
                w in text for w in ("candidate_health", "regression", "fixture_missing_symbol")
            )
            cmd = f"git restore {path}"
        elif n == 3:
            assert "git diff --binary" in text and "previous draft" in text
            cmd = f"printf '\\n# fixture repaired\\n' >> {path}"
        else:
            return answer("finish", dict(message="SDK fixture only."))
        return answer("terminal", dict(command=cmd))


def run():
    iid, arm, _, _, row = affected()["C14-D0"]
    task = dict(
        pro.public(iid, row),
        restart=True,
        bounded_go=True,
        evidence_contract=True,
        recovery_v385=True,
    )
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        m = Fixture("D")
        d = Path(tmp) / "demo"
        term = pool.run(task, "D0", m, d)
        ev = read(d / "timeline.json")
        statuses = [x["status"] for x in ev if x["event_type"] == "candidate_health"]
        print(statuses, term["finished"])
        assert statuses == ["regression", "reverted", "loaded"] and term["finished"]
        fixed(
            OUT / "sdk.json",
            dict(
                ok=True, fixture=True, actors=dict(m.calls), statuses=statuses, feedback_seen=True
            ),
        )


if __name__ == "__main__":
    run()
