"""End-to-end controls inside the offline actor. No scoring materials or model calls."""

from check_v385 import Control, answer, pool, r, read, pro
from native_v385 import PLAN, fixed
from pathlib import Path
from tempfile import TemporaryDirectory
import json

ART = r.CODE / "artifacts/local-v386"


class Trial(Control):
    seed = 38601

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 16
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            self.osa.append(state["execution_evidence"])
            return answer("KEEP", {})
        if m != "A" and n == 1:
            return answer("terminal", dict(command="git ls-files | head -2"))
        if m != "A":
            return answer("finish", dict(message="No new observation in this fixture."))
        state = json.loads(wire["messages"][-1]["content"].splitlines()[2])
        self.owner.append(state["execution_evidence"])
        cmds = [
            "printf 'def test_failure(): assert False\\ndef test_pass(): assert True\\n' > /tmp/test_pws386.py",
            "cd /app && python -m pytest -q /tmp/test_pws386.py 2>&1 | sed -n '1,2p'",
            "python -m pytest -q /tmp/test_pws386.py::test_pass",
            "printf '\\n# fixture version two\\n' >> qutebrowser/__init__.py",
            "python -m pytest --collect-only -q /tmp/test_pws386.py",
        ]
        return (
            answer("terminal", dict(command=cmds[n - 1]))
            if n <= len(cmds)
            else answer("finish", dict(message="Scripted diagnostics only."))
        )


def run(arm="D0", spec=None):
    cfg = read(PLAN)
    iid, row = next((i, row) for i, row in cfg["pro"].items() if row["code"] == "C14")
    task = dict(
        pro.public(iid, row),
        restart=True,
        bounded_go=True,
        evidence_contract=True,
        recovery_v385=True,
        receipts386=True,
    )
    if spec:
        task["fixed386"] = spec
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        d = Path(tmp) / "receipt"
        m = Trial("D")
        m.osa = []
        m.owner = []
        try:
            term = pool.run(task, arm, m, d)
            events = read(d / "timeline.json")
            runs = [e for e in events if e["event_type"] == "test_run"]
            statuses = [x["status"] for x in runs]
            print(
                arm,
                [(x["status"], x["framework"], x["adapter"], x["failures"]) for x in runs],
                flush=True,
            )
            print(
                "seen",
                [x["failure_signals"] for x in m.owner],
                [x["failure_signals"] for x in m.osa],
            )
            assert statuses == ["FAILED", "PASSED", "UNKNOWN"] and all(
                x["adapter"] == "pytest_hook" for x in runs
            )
            assert (
                m.owner[2]["failure_signals"] == m.owner[3]["failure_signals"] == 1
                and m.owner[4]["failure_signals"] == 0
            )
            assert term["finished"]
            if arm == "D0":
                assert any(x["failed_cases"] == m.owner[2]["failed_cases"] for x in m.osa)
            else:
                assert not m.osa
            return dict(
                arm=arm,
                ok=True,
                statuses=statuses,
                actor_calls=dict(m.calls),
                hook=True,
                owner=m.owner,
                osa=m.osa,
            )
        except Exception:
            for p in d.glob("receipts/A/*.json"):
                x = read(p)
                print(
                    p.name,
                    x["command"][:80],
                    x["cwd"],
                    x["exit_code"],
                    x["reports"],
                    x["pty"][-175:],
                )
            for p in d.glob("*.log"):
                print(p.read_text()[-800:])
            raise


if __name__ == "__main__":
    from panel_v386 import static
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(3) as pool386:
        futures = [
            pool386.submit(run, arm, static("C14") if arm == "F3" else None)
            for arm in ["S", "D0", "F3"]
        ]
        fixed(ART / "sdk-three.json", [f.result() for f in futures])
