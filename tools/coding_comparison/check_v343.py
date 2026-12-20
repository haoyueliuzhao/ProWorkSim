"""Exercise fresh native workers and real checkpoint restoration with scripted responses."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v344 import Timeline, GraphWindow, resume, public_task, CONTROL, write, read
from native_v345 import restore
from check_v339 import DEFAULT_MODEL, answer


class Script:
    model = DEFAULT_MODEL

    def __init__(self, arm, restored=False):
        self.arm = arm
        self.used = 0
        self.restored = restored
        self.calls = {}
        self.remaining = 5000000

    def __call__(self, m, w):
        self.calls[m] = n = self.calls.get(m, 0) + 1
        self.used += 100
        self.remaining -= 100
        if m == "OSA":
            if n == 1:
                return answer(
                    "BUILD",
                    dict(
                        focus="coverage",
                        mode="rebuild",
                        team=[
                            dict(
                                member=a, role=r, scope=[], contacts=[b], after="none", check="none"
                            )
                            for a, b, r in [("A", "B", "implement"), ("B", "A", "analyst")]
                        ],
                        pause=[],
                        integrator="A",
                        next="none",
                        focus_events=[],
                    ),
                )
            if n == 2:
                return answer(
                    "CHANGE",
                    dict(
                        focus="verification",
                        mode="patch",
                        team=[
                            dict(
                                member="B",
                                role="verify",
                                scope=[],
                                contacts=["A"],
                                after="none",
                                check="integrated",
                            )
                        ],
                        pause=[],
                        integrator="A",
                        next="B",
                        focus_events=[],
                    ),
                )
            return answer("ABSTAIN", dict(missing="product"))
        tools = {x["function"]["name"] for x in w["tools"]}
        assert (
            {"public_test", "terminal", "file_editor", "finish"} <= tools
            and ("share" in tools) == (self.arm != "S" and n == 1)
            if n == 1 and not self.restored
            else True
        )
        if not self.restored and n == 1 and self.arm != "S":
            if m == "A":
                return answer("share", dict(recipient="B", message="Independent review requested"))
            return answer("terminal", dict(command="pwd"))
        if m == "B" and n <= (1 if self.restored else 2):
            return answer("share", dict(recipient="A", message="Control review", reply_to="F1"))
        return answer("finish", dict(message="Scripted end"))


def one(arm):
    task = public_task(ROOT / "artifacts/local-v339/panel.json", "django__django-11400")
    task.update(unified=True, verification=True, arm=arm, repo=["django", "tests"])
    with TemporaryDirectory() as tmp:
        folder = Path(tmp) / arm
        t = Timeline(task)
        result = resume(t, None, [], Script(arm), folder, coordinator=GraphWindow(arm, folder))
        assert result["finished"]
        if arm == "O":
            data = read(folder / "boundary.json")
            assert any(
                e["event_type"] == "transition" and e["status"] == "ACTIVE" for e in t.events
            )
            for name in ("KEEP", "ADAPT"):
                restored, states, mail = restore(data)
                dest = Path(tmp) / name
                out = resume(
                    restored,
                    states,
                    mail,
                    Script(arm, True),
                    dest,
                    data["decision"] if name == "ADAPT" else None,
                    coordinator=GraphWindow("frozen", dest),
                )
                assert out["finished"] and out["tree"] == task["base_tree"]
        return dict(
            arm=arm,
            actions=len([e for e in t.events if e["event_type"] == "action"]),
            graph_version=t.graph_version,
        )


if __name__ == "__main__":
    CONTROL.parent.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(one, ["S", "K", "O"]))
    print(results)
    write(
        CONTROL,
        dict(
            sdk=[r["arm"] for r in results],
            activation=True,
            boundary=True,
            results=results,
            live_model_calls=0,
        ),
    )
