"""Public contract -> actual graph compiler -> publication, with generated member permutations."""

from itertools import permutations, count
from copy import deepcopy
import json
from unittest import TestCase
from jsonschema import Draft7Validator

from proworksim_coding import reliability as rt
from proworksim_coding.decision_contract import contract, decide, decode, wire, SELECTION
from proworksim_coding.temporal import Timeline
from proworksim_coding.graph_window import GraphWindow, initialize
from proworksim_coding.contracts import waiting
from proworksim_coding.coordination_evidence import feed, acknowledge

counter = count()


def answer(**ops):
    calls = [dict(function=dict(name=k, arguments=json.dumps(v))) for k, v in ops.items()]
    return dict(
        id=str(next(counter)),
        usage=dict(total_tokens=1),
        choices=[dict(finish_reason="tool_calls", message=dict(tool_calls=calls))],
    )


class Script:
    remaining = 4000000

    def __init__(self, *answers):
        self.sequence = iter(answers)

    def __call__(self, m, req):
        return next(self.sequence)


def graph(a="A", arm="G11"):
    t = Timeline(
        dict(
            base_tree="base",
            issue="behavior",
            requirements={"R1": "behavior"},
            flow=True,
            verification=True,
            adaptive=True,
            reliable=True,
            contract_v354=True,
            factor=arm,
        )
    )
    m = Script(
        answer(SELECT_TEAM=dict(team=[dict(member=a, role="implement", angle="behavior")])),
        answer(CONNECT_TEAM={}),
    )
    initialize(t, m, "O")
    return t


def apply(t, w, **ops):
    decision = decide(t, Script(answer(**ops)), {})
    w.apply(t, decision)
    return decision


class Contract(TestCase):
    def test_capabilities_and_keep(self):
        for arm, (struct, schedule) in rt.FACTORS.items():
            t = graph(arm=arm)
            w = GraphWindow("O", None)
            if arm == "G00":
                self.assertEqual(contract(t), [])
                with self.assertRaises(ValueError):
                    wire(t, {})
                continue
            req = wire(t, {})
            menu = {i["function"]["name"]: i["function"]["parameters"] for i in req["tools"]}
            self.assertEqual("CHANGE_STRUCTURE" in menu, struct)
            self.assertEqual("SET_SCHEDULE" in menu, schedule)
            for name, spec in menu.items():
                Draft7Validator.check_schema(spec)
                self.assertIn(name, req["messages"][0]["content"])
            t.queue = ["A"]
            w.focal = {"A": [1]}
            plan = deepcopy(t.plan)
            d = apply(t, w, KEEP={})
            self.assertEqual(
                (t.plan, t.graph_version, t.queue, w.focal), (plan, 1, ["A"], {"A": [1]})
            )
            with self.assertRaises(ValueError):
                w.apply(t, d)
            apply(t, w, ABSTAIN=dict(reason="cost"))
            bad = [
                answer(KEEP=dict(pause=[])),
                answer(KEEP={}, ABSTAIN=dict(reason="cost")),
                answer(ABSTAIN={}),
                answer(CHANGE_STRUCTURE=dict(next="A")),
                answer(SET_SCHEDULE=dict(next_member="A", focus_events=[999999])),
            ]
            if not struct:
                bad.append(answer(CHANGE_STRUCTURE=dict(team=[dict(member="A", check="entry")])))
            if not schedule:
                bad.append(answer(SET_SCHEDULE=dict(next_member="A")))
            before = deepcopy(vars(t))
            for a in bad:
                with self.assertRaises(ValueError):
                    decode(a, t)
            self.assertEqual(vars(t), before)

    def test_generated_sequences(self):
        for a, b in permutations("ABCD", 2):
            t = graph(a)
            w = GraphWindow("O", None)
            apply(
                t,
                w,
                CHANGE_STRUCTURE=dict(
                    team=[dict(member=b, role="analyst", angle="alternative", contacts=[a])]
                ),
                SET_SCHEDULE=dict(next_member=b),
            )
            self.assertEqual((set(t.package), t.queue), ({a, b}, [b]))
            t.queue.clear()

            def need(x):
                return [dict(producer=x, kind="report", wait="hard")]

            apply(t, w, CHANGE_STRUCTURE=dict(team=[dict(member=a, needs=need(b))]))
            self.assertTrue(waiting(t, a))
            for patch in [
                dict(pause=[b]),
                dict(team=[dict(member=b, needs=need(a))]),
                dict(team=[dict(member=a, contacts=[a])]),
            ]:
                with self.assertRaises(ValueError):
                    decode(answer(CHANGE_STRUCTURE=patch), t)
            t.send(
                dict(
                    id="F1",
                    author=b,
                    recipient=a,
                    message="independent evidence",
                    tree="base",
                    sent_at=t.clock,
                )
            )
            self.assertFalse(waiting(t, a))
            self.assertFalse(t.messages["F1"]["seen"])
            self.assertEqual(feed(t, b), [])
            acknowledge(t, a, feed(t, a), "r")
            self.assertEqual(feed(t, a), [])
            t.seen("F1", a, "r")
            self.assertFalse(t.messages["F1"].get("applied"))
            apply(t, w, CHANGE_STRUCTURE=dict(team=[dict(member=a, needs=[])]))
            apply(
                t,
                w,
                CHANGE_STRUCTURE=dict(
                    team=[dict(member=a, deliver_to=b), dict(member=b, deliver_to="none")],
                    integrator=b,
                ),
            )
            self.assertEqual(t.plan["integrator"], b)
            apply(
                t,
                w,
                CHANGE_STRUCTURE=dict(
                    team=[dict(member=b, role="implement", contacts=[])], pause=[a]
                ),
            )
            self.assertEqual(set(t.package), {b})
            self.assertIn(a, t.suspended)
            self.assertEqual(t.graph_version, 6)

    def test_stage_repair_and_rollback(self):
        t = graph()
        w = GraphWindow("O", None)
        bad = answer(KEEP={"pause": []})
        good = answer(KEEP={})
        d = decide(t, Script(bad, good), {})
        self.assertEqual([e["status"] for e in t.events[-2:]], ["invalid", "accepted"])
        t.emit("new_evidence", "A")
        with self.assertRaises(ValueError):
            w.apply(t, d)
        with self.assertRaises(ValueError):
            decide(t, Script(good), {})
        w.runtime = ({},)

        def fail(m):
            raise RuntimeError("cannot create actor")

        w.provision = fail
        d = decide(
            t,
            Script(
                answer(
                    CHANGE_STRUCTURE=dict(
                        team=[dict(member="B", role="analyst", angle="alternative")]
                    )
                )
            ),
            {},
        )
        before = deepcopy(vars(t))
        with self.assertRaises(RuntimeError):
            w.apply(t, d)
        self.assertEqual(before, vars(t))

    def test_delivery(self):
        t = graph()
        rt.lifecycle(t, "ACTIVE")
        check = dict(tree="base", status="passed", tests=2, target="api")
        t.checks["A"].append(dict(check, event=2))
        rt.observe_delivery(
            t, "A", dict(before="base", after="base", status="running", check=check)
        )
        self.assertEqual(t.delivery["state"], "VALIDATED")
        t.current["A"] = "new"
        rt.observe_delivery(t, "A", dict(before="base", after="new", status="running", check=check))
        self.assertIsNone(t.delivery["check"])
        with self.assertRaises(ValueError):
            rt.lifecycle(t, "DELIVERED", digest="x")
        rt.lifecycle(t, "EXPORTING")
        self.assertEqual(
            rt.final_state(dict(termination="budget", finished=True, explicit_finish=True)),
            "BUDGET_EXHAUSTED",
        )
        rt.lifecycle(t, "BUDGET_EXHAUSTED", digest="x")
        with self.assertRaises(ValueError):
            rt.lifecycle(t, "DELIVERED", digest="x")

    def test_independent_schedule_fields(self):
        t = graph()
        idx = t.emit("produced", "A")
        for label, (member, focus) in SELECTION.items():
            t.task["selection"] = label
            spec = next(
                (
                    x["function"]["parameters"]["properties"]
                    for x in contract(t)
                    if x["function"]["name"] == "SET_SCHEDULE"
                ),
                {},
            )
            self.assertEqual(member, "next_member" in spec)
            self.assertEqual(focus, "focus_events" in spec)
            if focus:
                d = apply(t, GraphWindow("O", None), SET_SCHEDULE=dict(focus_events=[idx]))
                self.assertEqual(
                    (d["action"], d["order"], d["focus_events"]), ("SET_SCHEDULE", [], [idx])
                )
            if not member:
                with self.assertRaises(ValueError):
                    decode(answer(SET_SCHEDULE=dict(next_member="A")), t)

    def test_opening_relationships_repair_only_second_stage(self):
        t = Timeline(graph().task.copy())
        roster = dict(
            team=[
                dict(member="A", role="implement", angle="behavior"),
                dict(member="B", role="analyst", angle="alternative"),
            ],
            integrator="A",
        )
        bad = answer(CONNECT_TEAM={"A": {"contacts": ["C"]}})
        m = Script(
            answer(SELECT_TEAM=dict(team=roster["team"])),
            bad,
            answer(CONNECT_TEAM={"A": {"contacts": ["B"]}}),
        )
        initialize(t, m, "O")
        self.assertEqual(
            [
                (e["snapshot"]["stage"], e["status"])
                for e in t.events
                if e["event_type"] == "assessment"
            ],
            [("roster", "selected"), ("relations", "invalid"), ("relations", "accepted")],
        )
        self.assertEqual(t.plan["team"][0]["contacts"], ["B"])
        self.assertEqual(t.graph_version, 1)
        t = Timeline(t.task.copy())
        with self.assertRaises(ValueError):
            decode(
                answer(
                    CONNECT_TEAM={"B": dict(needs=[dict(producer="C", kind="report", wait="hard")])}
                ),
                t,
                roster,
            )
        duplicate = answer(SELECT_TEAM=roster)
        duplicate["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = (
            '{"team":[],"team":[]}'
        )
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            decode(duplicate, t)
        self.assertIsNone(t.plan)

    def test_owner_is_selected_and_cycle_is_explained(self):
        t = Timeline(graph().task.copy())
        people = [
            dict(member="C", role="verify", angle="entry"),
            dict(member="A", role="implement", angle="behavior"),
        ]
        with self.assertRaises(ValueError):
            decode(answer(SELECT_TEAM=dict(team=people, integrator="D")), t)
        selection = decode(answer(SELECT_TEAM=dict(team=people)), t)
        self.assertEqual(selection["integrator"], "C")
        cycle = {
            x: dict(needs=[dict(producer=y, kind="report", wait="soft")])
            for x, y in [("A", "C"), ("C", "A")]
        }
        with self.assertRaisesRegex(ValueError, "A -> C -> A|C -> A -> C"):
            decode(answer(CONNECT_TEAM=cycle), t, selection)
        result = decode(
            answer(CONNECT_TEAM={"A": {"contacts": ["C"]}, "C": {"contacts": ["A"]}}), t, selection
        )
        self.assertEqual(result["plan"]["integrator"], "C")
        self.assertEqual(result["plan"]["team"][0]["member"], "A")

    def test_request_snapshot_after_history_resize(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from proworksim_coding.model import Local
        from proworksim_coding.decision_contract import digest

        with TemporaryDirectory() as tmp:
            m = Local(None, Path(tmp))
            m.audit_contract = m.fit_history = True
            sizes = iter([100000, 4000])

            def respond(path, data):
                if path == "/tokenize":
                    return dict(count=next(sizes))
                return dict(model=m.model, id="test", usage=dict(total_tokens=4020))

            m.post = respond
            req = wire(graph(), {})
            req["messages"].append(dict(role="tool", content="X" * 6000))
            m("A", req)
            p = next(Path(tmp).glob("calls/A/*/snapshot.json"))
            snapshot = json.loads(p.read_bytes())
            final = json.loads(p.with_name("request.json").read_bytes())
            self.assertEqual(snapshot["prompt_hash"], digest(final["messages"]))
            self.assertNotEqual(snapshot["prompt_hash"], digest(req["messages"]))
            self.assertEqual(snapshot["schema_hash"], digest(req["tools"]))
            self.assertEqual((m.used, m.held), (4020, 0))

    def test_conflicting_calls_are_immutable_options(self):
        for val in (
            dict(choice="KEEP"),
            dict(choice="SET_SCHEDULE"),
            dict(choice="WITHDRAW"),
            dict(choice="KEEP", next_member="A"),
            dict(choice="CHANGE_STRUCTURE"),
        ):
            t = graph()
            e = t.emit("produced", "A")
            first = answer(SET_SCHEDULE={"next_member": "A", "focus_events": [e]}, KEEP={})
            result = decide(t, Script(first, answer(RESOLVE=val)), {})
            self.assertEqual(t.events[-1]["snapshot"]["capabilities"], ["RESOLVE"])
            if val == dict(choice="KEEP") or val == dict(choice="SET_SCHEDULE"):
                self.assertEqual(result["resolves"], first["id"])
                self.assertEqual(
                    result["focus_events"], [e] if val["choice"] == "SET_SCHEDULE" else []
                )
                GraphWindow("O", None).apply(t, result)
                self.assertEqual(t.queue, ["A"] if val["choice"] == "SET_SCHEDULE" else [])
            else:
                self.assertIsNone(result)
                self.assertEqual(t.queue, [])
                self.assertEqual(
                    t.events[-1]["status"],
                    "withdrawn" if val["choice"] == "WITHDRAW" else "invalid",
                )

    def test_order_is_presentation_only(self):
        original = graph().task
        changed = Timeline(dict(original, opening_id_order="BCDA"))
        before = contract(Timeline(original))
        prop = before[0]["function"]["parameters"]["properties"]["team"]["items"]["properties"][
            "member"
        ]
        prop["enum"] = list("BCDA")
        self.assertEqual(before, contract(changed))
        with self.assertRaises(ValueError):
            contract(Timeline(dict(original, opening_id_order="BCDD")))

    def test_complementary_roles_may_check_same_issue(self):
        t = Timeline(graph().task.copy())
        people = [
            dict(member="A", role="implement", angle="behavior"),
            dict(member="B", role="verify", angle="behavior"),
        ]
        selection = decode(answer(SELECT_TEAM=dict(team=people)), t)
        result = decode(answer(CONNECT_TEAM={}), t, selection)
        self.assertEqual([p["role"] for p in result["plan"]["team"]], ["implement", "verify"])
        people[1]["role"] = "implement"
        with self.assertRaisesRegex(ValueError, "Same role"):
            decode(answer(CONNECT_TEAM={}), t, decode(answer(SELECT_TEAM=dict(team=people)), t))

    def test_missing_calls_do_not_enter_conflict_mode(self):
        t = graph()
        d = decide(t, Script(answer(), answer(KEEP={})), {})
        self.assertEqual(d["operations"], ["KEEP"])
        self.assertNotIn("RESOLVE", t.events[-1]["snapshot"]["capabilities"])
