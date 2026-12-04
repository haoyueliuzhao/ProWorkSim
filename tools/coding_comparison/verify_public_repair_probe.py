"""Independent public-issue control: identical Pylint configuration and probes on two product trees."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART as PRIOR, GEN as PREVIOUS_GEN, ROOT, read, rel, save
from close_organization_admission_v273_2 import bundle
from proworksim.repository_sources_v054 import tree_manifest
from proworksim.software_public_regressions import case_facts
import run_managed_coding as managed

ART = PRIOR.with_name("osa-repair-verification-v276-2")
GEN = PREVIOUS_GEN.with_name(ART.name)
TASK = "pylint-dev__pylint-4970"
PATH = "tests/checkers/unittest_similar.py"
GOAL = dict(
    requirement="scope_2",
    public_entry="pylint",
    target="0",
    control="positive_integer",
    route=dict(
        module="pylint.lint.run",
        callable="Run.__init__",
        parameter="args",
        command="pylint",
        option="--rcfile",
        ini=dict(section="SIMILARITIES", key="min-similarity-lines"),
    ),
)
PROBE = """

def _observe_public_rcfile(tmp_path, monkeypatch, level):
    from pylint.lint import Run as LintRun
    from pylint.reporters.collecting_reporter import CollectingReporter

    rcfile = tmp_path / "pylintrc"
    rcfile.write_text("[SIMILARITIES]\\nmin-similarity-lines=%d\\n" % level)
    actual_hash = similar.hash_lineset
    checked = []

    def watch(lineset, min_common_lines=similar.DEFAULT_MIN_SIMILARITY_LINE):
        checked.append(min_common_lines)
        return actual_hash(lineset, min_common_lines)

    monkeypatch.setattr(similar, "hash_lineset", watch)
    reporter = CollectingReporter()
    inputs = [str(INPUT / f"similar_lines_{suffix}.py") for suffix in ("a", "b")]
    LintRun(["--rcfile=" + str(rcfile), "--disable=all", "--enable=R0801",
             "--reports=n", "--score=n", "--persistent=n", *inputs], reporter=reporter, exit=False)
    return checked, [m.msg_id for m in reporter.messages]


def test_public_rcfile_zero_threshold(tmp_path, monkeypatch):
    checked, messages = _observe_public_rcfile(tmp_path, monkeypatch, 0)
    assert "R0801" not in messages
    assert checked == [], "duplicate comparison still ran at thresholds %r" % checked


def test_public_rcfile_positive_threshold(tmp_path, monkeypatch):
    checked, messages = _observe_public_rcfile(tmp_path, monkeypatch, 4)
    assert 4 in checked and "R0801" in messages, (checked, messages)
"""


def run():
    q = read(PRIOR / "engineering/protocol.json")["cases"][TASK]
    ep = ROOT / read(PRIOR / "engineering/admission-review.json")["nested_corrected"]["episode"]
    lock = read(ep / "closure/terminal-code/lock.json")
    orig = read(ep / "actor/initial-tree.json")
    fixed = bundle(ep, lock["source_reference"], lock["tree_sha256"])
    req = read(ep / "public-test-rpc/test-0001/request.json")
    shared = orig["files"][PATH] + PROBE
    rows = []
    for label, source in (("original", orig), ("candidate", fixed)):
        directory = GEN / "public-control" / label
        record = directory / "receipt.json"
        if record.exists():
            rows.append(read(record))
            continue
        actor = managed.Actor(q["row"], directory / "actor")
        files = dict(source["files"], **{PATH: shared})
        metadata = source["entry_metadata"]
        tree = tree_manifest(files, metadata)["tree_sha256"]
        entry = dict(
            tree=tree,
            product="repository baseline" if label == "original" else lock["tree_sha256"],
            check_sha256=sha256(shared.encode()).hexdigest(),
            side=label,
        )
        try:
            actor.start()
            deadline = managed.runtime.first.M.DispatchDeadline(soft_seconds=220, hard_seconds=260)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member=req["actor_id"], live_members=lambda: (req["actor_id"],)
            )
            r = actor.test(
                files=files,
                entry_metadata=metadata,
                request={
                    **req,
                    "tree_sha256": tree,
                    "source_reference": {
                        "object_id": "public-control-" + label,
                        "version_id": tree,
                    },
                    "hard_deadline_monotonic": deadline.hard_at,
                    "call_index": 1,
                    "public_test_selection": {
                        "kind": "pytest",
                        "targets": [PATH],
                        "keyword": "test_public_rcfile",
                    },
                },
            )
            native, errors = case_facts(r, files)
            save(directory / "response.json", r)
            entry.update(
                nodes=native,
                failures=errors,
                argv=r["execution"]["argv"],
                source=rel(directory / "response.json"),
            )
        finally:
            actor.close()
        entry["removed"] = read(directory / "actor/cleanup.json").get("owned_actor_removed") is True
        save(record, entry)
        rows.append(entry)
    good = {
        PATH + "::test_public_rcfile_positive_threshold": "passed",
        PATH + "::test_public_rcfile_zero_threshold": "passed",
    }
    ok = (
        rows[0]["nodes"] == {**good, PATH + "::test_public_rcfile_zero_threshold": "failed"}
        and rows[1]["nodes"] == good
        and rows[0]["argv"] == rows[1]["argv"]
        and all(x["removed"] for x in rows)
    )
    save(
        ART / "public-control.json",
        dict(
            passed=ok,
            rows=rows,
            model_calls=0,
            scope="Private evaluator control from the public rcfile and user-facing duplicate-check obligation; read-only observation wraps the real hashing code. The fixture is never mounted into worker sessions.",
        ),
    )


def compare_control():
    """Exercise the actual enhanced actor including its independent, content-bound reference run."""
    from proworksim import software_repair_verification as repair

    q = read(PRIOR / "engineering/protocol.json")["cases"][TASK]
    ep = ROOT / read(PRIOR / "engineering/admission-review.json")["nested_corrected"]["episode"]
    lock = read(ep / "closure/terminal-code/lock.json")
    fixed = bundle(ep, lock["source_reference"], lock["tree_sha256"])
    row = dict(q["row"], repair_verification=GOAL)
    req = read(ep / "public-test-rpc/test-0001/request.json")
    directory = GEN / "observed-control"
    if (ART / "observed-control.json").exists():
        return
    actor = managed.ComparedActor(row, directory / "actor")
    try:
        actor.start()
        deadline = managed.runtime.first.M.DispatchDeadline(soft_seconds=260, hard_seconds=300)
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(
            scheduled_member=req["actor_id"], live_members=lambda: (req["actor_id"],)
        )
        files = {**fixed["files"], PATH: fixed["files"][PATH] + PROBE}
        tree = tree_manifest(files, fixed["entry_metadata"])["tree_sha256"]
        selection = {
            "kind": "pytest",
            "targets": [PATH],
            "keyword": "public_rcfile or min_similarity_lines or fixture_pair",
        }
        reply = actor.test(
            files=files,
            entry_metadata=fixed["entry_metadata"],
            request={
                **req,
                "tree_sha256": tree,
                "source_reference": {"object_id": "public-qualified-control", "version_id": tree},
                "call_index": 1,
                "public_test_selection": selection,
                "hard_deadline_monotonic": deadline.hard_at,
            },
        )
        save(directory / "response.json", reply)
        c = reply["baseline_comparison"]
        pair = c["test_file_control"]
        receipt = dict(tree_hash=tree, selection=selection, baseline_comparison=c, test_sequence=1)
        proof = repair.assess([receipt], tree, repair.objective(row), c["baseline_tree"])
        observed = pair["repair_verification"]["cases"]
        ok = proof["status"] == "demonstrated" and not any(
            v["values"] for v in observed if "test_public_rcfile_" not in v["node"]
        )
        result = dict(
            passed=ok,
            proof=proof,
            cases=observed,
            source=rel(directory / "response.json"),
            reference=rel(
                directory
                / "actor/baseline-comparisons"
                / pair["comparison_id"]
                / "observations.json"
            ),
        )
    finally:
        actor.close()
    result["removed"] = read(directory / "actor/cleanup.json").get("owned_actor_removed") is True
    save(ART / "observed-control.json", result)


if __name__ == "__main__":
    if sys.argv[1:] == ["observed"]:
        compare_control()
    else:
        run()
