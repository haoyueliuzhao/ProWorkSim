"""Protocol boundary checks without a model service."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
from unittest import TestCase

from proworksim_coding.independent import FIELDS, analyze
from proworksim_coding.team import run
from test_native_coding import Session, TASK


class Notes:
    model = "fixture"
    used = 0

    def __call__(self, member, wire):
        assert member in ("A", "B")
        assert "report 1" not in json.dumps(wire)
        self.used += 10
        data = {k: member for k in FIELDS} if member == "B" else {}
        fn = dict(name="record_analysis", arguments=json.dumps(data))
        return dict(
            usage=dict(total_tokens=10),
            choices=[
                dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))
            ],
        )


class Independence(TestCase):
    def test_partial_record_does_not_stop_delivery(self):
        sessions = {}

        def start(*args):
            actor = Session(*args)
            sessions[actor.name] = actor
            return actor

        with TemporaryDirectory() as tmp:
            result = run(TASK, "K1", Notes(), Path(tmp) / "K1", factory=start)
            log = list(map(json.loads, (Path(tmp) / "K1/events.jsonl").read_text().splitlines()))
        self.assertTrue(result["finished"])
        self.assertEqual(result["tokens"], 20)
        self.assertEqual(
            [e["status"] for e in log if e["kind"] == "independent"], ["invalid", "recorded"]
        )
        a, b = sessions["A"].turns, sessions["B"].turns
        self.assertEqual(a[0]["mail"], [])
        self.assertEqual(a[1]["mail"][0]["id"], "F1")
        self.assertIsNone(a[1]["private_note"])
        self.assertEqual(b[1]["private_note"], {k: "B" for k in FIELDS})
        self.assertIsNone(b[2]["private_note"])
        self.assertEqual([t["capture"] for t in a], [True, False, False, False])

    def test_no_unbudgeted_retry(self):
        self.assertEqual(analyze(lambda *_: dict(stop=True), TASK, "A", []), dict(status="budget"))

    def test_no_extra_calls_in_generic_pair(self):
        class NoCall(Notes):
            def __call__(self, *args):
                raise AssertionError("unexpected additional call")

        with TemporaryDirectory() as tmp:
            self.assertTrue(
                run(TASK, "K0", NoCall(), Path(tmp) / "K0", factory=Session)["finished"]
            )


class ReceiptReview(TestCase):
    def test_sdk_mail_without_worker_input_not_exposed(self):
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
        self.addCleanup(sys.path.pop, 0)
        from audit_v338 import row

        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            home = work / "generation/K1/task"
            calls = home / "calls/A/id"
            calls.mkdir(parents=True)
            share = dict(
                kind="share",
                author="B",
                recipient="A",
                message="claim",
                details={},
                tree="v",
                mode="explicit",
                digest=None,
            )
            events = [
                dict(share, id="F1"),
                dict(share, id="F2"),
                dict(
                    kind="step",
                    member="A",
                    received=["F1", "F2"],
                    responses=["m"],
                    after="v",
                    actions=[],
                ),
            ]
            (home / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
            (calls / "response.json").write_text(
                json.dumps(
                    dict(
                        id="m",
                        usage=dict(prompt_tokens=4, completion_tokens=2, total_tokens=6),
                        choices=[dict(message={})],
                    )
                )
            )
            (calls / "request.json").write_text(
                json.dumps(
                    dict(
                        tools=[{}],
                        messages=[
                            dict(role="user", content="[Finding F1 from B, source tree v]"),
                            dict(role="assistant", content="[Finding F2 from B, source tree v]"),
                        ],
                    )
                )
            )
            r = row(work, "task", "K1", {})
            self.assertEqual(r["exposed"], 1)
            self.assertEqual(r["findings"]["F1"]["first_input"], "m")
            self.assertIsNone(r["findings"]["F1"]["review"]["adopted"])
            self.assertIsNone(r["findings"]["F2"]["first_input"])
