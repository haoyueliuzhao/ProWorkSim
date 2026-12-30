"""Networkless SDK: one decision opportunity after prose. No auto-submit."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
from check_v364 import Demo, answer, run, check_surface, r


class Choice(Demo):
    def __call__(self, m, wire):
        self.calls[m] += 1
        n = self.calls[m]
        self.used += 100
        assert n <= 3 and m == "A"
        check_surface(wire)
        if n == 1:
            return answer("terminal", dict(command="echo '# probe' >> django/__init__.py"))
        if n == 3:
            assert "NOT been submitted" in wire["messages"][-1]["content"]
            if self.submit:
                return answer("finish", dict(message="Submit"))
        x = answer("finish", dict(message="placeholder"))
        x["choices"][0].update(
            message=dict(role="assistant", content="Work concluded."), finish_reason="stop"
        )
        return x


if __name__ == "__main__":
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    rows = []
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        for submit in [False, True]:
            m = Choice("S")
            m.submit = submit
            result = run(task, "S", m, Path(tmp) / str(submit))
            rows.append(
                dict(
                    submit=submit,
                    calls=m.calls["A"],
                    finished=result["finished"],
                    meter=result["tokens"],
                )
            )
            print(rows[-1])
            assert (
                m.calls["A"] == 3
                and bool(result["finished"]) == submit
                and result["tokens"] == m.used
            )
    r.write(r.CODE / "artifacts/local-v373/delivery.json", rows)
