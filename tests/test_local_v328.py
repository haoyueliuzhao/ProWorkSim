import json
from types import SimpleNamespace
from unittest import TestCase
from proworksim import software_team_v328 as trial


def packet(kind):
    select = dict(properties={k: {} for k in ("kind", "targets", "markers", "keyword", "keywords")})
    return dict(
        messages=[
            dict(content="worker"),
            dict(
                content=json.dumps(
                    dict(
                        decision_context=dict(
                            public_tests=dict(frontend=kind), verification_review={}
                        )
                    )
                )
            ),
        ],
        tools=[
            dict(
                function=dict(name="run_tests", parameters=dict(properties=dict(selection=select)))
            ),
            dict(
                function=dict(
                    name="record_public_check", parameters=dict(properties=dict(test_sequence={}))
                )
            ),
        ],
    )


class Pilot(TestCase):
    def test_frontends(self):
        for kind, names in [
            ("pytest", {"targets", "keyword", "markers"}),
            ("sympy", {"targets", "keywords"}),
            ("django", {"targets"}),
            ("full_only", set()),
        ]:
            req = packet(kind)
            trial.present(req, [])
            self.assertEqual(len(req["tools"]), 1)
            props = req["tools"][0]["function"]["parameters"]["properties"]["selection"][
                "properties"
            ]
            self.assertEqual(set(props), names | {"kind"})
            self.assertEqual(props["kind"]["enum"], ["full"] + ([kind] if names else []))

    def test_receipt_scope(self):
        def ev(seq, actor="a", executed=True):
            return dict(
                kind="test",
                actor_id=actor,
                executed=executed,
                sequence=seq,
                source_reference=dict(version_id="v" + str(seq)),
            )

        world = SimpleNamespace(
            org_current_identity=lambda actor: dict(source_reference=dict(version_id="v5")),
            state=dict(software_events=[ev(1), ev(2, "b"), ev(3, executed=False), ev(4), ev(5)]),
            _test_paths=lambda actor, e: [] if e["sequence"] == 4 else ["foo.py"],
        )
        rows = trial.selectable(world, "a")
        self.assertEqual(
            [(x["test_sequence"], x["current"]) for x in rows], [(5, True), (1, False)]
        )
        req = packet("pytest")
        trial.present(req, rows)
        self.assertEqual(
            req["tools"][1]["function"]["parameters"]["properties"]["test_sequence"]["enum"], [5, 1]
        )

    def test_check_on_exact_source(self):
        ref = dict(object_id="obj", version_id="v3")
        result = dict(
            worker_id="a",
            decision=dict(action="run_tests"),
            response=dict(ok=True, result=dict(versioned_test=dict(source_reference=ref))),
        )
        origin = dict(producer="a", reviewer_source="obj/v3")
        self.assertTrue(trial.follow_through(2, result, origin, ref)["decision_source_test"])
        for op in [
            dict(producer="b"),
            dict(reviewer_source="other/v3"),
            dict(reviewer_source="obj/v2"),
        ]:
            self.assertFalse(
                trial.follow_through(2, result, {**origin, **op}, ref)["decision_source_test"]
            )

    def test_no_inferred_adoption(self):
        o = dict(
            worker_id="a",
            decision=dict(action="integrate_patch"),
            response=dict(ok=True, result=dict(conflict_count=1)),
        )
        r = trial.follow_through(2, o, dict(producer="a"), {})
        self.assertIsNone(r["self_report"])
        self.assertFalse(r["accepted_merge"])

    def test_keep_when_only_overlap(self):
        w = dict(receipts=["A"], findings=[], pending=[], blocked={})
        prior = dict(workload=w)
        cur = dict(
            workload=w,
            possible_gaps=["overlapping investigation"],
            awaiting_delivery_feedback=[{"task": "b"}],
            previous_assessment=dict(status="CHANGE", completed=["ROLE"]),
        )
        step = dict(decision=dict(action="read_file"), response=dict(ok=True))
        self.assertTrue(trial.ongoing_private_lookup(prior, cur, step))
        for alt in [
            dict(public_signal=True),
            dict(awaiting_delivery_feedback=[]),
            dict(possible_gaps=["unresolved validation"]),
            dict(workload=dict(w, receipts=["A", "B"])),
            dict(workload=dict(w, blocked={"t": ["x"]})),
        ]:
            self.assertFalse(trial.ongoing_private_lookup(prior, dict(cur, **alt), step))
