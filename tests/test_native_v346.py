"""Flow regressions use no serving process or task oracle."""

from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import base64
import hashlib
import json
import subprocess

from proworksim_coding import worker
from proworksim_coding.contracts import ready
from proworksim_coding.coordination import edges
from proworksim_coding.graph_window import GraphWindow, initialize
from proworksim_coding.organization import validate, monitor
from proworksim_coding.temporal import Timeline


def member(m, role="analyst", dest="none", needs=(), scope=()):
    return dict(
        member=m,
        role=role,
        contacts=[],
        check="none",
        deliver_to=dest,
        needs=list(needs),
        scope=list(scope),
    )


def dep(m, kind="patch", wait="hard"):
    return dict(producer=m, kind=kind, wait=wait)


def proposal(t, team, lead="A", first="none"):
    fn = dict(
        name="CHANGE" if t.plan else "BUILD",
        arguments=json.dumps(
            dict(
                team=team,
                integrator=lead,
                next=first,
                mode="rebuild",
                pause=[],
                focus="coverage",
                focus_events=[],
            )
        ),
    )
    return validate(
        dict(
            choices=[dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))]
        ),
        t,
        [],
    )


class Flow(TestCase):
    def setUp(self):
        self.t = Timeline(
            dict(
                flow=True,
                unified=True,
                verification=True,
                issue="public",
                instance_id="task",
                base_tree="base",
                requirements={"R1": "a", "R2": "b"},
            )
        )
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        (self.path / "patches").mkdir()
        self.ctrl = GraphWindow("O", self.path)
        self.inbox = defaultdict(list)

    def build(self, team, lead="A"):
        self.t.graph(proposal(self.t, team, lead)["plan"], 1)

    def artifact(self, m, files, tree="revision", additions=()):
        t = self.t
        t.current[m] = tree
        t.cost[m].append(33)
        t.last_action[m] = t.emit("action", m, tokens=33, tools=["file_editor"])
        t.products[m, tree] = t.emit("produced", m, source=t.last_action[m])
        raw = tree.encode()
        digest = hashlib.sha256(raw).hexdigest()
        (self.path / "patches" / (digest + ".diff")).write_bytes(raw)
        t.registry.create(
            t, m, dict(manifest=files, tree=tree, digest=digest, additions=list(additions))
        )

    def test_solo(self):
        initialize(self.t, None, "S")
        self.assertFalse(self.t.routing("A")["direct"])
        self.assertFalse(edges(self.t.plan))

    def test_scope_alias(self):
        self.build([member("A", "implement")])
        with self.assertRaisesRegex(ValueError, "no structural"):
            proposal(self.t, [member("A", "implement", scope=["R2", "R1"])])

    def test_invalid_edges(self):
        for team in (
            [member("A", "implement", needs=[dep("B")]), member("B", needs=[dep("A")])],
            [member("A", "implement"), member("B", dest="C"), member("C", dest="B")],
            [member("A", "implement", needs=[dep("D")])],
        ):
            with self.assertRaises(ValueError):
                proposal(self.t, team)
        self.assertIsNone(self.t.plan)

    def test_multi_input_and_soft(self):
        t = self.t
        self.build(
            [
                member(
                    "A",
                    "integrate",
                    needs=[dep("B"), dep("C", "report"), dep("D", "report", "soft")],
                ),
                member("B", "implement"),
                member("C"),
                member("D"),
            ]
        )
        self.assertFalse(ready(t, "A"))
        self.artifact("B", {"lib.py": "sha"})
        t.registry.route(t, self.path, self.inbox)
        self.assertFalse(ready(t, "A"))
        t.send(
            dict(
                id="F2", author="C", recipient="A", tree="base", sent_at=0, message="new diagnosis"
            )
        )
        self.assertTrue(ready(t, "A"))
        self.assertFalse(t.messages["F2"]["seen"])
        t.seen("F2", "A", "actual")
        self.assertFalse(t.messages["F2"].get("reported_use"))

    def test_chain_and_rerouting(self):
        t = self.t
        self.build(
            [member("A", "integrate"), member("B", "implement", "C"), member("C", "integrate")]
        )
        self.assertNotIn(("B", "A"), edges(t.plan))
        self.artifact("B", {"engine.py": "content"})
        for _ in range(2):
            t.registry.route(t, self.path, self.inbox)
        self.assertEqual(list(self.inbox), ["C"])
        self.assertEqual(len(self.inbox["C"]), 1)
        self.assertFalse(t.registry.view(t, "A")["products"])
        self.assertTrue(monitor(t, 4000)["checkpoints"]["products"])
        t.seen("F1", "C", "wire")
        change = proposal(
            t, [member("A", "integrate"), member("B", "implement", "A"), member("C", "integrate")]
        )
        self.ctrl.apply(t, change)
        t.registry.route(t, self.path, self.inbox)
        self.assertEqual(len(self.inbox["A"]), 1)
        self.assertEqual(t.messages["F1"]["artifact"], t.messages["F2"]["artifact"])
        self.assertFalse(t.messages["F2"]["seen"])

    def test_changed_version_invalidates_verification(self):
        t = self.t
        initialize(t, None, "K")
        self.artifact("B", {"lib.py": "sha"})
        t.registry.route(t, self.path, self.inbox)
        t.seen("F1", "A", "real-model-request")
        self.artifact("A", {"lib.py": "sha", "other": "x"}, "merged")
        msg = t.messages["F1"]
        t.registry.record(
            t,
            "A",
            dict(
                applications=[
                    dict(finding="F1", digest=msg["digest"], tree="merged", status="applied")
                ]
            ),
        )
        t.checks["A"].append(
            dict(status="passed", tree="merged", tests=2, event=t.last_action["A"])
        )
        t.registry.record(t, "A", dict(check=True))
        self.assertTrue(t.registry.final(t)["receipts"]["F1"]["tested_on_export"])
        self.artifact("A", {"lib.py": "sha", "other": "y"}, "next")
        self.assertTrue(t.registry.retained(t, msg, "A"))
        self.assertFalse(t.registry.final(t)["receipts"]["F1"]["tested_on_export"])
        self.assertIsNone(t.registry.view(t)["transfers"][0]["selected_check"])
        self.artifact("A", {}, "base")
        self.assertFalse(t.registry.retained(t, msg, "A"))

    def test_transfer_never_discards_source(self):
        t = self.t
        self.build([member("A", "implement"), member("B")])
        self.artifact("B", {"test_bug.py": "hash"}, additions=["test_bug.py"])
        self.assertTrue(t.registry.safe_transfer(t, "B"))
        t.registry.route(t, self.path, self.inbox)
        self.assertFalse(self.inbox)
        self.artifact("A", {"main.py": "fix"}, "fixed")
        self.assertFalse(t.registry.safe_transfer(t, "B"))
        with self.assertRaisesRegex(ValueError, "candidate"):
            proposal(t, [member("A", "implement"), member("B")], "B")

    def test_all_dimensions_loaded(self):
        t = self.t
        self.build([member("A", "implement"), member("B")])
        team = [
            member("B", "implement", needs=[dep("C", "report", "soft")]),
            member("C", "diagnose", dest="B"),
        ]
        team[0]["check"] = "boundary"
        change = proposal(t, team, "B", "C")
        self.assertEqual(set(change["dims"]), {f"D{i}" for i in range(8)})
        self.ctrl.apply(t, change)
        self.assertEqual(self.ctrl.state, "TRANSITIONING")
        for m in "CB":
            self.ctrl.record(t, m, dict(graph_request=m, graph_version=2))
        self.assertEqual(self.ctrl.state, "ACTIVE")
        self.assertEqual(t.plan["integrator"], "B")


class Application(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.inbox = Path(temp.name)
        self.repo = self.inbox / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        mocked = patch.object(worker, "REPO", self.repo)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.source = self.repo / "lib example.py"
        self.source.write_text("base\n")
        self.base = worker.snapshot()
        self.source.write_text("repair\n")
        self.item = worker.publication(self.base)
        self.path = self.inbox / (self.item["digest"] + ".patch")
        self.path.write_bytes(base64.b64decode(self.item["patch"]))
        self.source.write_text("base\n")

    def apply(self):
        return worker.apply_delivery(self.base, worker.snapshot(), self.item, self.inbox)

    def test_preserve_local(self):
        other = self.repo / "local.py"
        other.write_text("mine")
        self.apply()
        self.assertEqual(other.read_text(), "mine")
        self.assertEqual(self.source.read_text(), "repair\n")
        with self.assertRaisesRegex(ValueError, "already"):
            self.apply()

    def test_conflict(self):
        self.source.write_text("own fix\n")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.apply()
        self.assertEqual(self.source.read_text(), "own fix\n")

    def test_tamper(self):
        self.path.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.apply()
        self.assertEqual(worker.snapshot(), self.base)

    def test_wrong_version(self):
        self.item["tree"] = "wrong"
        with self.assertRaisesRegex(ValueError, "wrong origin"):
            self.apply()
        self.assertEqual(worker.snapshot(), self.base)

    def test_revision_of_accepted_file(self):
        old = self.item["tree"]
        self.source.write_text("second\n")
        new = worker.publication(self.base)
        (self.inbox / (new["digest"] + ".patch")).write_bytes(base64.b64decode(new["patch"]))
        self.source.write_text("base\n")
        self.apply()
        other = self.repo / "addition"
        other.write_text("unchanged")
        worker.apply_delivery(self.base, worker.snapshot(), new, self.inbox, old)
        self.assertEqual(self.source.read_text(), "second\n")
        self.assertEqual(other.read_text(), "unchanged")
        self.source.write_text("my edit\n")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            worker.apply_delivery(self.base, worker.snapshot(), self.item, self.inbox, new["tree"])
        self.assertEqual(self.source.read_text(), "my edit\n")


class ScientificControls(TestCase):
    def test_paper_drs(self):
        import runpy

        path = Path(__file__).resolve().parents[1] / "tools/coding_comparison/probes_v346.py"
        api = runpy.run_path(str(path))
        ids = dict(dependency_points=[dict(dependency_id=k) for k in ["first", "late", "never"]])
        stages = [
            dict(
                workspace_kind=kind,
                checkpoint_type=typ,
                logical_step=i * 2,
                dependency_results=[
                    dict(dependency_id=k, groups=dict(integrated=dict(passed=k in passes)))
                    for k in ("first", "late", "never")
                ],
            )
            for i, (kind, typ, passes) in enumerate(
                [
                    ("private", "draft", ["never"]),
                    ("integrated_workspace", "merge", ["first"]),
                    ("integrated_workspace", "final_integrated", ["late"]),
                ],
                1,
            )
        ]
        self.assertEqual(
            api["paper_drs"](ids, stages),
            dict(T=2, normalized={"first": 1 / 3, "late": 2 / 3, "never": 1.0}, never_passed=1),
        )
        self.assertIsNone(api["paper_drs"](ids, stages, single=True))
        self.assertIsNone(api["measure"](None, None, [])["ADPR"])
        stages[-1]["dependency_results"].pop()
        with self.assertRaises(ValueError):
            api["paper_drs"](ids, stages)
