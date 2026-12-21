"""No model access. Real SDK, real checkout edit, ordinary submission."""

from tempfile import TemporaryDirectory
from pathlib import Path
import json
from check_v354_sdk import Trial, Script, answer, execute, opening, ROOT, public_task


from proworksim_coding.native_single import run_single


class Solo(Script):
    def __call__(self, m, wire):
        assert m == "A"
        self.calls[m] += 1
        self.used += 100
        self.tools = sorted(f["function"]["name"] for f in wire["tools"])
        assert set(self.tools) == {"terminal", "file_editor", "finish", "think", "task_tracker"}
        text = json.dumps(wire["messages"])
        assert "CURRENT ORGANIZATION" not in text and "LOCAL WORKSPACE" not in text
        if self.calls[m] == 1:
            return answer("terminal", dict(command="echo native_marker > native-checkout"))
        if self.calls[m] == 2:
            return answer("terminal", dict(command="cat native-checkout"))
        assert self.calls[m] == 3 and "native_marker" in text
        return answer("finish", dict(message="scripted submission"))


def main():
    task = public_task(ROOT / "artifacts/local-v355/qualified.json", "django__django-11880")
    task.update(reliable=True, contract_v354=True, trial356=True, adaptive=True)
    with TemporaryDirectory() as path:
        p = Path(path)
        single = Solo()
        try:
            term = run_single(task, single, p / "solo")
        except Exception:
            print((p / "solo/A.log").read_text()[-1800:])
            raise
        assert (
            term["finished"]
            and term["tokens"] == 300
            and "native_marker" in (p / "solo/prediction.json").read_text()
        )
        build = Trial("opening")
        point = opening(task, build, p / "opening")
        crew = Trial("G01", build.used)
        end, g = execute(task, "G01", crew, p / "team", boundary=point)
        assert end["finished"] and crew.received and crew.calls["OSA"]
        assert not any(
            "CHANGE_STRUCTURE" in e["operations"]
            for e in g.events
            if e["event_type"] == "graph_commit"
        )
        print(
            json.dumps(
                dict(
                    scripted=True,
                    solo_tools=single.tools,
                    checkout_preserved=True,
                    native_agent=True,
                    solo_delivery=term["delivery_status"],
                    team_delivery=end["delivery_status"],
                    team_received=crew.received,
                    scheduling_calls=crew.calls["OSA"],
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
