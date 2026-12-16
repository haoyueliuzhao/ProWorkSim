from unittest import TestCase

from proworksim import software_team_v327 as v


class TestDiagnostics(TestCase):
    def test_categories(self):
        for expected, n, rc, line, other in [
            ("NOT_EXECUTED", 0, None, "", {"executed": False}),
            ("TIMEOUT", 0, 1, "", {"timed_out": True}),
            ("COLLECTION_ERROR", 0, 2, "ERROR collecting tests/a.py", {}),
            ("SETUP_ERROR", None, 1, 'File "a.py", line 2\nNameError: missing', {}),
            ("UNKNOWN", None, 1, "", {}),
            ("ZERO_CASES", 0, 5, "", {}),
            ("PASSED", 3, 0, "", {}),
            ("ASSERTION_FAILED", 1, 1, "AssertionError: different", {}),
        ]:
            with self.subTest(expected):
                ex = dict(
                    returncode=rc,
                    stderr=line,
                    counts=dict(tests_run=n, passed=n if rc == 0 else 0, failed=int(n == 1)),
                    **other,
                )
                result = v.test_status(dict(execution=ex, passed=rc == 0))
                self.assertEqual(result["state"], expected)
                self.assertEqual(result["raw_tail"], line)
                self.assertEqual(result["returncode"], rc)

    def test_uncertain_count(self):
        self.assertNotEqual(
            v.test_status(dict(execution=dict(returncode=0), passed=True))["state"], "PASSED"
        )


class TestBinding(TestCase):
    def setUp(self):
        self.a = dict(object_id="a", version_id="v1")
        self.b = dict(object_id="b", version_id="v1")
        self.msg = dict(actor_id="m", recipient="n", sequence=7, body="result")
        self.row = dict(
            worker_id="m",
            source_reference=self.a,
            test_sequence=4,
            diagnostic=dict(state="FAILED", returncode=1),
            requirement_claims=[
                dict(requirement_id="R", public_input="input", expected_result="expected")
            ],
        )

    def test_auto(self):
        d = v.link(self.msg, [self.row], self.a)
        self.assertEqual(d["mode"], "unique_version")
        r = d["checks"][0]
        self.assertEqual(
            [
                r[k]
                for k in [
                    "source_member",
                    "recipient",
                    "requirement_id",
                    "test_sequence",
                    "source_version",
                    "public_input",
                    "expected_result",
                ]
            ],
            ["m", "n", "R", 4, self.a, "input", "expected"],
        )
        self.assertEqual(r["observed_result"]["returncode"], 1)
        self.assertFalse(r["verified"])

    def test_no_imputation(self):
        for row in [
            dict(self.row, test_sequence=8),
            dict(self.row, worker_id="other"),
            dict(self.row, source_reference=self.b),
        ]:
            self.assertFalse(v.link(self.msg, [row], self.a)["checks"])
        self.assertFalse(
            v.link(self.msg, [self.row, dict(self.row, test_sequence=5)], self.a)["checks"]
        )
        self.assertFalse(
            v.link(dict(self.msg, body="test_sequence=5"), [self.row], self.a)["checks"]
        )

    def test_prior_citation_labeled(self):
        msg = dict(self.msg, body="test_sequence=4")
        self.assertFalse(v.link(msg, [self.row], self.b)["checks"][0]["current_at_send"])
        self.assertEqual(
            v.link(dict(msg, fixed_reference=self.b), [self.row], self.b)["checks"], []
        )


class TestStable(TestCase):
    def test_graph_only(self):
        f = v.Fit()
        graph = dict(
            members={"m": "live"},
            version=1,
            work={"t": dict(owner="m", completed=False, children=[], dependencies=[])},
        )

        def step(i):
            return f.update(
                graph,
                i,
                dict(worker_id="m", decision=dict(action="read_file"), response=dict(ok=True)),
                None,
                None,
                [],
                ["1"],
            )

        self.assertTrue(step(1))
        graph["version"] = 2
        f.feedback(
            {},
            dict(
                status="CHANGE",
                completed=[dict(operation="OWNER", member="m", task="t")],
                version_after=2,
            ),
        )
        self.assertIsNone(step(2))
