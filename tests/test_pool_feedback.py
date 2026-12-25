"""v364 public evidence boundaries, counterexamples and minimal progress checks."""

import json
from unittest import TestCase

from test_native_v3562 import timeline
from proworksim_coding import pool, pool_feedback as fb, evidence, public_checks, independence


class Feedback(TestCase):
    def setUp(self):
        self.t = t = timeline()
        t.task.update(
            pool="D",
            sfd="pool",
            four_views=True,
            structured=True,
            issue="issue",
            evidence_arm="pair",
        )
        pool.opening(t)

    def test_no_technical_output_channel(self):
        t = self.t
        menu = pool.registry(t, 5000000)
        spec = dict(
            product="diagnosis", question="compatibility", input_case="R1", reason="untrusted claim"
        )
        schema = menu["ADD_MEMBER"].schema
        with self.assertRaises(ValueError):
            schema.model_validate(dict(assignments=[dict(spec, expected_observation="incorrect")]))
        with self.assertRaises(ValueError):
            schema.model_validate(dict(assignments=[dict(spec, input_case="invented outcome")]))
        work, _ = pool.add(t, schema.model_validate(dict(assignments=[spec])).model_dump())
        self.assertNotIn("untrusted claim", json.dumps(work))
        self.assertTrue(work["B"]["needs_candidate"])
        self.assertNotIn("expected_observation", json.dumps(pool.wire(menu, {})))

    def test_binding_separates_independence_and_review(self):
        t = self.t
        t.current["A"] = "edited"
        team, _ = pool.add(
            t, dict(assignments=[dict(product="diagnosis", question="cause", input_case="issue")])
        )
        t.graph(pool.compile_plan(t, team), 2)
        self.assertEqual(independence.routes(t, "A", []), [])
        t.emit("independent_inspection", "B")
        self.assertEqual(independence.routes(t, "A", []), ["B"])
        self.assertEqual(fb.review_state(t, "B")["status"], "not_received")
        t.messages["F1"] = dict(author="A", recipient="B", tree="edited", patch=True)
        self.assertEqual(fb.review_state(t, "B")["status"], "pending_import")
        t.emit("review_import", "B", "F1", status="verified_tree", tree="edited")
        self.assertEqual(fb.review_state(t, "B")["status"], "verified_tree")
        t.current["A"] = "newer"
        self.assertEqual(fb.review_state(t, "B")["status"], "not_received")
        t.parked["B"] = dict(until="candidate")
        self.assertEqual(independence.routes(t, "A", []), [])

    def test_piped_detection(self):
        entry = dict(runner="sympy", command="python bin/test")
        command = "python -m pytest t.py 2>&1 | head"

        def parse(cmd, body, after="same", busy=False):
            obs = dict(output=body, exit_code=0, terminal_busy=busy)
            raw = evidence.check_result(cmd, obs, "same", after, entry)
            return evidence.terminal_blocker(raw, cmd, obs, entry)

        error = "\\x1b[?2004l/opt/test/bin/python: No module named pytest".replace("\\x1b", chr(27))
        self.assertEqual(parse(command, error)["load_failure"]["module"], "pytest")
        self.assertEqual(parse(command, error, "other")["status"], "tree_changed")
        self.assertEqual(parse(command, error, busy=True)["status"], "not_run")
        self.assertEqual(
            parse("python bin/test x | tail", "tests finished: 0 passed, in 0.00 seconds")[
                "status"
            ],
            "no_cases",
        )
        self.assertFalse(evidence.check_feedback(parse(command, "2 passed in 0.3s"))["counted"])
        self.assertIsNone(parse("echo failed", "FAILED"))
        self.assertEqual(
            parse("python -c 'print(2)'", "FAILED")["probe_failure"], "printed_failure_marker"
        )
        self.assertNotIn("load_failure", parse("python -c 'print(2)'", error))

    def test_controlled_discovery(self):
        entry = dict(runner="sympy", command="python bin/test")
        record, result = public_checks.check_public(
            entry, "a", "b", "compare", "tests/test_x.py::case", ["tests/test_x.py"]
        )
        self.assertFalse(result["executed"])
        r = evidence.structured_check(record, entry, "b", "b")
        self.assertEqual(r["available"], ["tests/test_x.py"])
        self.assertFalse(evidence.check_feedback(r)["counted"])

    def test_misses_bounded_and_versioned(self):
        t = self.t

        def observe(suffix, rc=1):
            cmd = "grep -n 'a*b' file" + suffix
            tree = t.current["A"]
            miss = fb.search_miss(
                cmd, dict(before=tree, after=tree, initial_observation=[dict(exit_code=rc)])
            )
            t.last_action["A"] = t.emit("action", "A")
            fb.observe(t, "A", dict(search_miss=miss))
            return miss

        self.assertIsNone(observe(" && false"))
        self.assertIsNone(observe(" || echo missing", 0))
        for i in range(10):
            observe(f" && echo checked{i}")
        self.assertEqual(
            [e["count"] for e in t.events if e["event_type"] == "repeated_no_progress"], [3, 8]
        )
        due = pool.triggers(t, 5000000)
        t.emit("decision_window", "controller", keys=list(due))
        self.assertFalse(pool.triggers(t, 5000000))
        t.current["A"] = "different"
        observe("")
        self.assertFalse(fb.summary(t)["repeat_alerts"])

    def test_contrasting_checks_and_local_history(self):
        t = self.t
        for j in range(6):
            tree = f"tree{j}"
            key = f"V{j}"
            t.current["A"] = tree
            t.registry["items"][key] = dict(tree=tree, author="A", files={"a": 1})
            t.registry["latest"]["A"] = key
        for i, status in enumerate(("failed", "passed")):
            t.emit(
                "check_result",
                "A",
                status=status,
                tests=1,
                invocation="same",
                test_target="t",
                tree=("tree0", "tree5")[i],
            )
        board = fb.summary(t, "A")
        self.assertEqual([x["id"] for x in board["candidates"]], ["V0", "V3", "V4", "V5"])
        self.assertEqual(len(board["contrasting_checks"]), 1)
        self.assertNotIn("candidates", fb.summary(t, "B"))
        self.assertFalse(board["contrasting_checks"][0]["failed"]["owner_current"])
        self.assertTrue(board["contrasting_checks"][0]["passed"]["owner_current"])
