"""Post-run public behavior controls on three frozen trees. No solver calls or official grading."""

from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from run_osa_gap3_v268 import ART, GEN, PROTOCOL, ROOT, previous
from run_managed_coding import Actor, runtime
from proworksim.repository_sources_v054 import tree_manifest, validate_path

SEA = "mwaskom__seaborn-3069"
DJ = "django__django-11138"
PLOT_TEST = """from seaborn._core.plot import Plot
from seaborn._core.scales import Continuous, Nominal


def test_inferred_categorical_x_extent():
    plot = Plot(x=["red", "green", "blue"], y=[2, 4, 8]).plot()
    assert isinstance(plot._scales["x"], Nominal)
    assert plot._figure.axes[0].get_xlim() == (-0.5, 2.5)


def test_inferred_categorical_y_extent():
    plot = Plot(y=["red", "green", "blue"], x=[2, 4, 8]).plot()
    assert isinstance(plot._scales["y"], Nominal)
    assert plot._figure.axes[0].get_ylim() == (2.5, -0.5)


def test_numeric_x_from_workers_fixture_is_continuous():
    plot = Plot(x=[0, 1, 2], y=[1, 2, 3]).plot()
    assert isinstance(plot._scales["x"], Continuous)
"""
DATE_TEST = """import datetime
from types import SimpleNamespace

from django.db import connection
from django.db.backends.mysql.operations import DatabaseOperations
from django.test import TestCase, override_settings
from django.utils import timezone
from . import tests as public_fixtures
from .models import Event


@override_settings(USE_TZ=True, TIME_ZONE="UTC")
class PublicDateBehavior(TestCase):
    def test_orm_date_at_source_zone_boundary(self):
        # Local database time is 02:30 on the 4th, while the active user's date is the 3rd.
        zone = "Etc/GMT-3"
        with public_fixtures.ForcedTimeZoneDatabaseTests.override_database_connection_timezone(self, zone):
            with timezone.override("UTC"):
                Event.objects.create(dt=datetime.datetime(2020, 2, 3, 23, 30, tzinfo=timezone.utc))
                matches = tuple(Event.objects.filter(dt__date=datetime.date(2020, 2, day)).exists()
                                for day in (3, 4))
                self.assertEqual(matches, (True, False))

    def test_mysql_equal_zones_emit_bare_expression(self):
        # Only SQL composition is under test. Nothing connects to a MySQL server.
        zone = "Etc/GMT-3"
        same_zone = SimpleNamespace(timezone_name=zone, settings_dict={"TIME_ZONE": zone})
        self.assertEqual(DatabaseOperations(same_zone)._convert_field_to_tz("audit_col", zone),
                         "audit_col")
"""


def apply_text_patch(base, patch):
    files, meta = dict(base["files"]), dict(base["entry_metadata"])
    if not patch:
        return files, meta
    pairs = re.findall(r"^diff --git a/(\S+) b/(\S+)$", patch, re.M)
    if not pairs or any(a != b or validate_path(a) != a for a, b in pairs):
        raise ValueError("Expected same-path text edits in the frozen predictions")
    with TemporaryDirectory() as tmp:
        for a, _ in pairs:
            target = Path(tmp) / a
            target.parent.mkdir(parents=True, exist_ok=True)
            if a in files:
                if meta[a] != {"kind": "file", "encoding": "utf-8", "mode": "100644"}:
                    raise ValueError("Unexpected patched entry: " + a)
                target.write_bytes(files[a].encode())
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"], cwd=tmp, input=patch.encode(), check=True
        )
        for a, _ in pairs:
            target = Path(tmp) / a
            if target.is_file():
                files[a] = target.read_bytes().decode()
                meta[a] = {"kind": "file", "encoding": "utf-8", "mode": "100644"}
            else:
                del files[a], meta[a]
    return files, meta


def probe(row, spec, folder, *, locked_label=None, template=None):
    task = row["task"]
    episode = ROOT / row["episode"]
    base = previous.read(episode / "actor/initial-tree.json")
    ref = GEN.parents[1] / "generation/r3/OpenHands-Single" / task / "prediction.json"
    original = previous.read(template or episode / "public-test-rpc/test-0001/request.json")
    if original["instance_id"] != task:
        raise ValueError("Public diagnostic template belongs to another task")
    if task == SEA:
        path, source = "tests/_core/test_audit_nominal_behavior.py", PLOT_TEST
        selection = {"kind": "pytest", "targets": [path]}
    else:
        path, source = "tests/timezones/test_audit_date_behavior.py", DATE_TEST
        selection = {"kind": "django", "targets": ["timezones.test_audit_date_behavior"]}
    label = locked_label or "osa_v268"
    trees = [(label, (episode.parent / "locked.patch").read_text())]
    if not locked_label:
        trees = [("baseline", ""), *trees, ("openhands_single", previous.read(ref)["model_patch"])]
    actor = Actor(spec, folder / "actor")
    results = []
    try:
        actor.start()
        deadline = runtime.first.M.DispatchDeadline(soft_seconds=480, hard_seconds=540)
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(
            scheduled_member="member_001", live_members=lambda: ("member_001",)
        )
        for index, (name, patch) in enumerate(trees, 1):
            if locked_label:
                from proworksim.software_assignment_contract import World
                from proworksim.software_organization_performance_v214 import BundleCache
                from proworksim.storage import Store

                world = object.__new__(World)
                world.store = Store(episode / "prepared/world")
                world.state = world.store.load()
                world.bundle_cache = BundleCache()
                ref_source = row["endpoints"]["code"]["source_reference"]
                bundle = world._bundle("member_001", reference=ref_source)[2]
                files, meta = dict(bundle["files"]), dict(bundle["entry_metadata"])
            else:
                files, meta = apply_text_patch(base, patch)
            tree = tree_manifest(files, meta)["tree_sha256"]
            expected = {
                "baseline": base["tree"]["tree_sha256"],
                label: row["endpoints"]["code"]["tree"],
            }
            if name in expected and expected[name] != tree:
                raise ValueError("Frozen source tree mismatch")
            if path in files:
                raise ValueError("Diagnostic path already exists")
            files[path], meta[path] = (
                source,
                {"kind": "file", "encoding": "utf-8", "mode": "100644"},
            )
            overlay = tree_manifest(files, meta)["tree_sha256"]
            request = {
                **original,
                "call_index": index,
                "actor_id": "member_001",
                "tree_sha256": overlay,
                "source_reference": {"object_id": "audit-public-behavior", "version_id": name},
                "public_test_selection": selection,
                "hard_deadline_monotonic": deadline.hard_at,
            }
            reply = actor.test(files=files, entry_metadata=meta, request=request)
            execution = reply["execution"]
            if (
                not execution["command_executed"]
                or execution["timed_out"]
                or execution["input_tree_sha256"] != overlay
                or execution["hidden_evaluator"]
            ):
                raise ValueError("Incomplete public execution")
            evidence = execution["test_evidence"]
            (root,) = [s for s in evidence["sessions"] if s["root"] and not s.get("parent_run_id")]
            cases = {
                r["nodeid"]: r["outcome"] for r in root["test_reports"] if r["phase"] == "call"
            }
            output = reply["groups"]["public_repository_tests"]["output"]
            if (
                root["partial"]
                or evidence["error"]
                or execution["counts"]["errors"]
                or len(cases) != (3 if task == SEA else 2)
                or not set(cases.values()) <= {"passed", "failed"}
            ):
                raise ValueError("Uninterpretable diagnostic: " + output[-1200:])
            failures = [
                l.strip()
                for l in output.splitlines()
                if l.strip().startswith(("E ", "AssertionError:", "First differing element"))
            ]
            results.append(
                dict(
                    tree=name,
                    source_tree=tree,
                    patch_sha256=sha256(patch.encode()).hexdigest(),
                    diagnostic_tree=overlay,
                    counts=execution["counts"],
                    cases=cases,
                    output_sha256=execution["stdout_sha256"],
                    failure_lines=failures[:10],
                )
            )
    finally:
        actor.close()
    return dict(
        task=task,
        baseline_commit=spec["base_commit"],
        image=spec["image_name"],
        probe_sha256=sha256(source.encode()).hexdigest(),
        selection=selection,
        trees=results,
        actor_removed=previous.read(folder / "actor/cleanup.json")["owned_actor_removed"],
    )


if __name__ == "__main__":
    rows = {r["task"]: r for r in previous.read(ART / "results.json")["rows"]}
    specs = {r["instance_id"]: r for r in previous.read(PROTOCOL)["rows"]}
    results = []
    for task in (SEA, DJ):
        with TemporaryDirectory(dir=GEN / "scratch", prefix="public-behavior-audit-") as tmp:
            results.append(probe(rows[task], specs[task], Path(tmp)))
    previous.save(
        ART / "failure-behavior-probes.json",
        dict(model_calls=0, official_scores_changed=0, results=results),
    )
