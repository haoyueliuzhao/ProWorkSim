"""Two inert SDK controls in disposable NodeBB actors, no real candidate or model reuse."""

from pathlib import Path
from tempfile import TemporaryDirectory
from check_v385 import Control, answer, pool, r, read, pro
from native_v386 import LOCK, BASE, fixed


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
                    command_chars=len(z["command"]),
                )
                for z in receipts
            ],
        )


if __name__ == "__main__":
    fixed(BASE / "pty-control.json", [trial(b) for b in (False, True)])
