"""Exercise messages before the first owner edit, with a genuine attachment."""

from pathlib import Path
import sys
import json
from check_v364 import Demo, r, run, answer, check_surface


class Inbox(Demo):
    def __init__(self):
        super().__init__("F3")
        self.replied = False
        self.attachment = False

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        step = self.calls[m]
        assert step < 20
        state = check_surface(wire)
        if m != "A":
            if step == 1:
                return answer("terminal", dict(command="ls sympy/core"))
            if step == 2 and m == "B":
                return answer(
                    "terminal", dict(command="echo '# inbox marker' >> sympy/core/symbol.py")
                )
            if step <= 3:
                return answer(
                    "share",
                    dict(
                        message="Observed sympy/core/symbol.py",
                        recipient="A",
                        attach_patch=m == "B",
                    ),
                )
            return answer("finish", dict(message="Report returned."))
        if self.replied and self.attachment:
            if state["owner_progress"]["changed"]:
                return answer("finish", dict(message="Checked receipt path."))
            return answer("terminal", dict(command="echo '# owner' >> sympy/core/symbol.py"))
        assert not state["owner_progress"]["changed"]
        caps = state["capabilities"]
        if caps["apply_artifact"]:
            self.attachment = True
        if caps["replies"] and not self.replied:
            self.replied = True
            f, x = next(iter(caps["replies"].items()))
            return answer("share", dict(message="Received", recipient=x, reply_to=f))
        return answer("terminal", dict(command=f"echo owner-{step}"))


if __name__ == "__main__":
    panel = r.read(r.CODE / "artifacts/local-v362/protocol.json")["panel"]
    public = r.base.public_task(r.CODE / panel, "sympy__sympy-20590")
    model = Inbox()
    term = run(public, "F3", model, Path(sys.argv[1]))
    assert term["finished"] and model.replied and model.attachment
    r.write(
        r.CODE / "artifacts/local-v367r1/sdk.json",
        dict(
            scripted=True,
            model_calls=0,
            reply_before_edit=True,
            attachment_before_edit=True,
            finish=term["delivery_status"],
        ),
    )
    print(term["delivery_status"])
