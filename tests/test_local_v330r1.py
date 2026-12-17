"""Serialization, provenance, and tester boundaries that v330 missed."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import sys

from proworksim import software_team_v329 as team
from proworksim.software_benchmark_managed_actor_v203_2_3_r5 import validate_test_pool

ROOT = Path(__file__).resolve().parents[1]


class OpeningBoundary(TestCase):
    def test_live_pair_round_trip_and_no_cross_package_role_leak(self):
        with patch.object(
            sys, "path", [str(ROOT / "tools/coding_comparison"), str(ROOT / "tools"), *sys.path]
        ):
            from run_v309 import graph
        pk = dict(
            obligations=[dict(id="R1"), dict(id="R2")],
            confirmed_prerequisites=[],
            candidate_member=dict(eligible=True),
            team_tokens=5_000_000,
        )
        original = graph(pk)
        left, right = original["packages"]
        self.assertIsNot(left["support"], right["support"])
        for extra in (
            [],
            [("lead", "regression_auditor")],
            [("partner", "regression_auditor"), ("partner", "entrypoint_reviewer")],
            [("lead", "requirement_challenger"), ("partner", "entrypoint_reviewer")],
        ):
            choice = dict(
                duty="independent_diagnosis",
                scope="both",
                first=team.A,
                additional=[dict(package=d, role=r) for d, r in extra],
            )
            plan = team.construct(pk, original, choice)
            wire = json.loads(json.dumps(plan))
            restored, ops = team.opening.compile_plan(pk, wire)
            self.assertEqual(restored, plan)
            self.assertEqual(ops, team.opening.compile_plan(pk, plan)[1])
            for index, key in enumerate(("lead", "partner")):
                self.assertEqual(
                    [t["role"] for t in plan["packages"][index]["support"]],
                    [r for d, r in extra if d == key],
                )
        self.assertFalse(any(p["support"] for p in original["packages"]))
        tampered = deepcopy(wire)
        tampered["packages"][0]["support"].append(tampered["packages"][1]["support"][0])
        with self.assertRaisesRegex(ValueError, "duties or recipients"):
            team.opening.compile_plan(pk, tampered)

    def test_transport_pool_is_exact(self):
        pool = list(team.POOL)
        for correct in [pool[:3], pool]:
            validate_test_pool("FREE2", correct)
        for bad in [None, pool[::-1], pool + ["member_005"], pool[:3] + [pool[0]], pool[:2], []]:
            with self.assertRaises(ValueError):
                validate_test_pool("FREE2", bad)
        with self.assertRaises(ValueError):
            validate_test_pool("S1", pool)

    def test_pool_is_local_and_only_live_scheduled_members_may_test(self):
        with patch.object(
            sys, "path", [str(ROOT / "tools/coding_comparison"), str(ROOT / "tools"), *sys.path]
        ):
            import run_managed_coding as runner
        cls = runner.with_test_pool(runner.Actor, SimpleNamespace(public_test_pool=team.POOL))
        self.assertEqual(cls.public_test_pool, team.POOL)
        self.assertFalse(hasattr(runner.Actor, "public_test_pool"))
        self.assertIs(
            runner.with_test_pool(
                runner.Actor, SimpleNamespace(organization_id="S1", public_test_pool=team.POOL)
            ),
            runner.Actor,
        )
        actor = object.__new__(cls)
        for scheduled, members in [(team.D, team.POOL[:3]), (team.A, team.POOL)]:
            actor.world = SimpleNamespace(
                scheduled_member=scheduled, live_members=lambda m=members: m
            )
            with self.assertRaisesRegex(ValueError, "scheduled live member"):
                actor.test(request=dict(actor_id=team.D), files={}, entry_metadata={})
