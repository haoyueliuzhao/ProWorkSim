"""Test-only postmortem: observe the same Pylint message IDs on original and final product code."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
from close_organization_admission_v273_2 import ART, bundle
from proworksim.repository_sources_v054 import tree_manifest
from proworksim import software_public_regressions as public
from run_managed_coding import Actor, runtime

TASK = "pylint-dev__pylint-4970"
PATH = "tests/checkers/unittest_similar.py"
REPORTER = "pylint/testutils/reporter_for_tests.py"
OLD = 'return [text for text in linter.reporter.messages if text.startswith("R0801")]'
NEW = 'return [msg_id for msg_id in linter.reporter.message_ids if msg_id == "R0801"]'


def run():
    out = ART / "reporter-readout-control.json"
    if out.exists():
        return
    spec = read(ART / "protocol.json")["cases"][TASK]["row"]
    ep = ROOT / read(ART / "autonomous" / (TASK + ".json"))["episode"]
    final = read(ep / "closure/terminal-code/lock.json")
    target = bundle(ep, final["source_reference"], final["tree_sha256"])
    text = target["files"][PATH]
    if text.count(OLD) != 1 or "sigle = msg_id[0]" not in target["files"][REPORTER]:
        raise ValueError("The recorded readout does not match the archived source")
    corrected = text.replace(OLD, NEW)
    old_public = sorted((ep / "public-test-rpc").glob("*/request.json"))[-1]
    request = read(old_public)
    if request["tree_sha256"] != final["tree_sha256"]:
        raise ValueError("No exact final selection")
    scratch = ep.parents[3] / "scratch"
    scratch.mkdir(exist_ok=True, parents=True)
    rows = {}
    with TemporaryDirectory(dir=scratch) as tmp:
        folder = Path(tmp) / "actor"
        actor = Actor(spec, folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=260, hard_seconds=340)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member=request["actor_id"], live_members=lambda: (request["actor_id"],)
            )
            for i, (label, base) in enumerate(
                [("original_product", actor.baseline), ("locked_final_product", target)], 1
            ):
                files = {**base["files"], PATH: corrected}
                metadata = {**base["entry_metadata"], PATH: target["entry_metadata"][PATH]}
                tree = tree_manifest(files, metadata)["tree_sha256"]
                v = actor.test(
                    files=files,
                    entry_metadata=metadata,
                    request={
                        **request,
                        "call_index": i,
                        "tree_sha256": tree,
                        "source_reference": {
                            "object_id": "test-only-readout-control",
                            "version_id": tree,
                        },
                        "hard_deadline_monotonic": deadline.hard_at,
                    },
                )
                ex = v["execution"]
                nodes, errors = public.case_facts(v, files)
                if (
                    not ex["command_executed"]
                    or ex["timed_out"]
                    or ex["hidden_evaluator"]
                    or ex["input_tree_sha256"] != tree
                    or ex["public_test_selection"] != request["public_test_selection"]
                ):
                    raise ValueError("Public execution mismatch")
                named = {
                    n: s
                    for n, s in nodes.items()
                    if "test_zero_min_similarity_lines" in n
                    or "test_nonzero_min_similarity_lines" in n
                }
                if len(named) != 2:
                    raise ValueError("Missing named worker tests")
                rows[label] = dict(
                    tree=tree,
                    counts=ex["counts"],
                    selected=named,
                    errors={n: errors[n]["detail"][:300] for n in named if n in errors},
                    stdout_sha256=ex["stdout_sha256"],
                )
        finally:
            actor.close()
        assert read(folder / "cleanup.json")["owned_actor_removed"]
    save(
        out,
        dict(
            task=TASK,
            source=str(old_public.relative_to(ROOT)),
            model_final_tree=final["tree_sha256"],
            original_readout=OLD,
            diagnostic_readout=NEW,
            test_file=PATH,
            reporter_file=REPORTER,
            model_test_sha256=sha256(text.encode()).hexdigest(),
            test_only_sha256=sha256(corrected.encode()).hexdigest(),
            condition="Same worker-selected suite and fixture under both products; only the test's message accessor is changed. No hidden evaluation or worker feedback.",
            rows=rows,
            model_calls=0,
            changed_autonomous_result=False,
            owned_actor_removed=True,
        ),
    )


if __name__ == "__main__":
    run()
