"""Reviewed examples and contract tests. No benchmark oracle, network or GPU."""

from copy import deepcopy
from pathlib import Path
import json
from unittest import TestCase
from jsonschema import Draft7Validator

from proworksim_coding import reliability as rt
from proworksim_coding.adaptive import compile_answer, tools, assignment, risks
from proworksim_coding.temporal import Timeline
from proworksim_coding.graph_window import GraphWindow, initialize
from proworksim_coding.worker import project_wire
from proworksim_coding.runtime_contract import check_surface, share_error
from proworksim_coding.contracts import waiting
from proworksim_coding.evidence import terminal_blocker, check_result

ROOT = Path(__file__).resolve().parents[1]


def graph():
    t = Timeline(
        dict(
            base_tree="base",
            requirements={"R1": "expected behavior", "R2": "reproduction example"},
            flow=True,
            verification=True,
            adaptive=True,
            reliable=True,
        )
    )
    initialize(t, None, "K")
    return t


def call(t, name, **args):
    return compile_answer(
        dict(
            choices=[
                dict(
                    finish_reason="tool_calls",
                    message=dict(
                        tool_calls=[dict(function=dict(name=name, arguments=json.dumps(args)))]
                    ),
                )
            ]
        ),
        t,
        [],
    )


def proposal(t):
    return call(
        t,
        "CHANGE",
        team=[
            dict(member="A", needs=[dict(producer="B", kind="report", wait="hard")]),
            dict(member="B", needs=[]),
        ],
    )


def fixture():
    t = graph()
    r = t.plan["team"]
    r[0]["scope"] = ["R1"]
    r[1]["scope"] = ["R2"]

    def status(team, required):
        flags = rt.coverage(team, t.task["requirements"], required)
        return next(iter(flags), "covered").split("/")[0]

    actual = [status(r, ["R1"]), status([dict(r[1], scope=[])], []), status(r, ["R1", "R2"])]
    row = dict(files={"a.py": "new"}, deliveries=["F1"])
    t.messages["F1"] = dict(file_seen=None)
    actual.append(rt.product_state(t, row, "A"))
    t.messages["F1"]["file_seen"] = 9
    actual.append(rt.product_state(t, row, "A"))
    t.registry["current_files"]["A"] = {"a.py": "new"}
    actual.append(rt.product_state(t, row, "A"))
    t = graph()
    GraphWindow("O", None).apply(t, proposal(t))
    assert waiting(t, "A")
    actual.append(rt.progress(t, "A", ["other"]))
    return actual


class Contract(TestCase):
    def test_reviewed_cases(self):
        expected = json.loads((ROOT / "artifacts/local-v352r/reviewed-cases.json").read_bytes())
        self.assertEqual(fixture(), [x[2] for x in expected["cases"]])

    def test_invalid_transaction(self):
        t = graph()
        window = GraphWindow("O", None)
        d = proposal(t)
        before = deepcopy(vars(t))
        d["plan"]["team"][0]["needs"][0]["producer"] = "C"
        with self.assertRaises(ValueError):
            window.apply(t, d)
        self.assertEqual(before, vars(t))
        self.assertIsNone(window.proposal)

    def test_resource_failure_before_commit(self):
        t = graph()
        w = GraphWindow("O", None)

        def fail(m):
            raise OSError(m)

        w.provision = fail
        w.runtime = ({"A": None, "B": None},)
        d = call(t, "CHANGE", team=[dict(member="C", role="verify", angle="regression")])
        before = deepcopy(vars(t))
        with self.assertRaises(OSError):
            w.apply(t, d)
        self.assertEqual(before, vars(t))

    def test_contract_in_all_arms(self):
        for g, (change, schedule) in rt.FACTORS.items():
            t = graph()
            t.task["factor"] = g
            for item in tools(t, []):
                spec = item["function"]
                Draft7Validator.check_schema(spec["parameters"])
                self.assertTrue(change or spec["name"] != "CHANGE")
                if not schedule:
                    self.assertFalse(
                        {"next", "focus_events"} & spec["parameters"]["properties"].keys()
                    )
            if not change:
                with self.assertRaises(ValueError):
                    proposal(t)
            if not schedule:
                with self.assertRaises(ValueError):
                    call(t, "KEEP", next="A")
            if schedule:
                with self.assertRaises(ValueError):
                    call(t, "KEEP", focus_events=[999])
            if change:
                self.assertTrue(proposal(t))

    def test_pending_work_and_required_recipient(self):
        t = graph()
        GraphWindow("O", None).apply(t, proposal(t))
        self.assertEqual(assignment(t, "B")["required_reports"], ["A"])
        self.assertEqual(rt.progress(t, "A", []), "independent_only")
        t.send(
            dict(
                id="F1", author="B", recipient="A", message="evidence", tree="base", sent_at=t.clock
            )
        )
        self.assertEqual(rt.progress(t, "A", ["F1"]), "ready")
        self.assertFalse(waiting(t, "A"))
        self.assertFalse(assignment(t, "B")["required_reports"])

    def test_surface(self):
        for direct, replies in [([], {}), (["B"], {}), (["B", "C"], {"F1": "C"})]:
            t = graph()
            route = t.routing("A")
            route.update(
                direct=direct, reply_ids=list(replies), reply_authors=replies, reliable=True
            )
            header, common, body, guide = route["context"].split("\n", 3)
            state = json.loads(body)
            state["coordination"] = {"phase": "collaboration"}
            route["context"] = "\n".join((header, common, json.dumps(state), guide))

            def fn(name):
                return dict(
                    type="function",
                    function=dict(
                        name=name,
                        description="",
                        parameters=dict(
                            type="object",
                            properties=dict(
                                message=dict(type="string"), summary=dict(type="string")
                            ),
                            required=["message"],
                        ),
                    ),
                )

            wire = project_wire(dict(messages=[], tools=[fn("share"), fn("finish")]), route)
            c = check_surface(wire)["capabilities"]
            self.assertEqual(c["replies"], replies)
            if replies:
                self.assertIsNone(share_error(c, "C", "F1", "checked"))
                self.assertTrue(share_error(c, "B", "F1", "checked"))
            else:
                self.assertTrue(share_error(c, "B", "", "adopted"))
            if not replies:
                wire["messages"][-1]["content"] += " Use reply_to"
                # Inject an actual directive in the next_action field.
                wire["messages"][-1]["content"] = wire["messages"][-1]["content"].replace(
                    "Compare the current", "Use reply_to. Compare the current"
                )
                with self.assertRaises(ValueError):
                    check_surface(wire)

    def test_delivery_identity_and_distinct_endpoints(self):
        t = graph()
        t.current["A"] = "one"
        check = dict(tree="one", event=1, status="passed", tests=1, target="suite")
        t.checks["A"] = [check]
        rt.observe_delivery(t, "A", dict(before="one", after="one", status="paused", check=check))
        self.assertEqual(t.delivery["state"], "VALIDATED")
        t.current["A"] = "two"
        rt.observe_delivery(t, "A", dict(before="one", after="two", status="paused", check=check))
        self.assertIsNone(t.delivery["check"])
        for why, explicit, state in [
            ("budget", True, "BUDGET_EXHAUSTED"),
            ("finished", False, "DELIVERY_BLOCKED"),
            ("finished", True, "DELIVERED"),
        ]:
            self.assertEqual(
                rt.final_state(
                    dict(finished=why == "finished", termination=why, explicit_finish=explicit)
                ),
                state,
            )
        self.assertTrue(rt.protect(t, 100000))

    def test_pipes_never_certify(self):
        cmd = "python -m pytest tests/t.py | tail"
        obs = dict(output="92 passed, 8 skipped in 1.02s", exit_code=0)
        cfg = {"runner": "pytest"}
        chk = terminal_blocker(check_result(cmd, obs, "one", "one", cfg), cmd, obs, cfg)
        self.assertNotEqual(chk["status"], "passed")

    def test_no_credit_for_transport_copies(self):
        t = graph()
        row = {"files": {"copy.patch": "x"}, "deliveries": []}
        self.assertEqual(rt.product_state(t, row, "A"), "auxiliary")
        t.plan["team"][0]["scope"] = ["R1"]
        self.assertFalse(any(k.startswith("unowned") for k in risks(t)))
