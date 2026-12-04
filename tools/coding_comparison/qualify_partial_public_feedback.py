"""Compare completed native case feedback while an unchanged member-selected test group times out."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_case_progress_actor as progress
import replay_member_selected_cases_v273_5 as replay

ROOT, read, save = replay.ROOT, replay.read, replay.save
ART = replay.study.ART / "case-progress-control"
PLAN = ART / "protocol.json"


def freeze():
    if PLAN.is_file():
        return read(PLAN)
    src = read(replay.PLAN)
    check = src["selected_names"][0]
    files = [
        Path(__file__),
        Path(progress.__file__),
        progress.OBS,
        Path(progress.parser.__file__),
        replay.PLAN,
        replay.REQUEST,
    ]
    p = dict(
        task=replay.TASK,
        source=src["source"],
        tree=src["tree"],
        member=src["member"],
        module=src["test_path"],
        original_selection=read(replay.REQUEST)["public_test_selection"],
        separate_control=check,
        cells=[
            dict(label=a, product=b, progress=c, whole_selection=d)
            for a, b, c, d in [
                ("original-reporter-group", "candidate", False, True),
                ("progress-reporter-group", "candidate", True, True),
                ("candidate-single", "candidate", True, False),
                ("original-single", "original_with_member_test", True, False),
            ]
        ],
        inputs={
            str(Path(f).resolve().relative_to(ROOT)): replay.study.parent.file_sha(f) for f in files
        },
        command_seconds=65,
        transport_seconds=160,
        design="Same exact stock program and full worker-selected keyword list on the grouped candidate. Inner command timeout is deliberately shortened in both arms; the outer actor has time to return an authentic timeout receipt. A command-bound extra journal records each completed native case for the new observer. The overall group never receives a pass from partial progress. Previously measured exact single-case original and candidate are positive and negative controls.",
        scope="Prospective CPU engineering controls. The code and tests were selected by the earlier member. This diagnostic is not a fresh worker action and cannot retroactively replace that member's online response.",
    )
    save(PLAN, p)
    return p


def execute(p, cell):
    dest = ART / (cell["label"] + ".json")
    if dest.exists():
        return read(dest)
    issue = read(replay.study.PLAN)["cases"][p["task"]]
    q = read(replay.REQUEST)
    b = replay.bundle(replay.EP, p["source"], p["tree"])
    scratch = replay.study.GEN / "scratch"
    rec = dict(cell=cell["label"], status="technical_unknown")
    with TemporaryDirectory(dir=scratch, prefix="progress-control-") as tmp:
        folder = Path(tmp) / "actor"
        actor = progress.actor_class(
            progress=cell["progress"], command_seconds=p["command_seconds"]
        )(issue["row"], folder)
        try:
            actor.start()
            dl = replay.runtime.first.M.DispatchDeadline(
                soft_seconds=130, hard_seconds=p["transport_seconds"]
            )
            actor.bind_deadline(dl)
            actor.world = SimpleNamespace(
                scheduled_member=p["member"], live_members=lambda: (p["member"],)
            )
            if cell["product"] == "candidate":
                files, meta = b["files"], b["entry_metadata"]
            else:
                path = p["module"]
                files = {**actor.baseline["files"], path: b["files"][path]}
                meta = {**actor.baseline["entry_metadata"], path: b["entry_metadata"][path]}
            tree = replay.tree_manifest(files, meta)["tree_sha256"]
            if cell["product"] == "candidate" and tree != p["tree"]:
                raise ValueError("Wrong candidate")
            sel = (
                p["original_selection"]
                if cell["whole_selection"]
                else {**p["original_selection"], "keywords": [p["separate_control"]]}
            )
            source = (
                p["source"]
                if cell["product"] == "candidate"
                else dict(object_id="original-with-member-test", version_id=tree)
            )
            raw = actor.test(
                files=files,
                entry_metadata=meta,
                request={
                    **q,
                    "source_reference": source,
                    "tree_sha256": tree,
                    "call_index": 1,
                    "public_test_selection": sel,
                    "hard_deadline_monotonic": dl.hard_at,
                },
            )
            ex = raw["execution"]
            if (
                ex["input_tree_sha256"] != tree
                or ex["public_test_selection"] != sel
                or ex.get("hidden_evaluator")
                or not ex["command_executed"]
            ):
                raise ValueError("Unbound native execution")
            retained = raw["test_evidence"]["retained_journal"]
            named = retained.get("completed_named_calls", {})
            if (
                named.get("status") == "observed"
                and named["session_journal_sha256"] != retained["journal_sha256"]
            ):
                raise ValueError("Root journal mismatch")
            rec.update(
                status="executed",
                tree=tree,
                source=source,
                argv=ex["argv"],
                suite_pass=raw["passed"],
                suite_status=raw["validation_status"],
                wall_seconds=ex["wall_seconds"],
                normal_nodes=replay.public.case_facts(raw, files)[0],
                partial_feedback=named,
                feedback_scope=[
                    v
                    for v in raw["verification_diagnostics"]
                    if v["kind"] == "completed_named_tests_before_group_timeout"
                ],
                stdout_sha256=ex["stdout_sha256"],
                observer=raw["test_evidence"]["observer_sha256"],
            )
        except Exception as exc:
            rec["error"] = repr(exc)[:500]
        finally:
            actor.close()
            proof = folder / "cleanup.json"
            rec["removed"] = proof.is_file() and read(proof).get("owned_actor_removed") is True
    save(dest, rec)
    return rec


def run():
    p = read(PLAN)
    if any(replay.study.parent.file_sha(ROOT / f) != h for f, h in p["inputs"].items()):
        raise ValueError("Frozen control changed")
    with ThreadPoolExecutor(2) as pool:
        results = {r["cell"]: r for r in pool.map(lambda c: execute(p, c), p["cells"])}
    stock, new, success, failure = [results[c["label"]] for c in p["cells"]]
    node = p["module"] + "::" + p["separate_control"]
    valid = all(r["status"] == "executed" and r["removed"] for r in results.values())
    detailed = dict(
        complete_cells=valid,
        complete_controls_unchanged=success.get("normal_nodes", {}).get(node) == "passed"
        and failure.get("normal_nodes", {}).get(node) == "failed",
        full_selection_same=stock.get("argv") == new.get("argv")
        and stock.get("tree") == new.get("tree"),
        true_group_timeouts=all(
            r.get("suite_status") == "timed_out" and r.get("suite_pass") is False
            for r in (stock, new)
        ),
        completed_case_reported=new.get("partial_feedback", {}).get("nodes", {}).get(node)
        == "passed"
        and bool(new.get("feedback_scope")),
        baseline_has_no_completed_case=not stock.get("partial_feedback")
        and not stock.get("normal_nodes"),
    )
    save(
        ART / "results.json",
        dict(checks=detailed, passed=all(detailed.values()), api_calls=0, worker_actions=0),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
