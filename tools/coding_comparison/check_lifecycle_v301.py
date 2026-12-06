"""Exercise the Worker entry and replay historical stopping evidence before paid generation."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_candidate_finish_v300 import (
    finish,
    fixture,
    pilot,
    replay,
    observer_control,
    READ,
    ROOT,
    frozen_world,
)
from proworksim.software_work_notices import work_access
from proworksim.repository_sources_v054 import RepositorySources
from proworksim.software_benchmark_candidates_v054 import read_episode_candidates
from prepare_lifecycle_v301 import DEST

STALE = "close the package again before submission"


def historical():
    prior = ROOT / "artifacts/osa-common-workflow-v300"
    specs = {r["instance_id"]: r for r in READ(prior / "protocol.json")["rows"]}
    rows = []
    scanned = stale = 0
    for r in READ(prior / "results.json")["rows"]:
        ep = ROOT / r["receipts"] / "episode"
        for f in (ep / "api").glob("*/request.json"):
            packet = READ(f)["payload"]
            wire = packet.get("wire") or {}
            if not wire.get("tools"):
                continue
            scanned += 1
            stale += any(
                STALE in str(m.get("content", ""))
                for m in wire["messages"]
                if m["role"] in ("system", "user")
            )
        if not r["code"] or r["active_finish"]:
            continue
        w = frozen_world(ep, specs[r["task"]])
        w.__class__ = finish.World
        w.source_provider = RepositorySources(ep / "actor/source-manifest.json")
        source = w.org_current_identity(finish.SIGNER)["source_reference"]
        checks = [
            finish.public_check(t)
            for t in w.audit_state()["tests"].values()
            if t.get("source_reference") == source
        ]
        access = work_access(w, finish.SIGNER)
        assert STALE not in str(access)
        locked = read_episode_candidates(READ(ep / "candidate-lock.json"))
        bundle = w._bundle(finish.SIGNER)[2]
        assert (
            locked["terminal_code"]["files"] == bundle["files"]
            and locked["terminal_code"]["entry_metadata"] == bundle["entry_metadata"]
        )
        assert locked["last_legal_delivery"] is None
        w._operation_context = {"operation_id": "offline-v301"}
        receipt = w._tool_project_action(finish.SIGNER, finish.PROJECT, finish.TOOL, {})
        assert receipt["submitted"] and receipt["source_reference"] == source
        rows.append(
            dict(
                task=r["task"],
                arm=r["arm"],
                source=source,
                checks=checks,
                revised_edit_notice=access,
                original_active=False,
                hypothetical_finish=True,
                saved_tree_verified=True,
            )
        )
    assert len(rows) == 4 and stale >= 5
    return dict(
        historical_worker_tool_requests=scanned,
        historical_with_old_notice=stale,
        correct_but_unsubmitted=rows,
    )


def sdk(w, rt, root):
    w.freeze_worker_graph()
    results = []
    for _ in range(16):
        rt.select_next()
        e = rt.step()
        if e["worker_id"] != finish.SIGNER:
            continue
        act = e["decision"]["action"]
        res = e["response"]
        if not res["ok"]:
            raise ValueError((act, res))
        results.append(
            dict(
                action=act,
                passed=res["result"].get("passed"),
                source=res["result"].get("source_reference"),
            )
        )
        if act == finish.TOOL:
            break
    assert [x["passed"] for x in results if x["action"] == "run_tests"] == [False, True], results
    assert w.protocol()["terminal"] == "DELIVERED"
    return results


def run():
    seq = iter(
        [
            ("run_tests", {}),
            ("begin_work", {"task_id": "work_root"}),
            ("write_file", {"path": "sample.py", "text": "value = 2\n"}),
            ("run_tests", {}),
            (finish.TOOL, {}),
        ]
    )

    def choice(member, wire):
        assert STALE not in str(wire)
        return next(seq) if member == finish.SIGNER else ("list_files", {})

    with TemporaryDirectory() as tmp:
        observed = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": finish.install}
        )(Path(tmp), graph_control=sdk, execution_factory=finish.Execution, scripted_action=choice)
    pilot.save(
        DEST / "stage-a.json",
        dict(
            sdk=observed,
            latest_replays=historical(),
            prior_five_and_integration_controls=replay(),
            observer=observer_control(),
            provider_calls=0,
        ),
    )


def reconstruct():
    from proworksim.software_benchmark_candidates_v054 import export_git_patch

    summaries = READ(ROOT / "artifacts/osa-original25-online-v299/historical19-audit.json")["rows"]
    controls = []
    for r in summaries:
        if r["task"] not in ("scikit-learn__scikit-learn-14629", "mwaskom__seaborn-3069"):
            continue
        ep = (ROOT / r["selected"]["endpoints"]).parent / "episode"
        pair = read_episode_candidates(READ(ep / "candidate-lock.json"))
        candidate = pair["terminal_code"]
        base = READ(ep / "actor/initial-tree.json")
        with TemporaryDirectory() as tmp:
            receipt = export_git_patch(
                base, candidate, Path(tmp) / "review.patch", policy=base["file_policy"]
            )
        original = READ(ep / "closure/terminal-code/patch-receipt.json")
        assert (
            receipt["round_trip_verified"]
            and receipt["candidate_git_tree"] == original["candidate_git_tree"]
        )
        controls.append(
            dict(
                task=r["task"],
                base=receipt["base_git_tree"],
                candidate=receipt["candidate_git_tree"],
                round_trip_verified=True,
                candidate_sha256=receipt["candidate_tree_sha256"],
            )
        )
    assert len(controls) == 2
    pilot.save(DEST / "fresh-export-controls.json", dict(rows=controls, provider_calls=0))


if __name__ == "__main__":
    if sys.argv[1:] == ["export"]:
        reconstruct()
    else:
        run()
