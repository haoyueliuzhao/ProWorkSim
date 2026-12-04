"""Public-only differentials on archived product trees. These probes never enter a solver prompt."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_osa_closeout_v271 as archive
from proworksim.repository_sources_v054 import tree_manifest
from proworksim import software_public_regressions as cases
from run_managed_coding import Actor, runtime

ART = archive.ROOT / "artifacts/osa-organization-v273"

PYLINT = """from pylint.checkers.similar import Similar
from pylint.lint import Run
from pylint.testutils import GenericTestReporter


def check_duplicates(tmp_path, monkeypatch, threshold):
    seen = []
    compare = Similar._iter_sims
    def observe(self, *args, **kwargs):
        seen.append(True)
        return compare(self, *args, **kwargs)
    monkeypatch.setattr(Similar, "_iter_sims", observe)
    filenames = []
    for name in ("first", "second"):
        path = tmp_path / (name + ".py")
        path.write_text("\\n".join("value_%d = %d" % (n,n) for n in range(16)) + "\\n")
        filenames.append(str(path))
    reporter = GenericTestReporter()
    Run(["--rcfile=/dev/null", "--jobs=1", "--disable=all", "--enable=R0801",
         "--persistent=no", "--score=no", "--reports=no", "--min-similarity-lines="+str(threshold),
         *filenames], reporter=reporter, exit=False)
    return bool(seen), "R0801" in reporter.message_ids


def test_zero_skips_duplicate_search(tmp_path, monkeypatch):
    assert check_duplicates(tmp_path, monkeypatch, 0) == (False, False)


def test_positive_threshold_keeps_duplicate_search(tmp_path, monkeypatch):
    assert check_duplicates(tmp_path, monkeypatch, 4) == (True, True)
"""

SYMPY = """from sympy import S, exp
from sympy.stats import Laplace, cdf


def test_laplace_public_cdf_at_three_points():
    dist = Laplace("public_x", 2, 3)
    probability = cdf(dist)
    half = S.Half
    assert probability(5) == 1 - half * exp(-1)
    assert probability(2) == half
    assert probability(-1) == half * exp(-1)
"""


def run(task):
    rows, specs = archive.rows_and_specs()
    ep = archive.ROOT / rows[task]["episode"]
    actor_id = archive.A
    if task == archive.PYLINT:
        path, code, kind = "tests/checkers/test_osa_public_similarity.py", PYLINT, "pytest"
    else:
        path, code, kind = "sympy/stats/tests/test_osa_public_laplace.py", SYMPY, "sympy"
    raw = archive.READ(next((ep / "public-test-rpc").glob("test-0001/request.json")))
    (out := ART / "public-controls").mkdir(parents=True, exist_ok=True)
    protocol = dict(
        task=task,
        public_issue=specs[task]["configuration"],
        baseline=specs[task]["base_commit"],
        candidate=rows[task]["endpoints"]["code"]["tree"],
        probe_path=path,
        probe_sha256=sha256(code.encode()).hexdigest(),
        selection={"kind": kind, "targets": [path]},
        final_source=rows[task]["endpoints"]["code"]["source_reference"],
        product_comparison="identical diagnostic file added to original and locked candidate; no warning filter or product edit",
    )
    pre = out / (task + "-protocol.json")
    if pre.exists() and archive.READ(pre) != protocol:
        raise ValueError("Publish a separate probe revision")
    archive.base.save(pre, protocol)
    observations = {}
    with TemporaryDirectory(
        dir=archive.base.RUN / "generation/osa-remaining9-v271/scratch", prefix="v273-probe-"
    ) as tmp:
        folder = Path(tmp) / "actor"
        actor = Actor(specs[task], folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=450, hard_seconds=520)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member=actor_id, live_members=lambda: (actor_id,)
            )
            original = actor.baseline
            patch = (ep.parent / "locked.patch").read_bytes()
            assert sha256(patch).hexdigest() == rows[task]["endpoints"]["code"]["patch"]
            candidate, metadata = archive.apply_text_patch(original, patch.decode())
            assert tree_manifest(candidate, metadata)["tree_sha256"] == protocol["candidate"]
            for idx, (label, files, meta) in enumerate(
                (
                    ("original", original["files"], original["entry_metadata"]),
                    ("candidate", candidate, metadata),
                ),
                1,
            ):
                assert path not in files
                tree_files = {**files, path: code}
                tree_meta = {**meta, path: dict(kind="file", encoding="utf-8", mode="100644")}
                tree = tree_manifest(tree_files, tree_meta)["tree_sha256"]
                result = actor.test(
                    files=tree_files,
                    entry_metadata=tree_meta,
                    request={
                        **raw,
                        "actor_id": actor_id,
                        "call_index": idx,
                        "tree_sha256": tree,
                        "source_reference": dict(object_id="v273-public-control", version_id=tree),
                        "public_test_selection": protocol["selection"],
                        "hard_deadline_monotonic": deadline.hard_at,
                    },
                )
                ex = result["execution"]
                nodes, details = cases.case_facts(result, tree_files)
                assert (
                    ex["command_executed"]
                    and ex["input_tree_sha256"] == tree
                    and not ex["hidden_evaluator"]
                )
                observations[label] = dict(
                    tree=tree,
                    counts=ex["counts"],
                    status=ex["validation_status"],
                    nodes=nodes,
                    exceptions=details,
                    stdout_sha256=ex["stdout_sha256"],
                    argv=ex["argv"],
                )
        finally:
            actor.close()
        cleanup = archive.READ(folder / "cleanup.json")
        assert cleanup["owned_actor_removed"]
    before = observations["original"]["nodes"]
    after = observations["candidate"]["nodes"]
    required = (
        "test_zero_skips_duplicate_search"
        if task == archive.PYLINT
        else "test_laplace_public_cdf_at_three_points"
    )
    node = path + "::" + required
    passed = before.get(node) in {"failed", "error"} and after.get(node) == "passed"
    if task == archive.PYLINT:
        positive = path + "::test_positive_threshold_keeps_duplicate_search"
        passed = passed and before.get(positive) == after.get(positive) == "passed"
    archive.base.save(
        out / (task + ".json"),
        dict(
            protocol=protocol,
            observations=observations,
            discriminates=passed,
            model_calls=0,
            official_score=False,
            owned_actor_removed=True,
        ),
    )
    print(task, passed, before, after, flush=True)
    return passed


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=["pylint", "sympy"])
    sys.exit(
        0 if run({"pylint": archive.PYLINT, "sympy": archive.SYMPY}[p.parse_args().case]) else 1
    )
