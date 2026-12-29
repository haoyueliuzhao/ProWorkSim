"""Test both branches on a nonempty candidate in the actual SDK, with a simulated meter."""

import sys
import json
from pathlib import Path
from check_v364 import Demo, answer, run, check_surface, r


class Choice(Demo):
    def __call__(self, m, wire):
        self.calls[m] += 1
        n = self.calls[m]
        assert n <= 3 and m == "A"
        check_surface(wire)
        if n == 1:
            self.used = 4800000
            return answer("terminal", dict(command="echo '# probe' >> django/__init__.py"))
        self.used += 100
        assert {f["function"]["name"] for f in wire["tools"]} == {"finish", "decline"}
        if n == 2:
            return answer("decline", dict(reason="I will submit for validation"))
        assert "WITHOUT submitting" in wire["messages"][-1]["content"]
        if self.confirm:
            return answer("finish", dict(message="Submit with limitations"))
        return answer("decline", dict(reason="Withhold this checkout"))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    task = r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007")
    results = []
    for confirm in [True, False]:
        model = Choice("S")
        model.confirm = confirm
        term = run(task, "S", model, root / str(confirm))
        assert (
            term["finished"] == confirm and model.calls["A"] == 3 and term["tokens"] == model.used
        )
        results.append(
            dict(
                reconsideration="finish" if confirm else "decline",
                submitted=term["finished"],
                calls=model.calls["A"],
            )
        )
    print(json.dumps(results))
