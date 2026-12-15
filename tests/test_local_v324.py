"""Handoff behavior under public, versioned, no-inference controls."""

from types import SimpleNamespace
import json
from unittest import TestCase
from proworksim import software_team_v324 as t

A, B, C = "member_001", "member_002", "member_003"


def step(old, tool="replace_file", failure=None, version="v2", published=False, changed=True):
    return t.next_progress(
        old, version=version, changed=changed, published=published, tool=tool, failure=failure
    )


def reply(choice, gap):
    action = dict(choice=choice, gap=gap, review="handoff outcome")
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(
                    tool_calls=[
                        dict(function=dict(name="organization", arguments=json.dumps(action)))
                    ]
                ),
            )
        ]
    )


def authority():
    return dict(
        work={"task": dict(owner=B, reviewer=None, completed=False, children=[], dependencies=[])},
        version=8,
        members={A: "live", B: "live", C: "live"},
    )


class Handoffs(TestCase):
    def test_version_progress(self):
        draft = step({})
        self.assertEqual(draft["turn"], "finish_draft")
        self.assertNotIn("turn", step(draft, version="v3"))
        for error in ["unknown_published_patch", "model_format_feedback"]:
            bad = step(draft, "complete_work", error)
            self.assertEqual(bad["turn"], "correct_handoff")
            self.assertNotIn("turn", step(bad, "fix_patch", error))
            fixed = step(bad, "fix_patch", published=True)
            self.assertEqual(fixed, {"state": "published", "version": "v2"})
            self.assertEqual(step(fixed, version="v3")["turn"], "finish_draft")
            self.assertEqual(
                step(bad, changed=False, version="v3"), {"version": "v3", "state": "unchanged"}
            )

    def test_closing_and_inactive(self):
        ample = dict(available_tokens=5 * t.BOUND, remaining_attempts=6, remaining_decisions=6)
        pending = {B: step({})}
        self.assertEqual(t.eligible_turn(ample, {A, B}, pending), B)
        self.assertIsNone(t.eligible_turn(ample, {A}, pending))
        self.assertIsNone(t.eligible_turn(ample, {A}, {A: step({})}))
        for low in [
            dict(remaining_decisions=1),
            dict(remaining_attempts=1),
            dict(available_tokens=2 * t.BOUND),
        ]:
            self.assertIsNone(t.eligible_turn({**ample, **low}, {A, B}, pending))

    def test_no_private_data(self):
        runtime = SimpleNamespace(
            progress=lambda: {B: dict(**step({}), path="private.py", text="secret", detail="log")},
            protected=lambda: B,
            prepared=SimpleNamespace(
                world=SimpleNamespace(organization_active_members=lambda: {A, B})
            ),
            stopped=set(),
            work_ended=set(),
        )
        view = t.public_progress(runtime)
        self.assertEqual(
            view["members"],
            [dict(member=B, version="v2", state="unpublished", active=True, last_rejection=None)],
        )
        self.assertNotIn("secret", str(view))

    def test_no_forced_adoption(self):
        state = authority()
        for op in ["PAUSE", "RETIRE"]:
            self.assertTrue(t.interrupts([dict(operation=op, member=B)], B, state))
        self.assertTrue(t.interrupts([dict(operation="OWNER", member=C, task="task")], B, state))
        self.assertFalse(t.interrupts([dict(operation="TURN", member=C)], B, state))
        self.assertFalse(
            t.interrupts([dict(operation="OWNER", member=C, task="task")], None, state)
        )

    def test_other_duty_can_proceed(self):
        f = t.Fit()
        old = dict(operation="ROLE", task="task", role="diagnose", member=B)
        f.feedback({}, dict(status="CHANGE", version_after=8, completed=[old]))
        incoming = dict(old, role="requirement_challenger")
        graph = authority()

        def advance(actor, action, step, task=None, event=None):
            outcome = dict(
                worker_id=actor,
                decision=dict(action=action, arguments=dict(task_id=task)),
                response=dict(ok=True),
            )
            return f.update(graph, step, outcome, None, event, [], [str(step)])

        trigger = advance(C, "read_file", 1)
        state = dict(project_graph=dict(trigger=trigger))
        self.assertTrue(t.replaces_pending([incoming], state))
        self.assertFalse(t.replaces_pending([dict(incoming, task="other")], state))
        self.assertFalse(t.replaces_pending([dict(incoming, member=C)], state))
        self.assertTrue(advance(B, "send_message", 2, "other")["awaiting_delivery_feedback"])
        self.assertFalse(advance(B, "send_message", 3, "task")["awaiting_delivery_feedback"])

    def test_urgent_and_unavailable(self):
        f = t.Fit()
        f.feedback(
            {},
            dict(
                status="CHANGE",
                version_after=8,
                completed=[dict(operation="OWNER", task="task", member=B)],
            ),
        )
        state = authority()
        out = dict(worker_id=A, decision=dict(action="read_file"), response=dict(ok=True))
        for i, extra in enumerate([dict(type="incident", reason=["conflict"]), None], 1):
            f.budget(t.BOUND if i == 2 else t.BOUND * 4, t.BOUND)
            data = f.update(state, i, out, None, extra, [], [str(i)])
            self.assertNotIn("awaiting_delivery_feedback", data)
        state["members"][B] = "retired"
        f.update(state, 3, out, None, None, [], ["3"])
        self.assertFalse(f.outstanding)

    def test_reconsider_adequate(self):
        options = t.mid.fields(["plan"])
        replies = iter([reply("plan", "adequate"), reply("KEEP", "adequate")])
        trace = []
        value = t.query(lambda *args: next(replies), {}, options, trace)
        self.assertEqual(value["choice"], "KEEP")
        self.assertEqual(trace[1]["locked"], {})
        self.assertIsNone(t.choice(reply("plan", "stalled"), options, {})[0])
        self.assertEqual(
            t.choice(reply("plan", "blocked handoff"), options, {})[0]["choice"], "plan"
        )

    def test_no_mutation_of_original(self):
        old = [{"name": "complete_work", "parameters": {"properties": {"patch_id": {}}}}]
        new = t.describe(old)
        self.assertNotIn("description", old[0])
        self.assertIn("omit", new[0]["description"].lower())
