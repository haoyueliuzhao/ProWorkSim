"""Scripted OpenHands integration on disposable copies of one real repository."""

import json
import re
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from proworksim_coding.actor import public_task
from proworksim_coding.team import run
from proworksim_coding.model import DEFAULT_MODEL
from proworksim_coding.strategy import fixed


class Script:
    model = DEFAULT_MODEL

    def __init__(self, solo):
        self.solo = solo
        self.count = Counter()
        self.calls = []

    @property
    def used(self):
        return len(self.calls) * 100

    @property
    def remaining(self):
        return 5000000 - self.used

    def __call__(self, member, wire):
        tools = [t["function"]["name"] for t in wire["tools"]]
        text = json.dumps(wire["messages"], ensure_ascii=False)
        self.count[member] += 1
        n = self.count[member]
        if member == "OSA":
            assert tools == ["organization"] and "PRIVATE_" not in text
            plan = fixed()
            plan["team"][1]["duty"] = "implement" if n == 1 else "review"
            op = "organization"
            args = dict(choice="CHANGE", **plan) if n <= 2 else dict(choice="KEEP")
        else:
            expected = {"terminal", "file_editor", "finish", "think", "task_tracker"}
            if not self.solo:
                expected.add("share")
            assert set(tools) == expected, tools
            if self.cutoff and n == 2:
                return dict(stop=True)
            op = "terminal"
            if self.solo or member == "B":
                if n == 1:
                    args = dict(
                        command="export PRIVATE_STATE=retained; printf 'answer = 42\\n' > pws_probe.py"
                    )
                elif n == 2:
                    op, args = "file_editor", dict(command="view", path="/testbed/pws_probe.py")
                elif n == 3:
                    assert "answer = 42" in text
                    args = dict(command='test "$PRIVATE_STATE" = retained && echo PRIVATE_OK')
                elif n == 4 and not self.solo:
                    assert "PRIVATE_OK" in text
                    op, args = (
                        "share",
                        dict(recipient="A", message="snapshot ready", attach_patch=True),
                    )
                elif n == 5:
                    args = dict(command="echo 'answer = 99' > pws_probe.py")
                else:
                    op, args = "finish", dict(message="Done")
            elif n == 1:
                args = dict(command="test ! -e pws_probe.py && echo SOLO_TREE")
            elif n < 5:
                args = dict(command="test ! -e pws_probe.py && git status --short")
            elif n == 5:
                assert "PRIVATE_OK" not in text and "snapshot ready" in text
                patch = re.search(r"/tmp/pws-share-[a-zA-Z0-9_-]+/[a-f0-9]{64}\.patch", text)[0]
                args = dict(
                    command=f"test ! -e pws_probe.py && git apply {patch} && python -c 'from pws_probe import answer; assert answer == 42' && echo ACCEPTED"
                )
            elif n == 6:
                assert "ACCEPTED" in text
                args = dict(command="cat pws_probe.py")
            else:
                op, args = "finish", dict(message="Ready")
        self.calls.append([member, op])
        return dict(
            id=uuid4().hex,
            model=self.model,
            object="chat.completion",
            created=1,
            choices=[
                dict(
                    index=0,
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            dict(
                                type="function",
                                id=uuid4().hex,
                                function=dict(name=op, arguments=json.dumps(args)),
                            )
                        ],
                    ),
                )
            ],
            usage=dict(prompt_tokens=70, completion_tokens=30, total_tokens=100),
        )


def check(task, arm, out):
    cutoff = arm == "budget"
    scripted = Script(arm in {"S", "budget"})
    scripted.cutoff = cutoff
    ending = run(task, "S" if cutoff else arm, scripted, out)
    events = list(map(json.loads, (out / "events.jsonl").read_text().splitlines()))
    steps = [x for x in events if x["kind"] == "step"]
    assert all(a["exit_code"] == 0 for x in steps for a in x["actions"] if a["tool"] == "terminal")
    assert ending["finished"] != cutoff and ending["member"] == "A"
    if cutoff:
        assert ending["termination"] == "budget"
    changes = json.loads((out / "prediction.json").read_text())["model_patch"]
    assert (
        "+answer = 42" in changes
        and "+answer = 99" not in changes
        and changes.count("diff --git ") == 1
    ), changes[:500]
    if arm == "D":
        shares = [x for x in events if x["kind"] == "share"]
        assert [i for e in steps for i in e["received"]] == [s["id"] for s in shares]
        assert shares[0]["digest"] == ending["digest"] != shares[1]["digest"]
        assert [x["result"]["status"] for x in events if x["kind"] == "organization"] == [
            "change",
            "change",
            "keep",
        ]
    return dict(
        arm=arm,
        containers=len(set(s["member"] for s in steps)),
        steps=len(steps),
        tree=ending["tree"],
        digest=ending["digest"],
        finish=ending["finished"],
        sdk_requests=dict(scripted.count),
        termination=ending["termination"],
        received=sum(len(e["received"]) for e in steps),
    )


if __name__ == "__main__":
    task = public_task("artifacts/local-v335/protocol.json", "pydata__xarray-4687")
    with TemporaryDirectory() as tmp:
        try:
            data = [
                check(task, arm, Path(tmp) / arm) for arm in sys.argv[1:] or ["D", "S", "budget"]
            ]
            assert len({d["tree"] for d in data}) == 1
            print(
                json.dumps(
                    dict(
                        instance=task["instance_id"],
                        scripted=True,
                        real_model_calls=0,
                        controls=data,
                    ),
                    indent=2,
                )
            )
        except BaseException:
            for p in Path(tmp).glob("*/*.log"):
                print(p, p.read_text(errors="replace")[-1250:], file=sys.stderr)
            raise
