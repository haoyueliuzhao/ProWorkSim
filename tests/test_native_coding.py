"""Controller tests using no Docker, model, benchmark data or simulator modules."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from proworksim_coding.team import run, store
from proworksim_coding.strategy import fixed, validate
from proworksim_coding.model import Local

TASK = dict(
    instance_id="example",
    actor_head="abc",
    base_tree="first",
    issue="improve",
    requirements={"R1": "improve"},
)


class Session:
    def __init__(self, task, name, team, folder, model):
        self.name = name
        self.turns = []
        self.closed = False

    def close(self):
        self.closed = True

    def turn(self, r, model):
        self.turns.append(r)
        i = len(self.turns)
        report = dict(message=f"report {i}", recipient="A")
        return dict(
            status="finished" if self.name == "A" and i == 4 else "paused",
            before="a",
            after="a",
            actions=[dict(tool="terminal", exit_code=1 if self.name == "A" else 0)],
            outbox=[] if self.name == "A" else [report],
        )

    def export(self):
        return dict(tree="a", digest=hashlib.sha256(b"").hexdigest(), patch="")


class Planner:
    model = "fixture"
    used = 0
    remaining = 100000

    def __init__(self, choices):
        self.choices = iter(choices)

    def __call__(self, member, wire):
        assert member == "OSA"
        self.used += 1
        return {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "organization",
                                    "arguments": json.dumps(next(self.choices)),
                                }
                            }
                        ]
                    },
                }
            ]
        }


class TestNative(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sessions = {}

    def start(self, *args):
        self.assertNotIn(args[1], self.sessions)
        session = Session(*args)
        self.sessions[session.name] = session
        return session

    def test_dynamic_resume(self):
        more = fixed()
        more["team"].append(dict(member="C", duty="diagnose", scope=["R1"]))
        model = Planner(
            [
                dict(choice="KEEP"),
                dict(choice="CHANGE", **fixed(True)),
                dict(choice="CHANGE", **more),
                {"choice": "BAD"},
            ]
        )
        summary = run(TASK, "D", model, self.root / "D", factory=self.start)
        self.assertTrue(summary["finished"])
        self.assertEqual([len(s.turns) for s in self.sessions.values()], [4, 3, 2])
        self.assertTrue(all(s.closed for s in self.sessions.values()))
        self.assertEqual(self.sessions["A"].turns[1]["mail"][0]["author"], "B")
        history = list(map(json.loads, (self.root / "D/events.jsonl").read_text().splitlines()))
        self.assertEqual(
            [e["result"]["status"] for e in history if e["kind"] == "organization"],
            ["keep", "change", "change", "invalid"],
        )
        self.assertTrue(summary["undelivered"]["A"])

    def test_frozen(self):
        for arm, choices in [("K", []), ("I", [dict(choice="KEEP")])]:
            self.sessions.clear()
            model = Planner(choices)
            self.assertTrue(run(TASK, arm, model, self.root / arm, factory=self.start)["finished"])
            self.assertEqual(model.used, len(choices))
            self.assertEqual(len(self.sessions), 2)

    def test_proposal_and_digest(self):
        plan = dict(choice="CHANGE", **fixed())
        plan["team"][1]["after"] = "A"
        plan["team"][0]["after"] = "B"
        with self.assertRaises(ValueError):
            validate(plan, TASK["requirements"])
        with self.assertRaises(ValueError):
            store(self.root, {"patch": "", "digest": "abc"})

    def test_shared_account(self):
        model = Local("fake", self.root, 500)
        barrier = Barrier(2)

        def post(path, data):
            if path == "/tokenize":
                return {"count": 100}
            self.assertTrue(data["chat_template_kwargs"]["enable_thinking"])
            self.assertEqual(data["max_tokens"], 50)
            barrier.wait(timeout=5)
            return dict(model=model.model, usage=dict(total_tokens=140))

        model.post = post
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda name: model(name, dict(messages=[], max_tokens=50)), ("A", "OSA")))
        self.assertEqual((model.used, model.held, model.remaining), (280, 0, 220))
        # No further call fits after the remaining allocation drops.
        model.post = lambda path, data: (
            {"count": 190} if path == "/tokenize" else self.fail("unfunded")
        )
        self.assertEqual(model("B", dict(messages=[])), {"stop": True})

    def test_failure_cleanup(self):
        def startup(*args):
            if args[1] == "B":
                raise RuntimeError("actor unavailable")
            return self.start(*args)

        with self.assertRaises(RuntimeError):
            run(TASK, "K", Planner([]), self.root / "failed", factory=startup)
        self.assertTrue(self.sessions["A"].closed)
