"""End-to-end controls inside the offline actor. No scoring materials or model calls."""

from check_v385 import Control, answer, pool, r, read, pro
from native_v385 import PLAN, fixed
from pathlib import Path
from tempfile import TemporaryDirectory
import json

ART = r.CODE / "artifacts/local-v387"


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
            if n == 1 and state.get("investigation_policy"):
                return answer(
                    "ADD_MEMBER",
                    dict(
                        assignments=[
                            dict(
                                job="boundary",
                                need="independent",
                                input_case="issue",
                                question="How does the boundary differ for a caller?",
                                distinction="Compare observable outputs on empty and nonempty input.",
                            )
                        ]
                    ),
                )
            return answer("KEEP", {})
        if m != "A" and n == 1:
            peer = json.loads(wire["messages"][-1]["content"].splitlines()[2])
            assert "new_peer_activity" not in peer
            assert "nonempty input" in peer["assignment"]["expected_evidence"]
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
        core387=True,
        gap387=arm == "D1",
    )
    if spec:
        task["fixed386"] = spec
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        d = Path(tmp) / "receipt"
        m = Trial("D")
        m.osa = []
        m.owner = []
        try:
            term = pool.run(task, "D0" if arm == "D1" else arm, m, d)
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
            if arm == "D1":
                assert m.calls["B"] and any(e["event_type"] == "pool_work" for e in events)
                assert list(d.glob("before-*.json"))
            if arm != "S":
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


from native_v386 import LOCK


class Probe(Control):
    seed = 38602

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 5
        if n == 1:
            prefix = ("\t" if self.tabs else " ") * 4
            body = " && ".join(
                f'echo "{prefix}sample value {i} in the safe diagnostic document for activity recording" >> /tmp/check386.txt'
                for i in range(17)
            )
            return answer(
                "terminal",
                dict(
                    command=body + " && cat /tmp/check386.txt > check386.txt && echo WORK_DONE_386"
                ),
            )
        if n == 2:
            return answer("terminal", dict(command="wc -l check386.txt"))
        return answer("finish", dict(message="Disposable test."))


def trial(tabs):
    cfg = read(LOCK)
    iid, row = next((i, x) for i, x in cfg["pro"].items() if x["code"] == "C29")
    task = dict(
        pro.public(iid, row),
        restart=True,
        bounded_go=True,
        evidence_contract=True,
        recovery_v385=True,
        receipts386=True,
        core387=True,
    )
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        d = Path(tmp) / "probe"
        m = Probe("S")
        m.tabs = tabs
        try:
            term = pool.run(task, "S", m, d)
            result = term["termination"]
        except ValueError as exc:
            if str(exc) not in ("drift at save", "workspace drift"):
                raise
            result = str(exc)
        receipts = sorted(
            [read(f) for f in (d / "receipts/A").glob("*.json")], key=lambda x: x["started"]
        )
        return dict(
            tabs=tabs,
            result=result,
            receipts=[
                dict(
                    duration=z["ended"] - z["started"],
                    status=z["exit_code"],
                    bells=z["pty"].count("\x07"),
                    diff=z["after"] != z["before"],
                    marker="WORK_DONE_386" in z["pty"],
                    confirmed=z.get("confirmed_exit"),
                    intact="17 check386.txt" in z["pty"],
                    command_chars=len(z["command"]),
                )
                for z in receipts
            ],
        )


class Mocha(Control):
    seed = 38701

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        commands = [
            "node -p \"require.resolve('mocha')\"",
            """printf '%s' "it('one',()=>{});it('two',()=>{throw Error('expected')})" > /tmp/pws387.cjs""",
            "node node_modules/mocha/bin/mocha /tmp/pws387.cjs | tail -2",
            "node node_modules/mocha/bin/mocha /tmp/pws387.cjs --grep one",
        ]
        n = self.calls[m]
        assert n <= 6
        if n <= len(commands):
            return answer("terminal", dict(command=commands[n - 1]))
        return answer("finish", dict(message="Disposable check."))


def mocha():
    iid, row = next((i, x) for i, x in read(LOCK)["pro"].items() if x["code"] == "C29")
    task = dict(
        pro.public(iid, row),
        restart=True,
        bounded_go=True,
        evidence_contract=True,
        recovery_v385=True,
        receipts386=True,
        core387=True,
    )
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        d = Path(tmp) / "probe"
        pool.run(task, "S", Mocha("S"), d)
        receipts = sorted(
            [read(f) for f in (d / "receipts/A").glob("*.json")], key=lambda z: z["started"]
        )
        for x in receipts:
            print(x["pty"][-230:], x["observation"], flush=True)
        return [x["observation"] for x in receipts[-2:]]


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(3) as ex:
        terminal = list(ex.map(trial, [False, True]))
        print(terminal, flush=True)
        assert all(
            x["receipts"][0]["confirmed"]
            and x["receipts"][0]["marker"]
            and x["receipts"][0]["diff"]
            and x["receipts"][1]["intact"]
            for x in terminal
        )
        node = mocha()
        assert [x["status"] for x in node] == ["FAILED", "PASSED"]
        sdk = list(ex.map(run, ["S", "D0", "D1"]))
        fixed(ART / "gate.json", dict(terminal=terminal, node=node, sdk=sdk))
