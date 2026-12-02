"""Track actual patch access, independent version checks, staff requests, and terminal delivery."""

from collections import Counter
from decimal import Decimal
from pathlib import Path
import json
import mmap
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_react_access_v264_1 as batch
import report_react_v264 as common
import recover_access_watch_v264_1 as watch_recovery
from proworksim.software_benchmark_candidates_v054 import checked


def software_events(world):
    with world.open("rb") as fd, mmap.mmap(fd.fileno(), 0, access=mmap.ACCESS_READ) as blob:
        key = b'\n  "software_events": '
        pos = blob.find(key)
        if pos < 0:
            raise ValueError(f"Missing public events in {world}")
        return json.JSONDecoder().raw_decode(blob[pos + len(key) :].decode())[0]


def score_detail(arm_dir, task, expected):
    for dirname in ("project-disk-score-code", "retry-code", "score-code"):
        path = arm_dir / dirname / "receipt.json"
        if not path.is_file():
            continue
        r = batch.read(path)
        if r.get("resolved") is None or r.get("candidate_tree_sha256") != expected.get(
            "candidate_tree_sha256"
        ):
            continue
        official = r.get("official_result")
        tests = official[1][task]["tests_status"] if official else {}
        return dict(
            receipt=str(path.relative_to(batch.ROOT)),
            official_code=r["resolved"],
            tests={
                name: dict(passed=len(case.get("success", [])), failed=case.get("failure", []))
                for name, case in tests.items()
            },
        )
    return dict(status="no_known_code_grade")


def endpoint_identity(arm_dir, row):
    ep=(arm_dir/row.get("generation_receipt","episode/result.json")).parent
    locked=batch.read(checked(batch.read(ep/"candidate-lock.json")))
    ref=batch.read(checked(locked["close_claim"]))
    out=dict(terminal_source=ref["terminal_source_reference"],
             delivered_source=ref["delivery_source_reference"],
             same_tree=locked["same_tree"],terminal_world_member=ref["designated_delivery_member"])
    for key, label in (("code","terminal_code"),("delivery","last_legal_delivery")):
        target=batch.read(checked(locked[label]))["tree_sha256"] if locked[label] else None
        grade=row[key]
        if grade["resolved"] is not None:
            assert grade.get("candidate_tree_sha256")==target
        out[key]=target
    verified=arm_dir/"endpoint-recovery/verified.json"
    if verified.exists():
        receipt=batch.read(verified)
        out["export_recovery"]=dict(boundary_sha256=receipt["raw_boundary"]["sha256"],
            original_world_sha256=receipt["original_world"]["sha256"],
            original_claim_sha256=(receipt.get("existing_close_claim") or {}).get("sha256"),
            delayed_export=bool(receipt.get("deferred_export")),
            partial_bundle_matched=receipt["agrees_with_first_partial_bundle"],
            new_model_calls=receipt["new_model_calls"])
    return out


def chain(task, arm, cut, graded):
    root = batch.OUT / task / arm / "episode"
    if not (root / "boundary.json").exists():
        return dict(status="missing_terminal_boundary")
    world = software_events(root / "prepared/world/control/state.json")
    start = cut["events"]
    if start and start[-1]["sequence"] > len(world):
        raise ValueError("Terminal world predates the fork")
    start_sequence = start[-1]["sequence"] if start else 0
    archived = {e["patch_id"]: e for e in world if e["kind"] == "patch_fixed"}
    table = {}
    for pid, e in archived.items():
        table[pid] = dict(
            author=e["actor_id"],
            source=e["source_reference"],
            sequence=e["sequence"],
            fixed_after_fork=e["sequence"] > start_sequence,
            handoffs=[],
            opens=[],
            checks=[],
            verdicts=[],
            integrations=[],
        )
    for e in world:
        row = table.get(e.get("patch_id"))
        if not row:
            continue
        ev = dict(seq=e["sequence"], actor=e["actor_id"], after_fork=e["sequence"] > start_sequence)
        if e["kind"] == "handoff":
            row["handoffs"].append(dict(**ev, recipient=e["recipient"]))
        if e["kind"] == "organization_v213:published_review_opened":
            identity = e.get("identity") or {}
            if identity.get("source_reference") == row["source"] and e["actor_id"] != row["author"]:
                row["opens"].append(ev)
        if e["kind"] == "organization_v141:candidate_reviewed":
            row["verdicts"].append(dict(**ev, decision=e["decision"]))
    successful = Counter()
    denials = Counter()
    requests = {}
    assessed = {}
    b = batch.read(root / "boundary.json")
    for o in b["outcomes"]:
        d = o.get("decision") or {}
        tool = d.get("action")
        args = d.get("arguments") or {}
        r = o.get("response") or {}
        if not r.get("ok"):
            reason = ((r.get("error") or {}).get("rejection") or {}).get("code")
            if reason:
                denials[reason] += 1
            continue
        successful[tool] += 1
        value = r.get("result") or {}
        sr = value.get("strategy_request")
        if sr:
            requests[sr["id"]] = dict(
                actor=o["worker_id"], task=sr["task"], with_note=bool(sr.get("note"))
            )
        pid = value.get("patch_id") or args.get("patch_id")
        row = table.get(pid)
        if not row or o["worker_id"] == row["author"]:
            continue
        test = value.get("versioned_test") or {}
        if (
            tool == "run_patch_review_tests"
            and test.get("patch_id") == pid
            and test.get("source_reference") == row["source"]
            and test["execution_status"] != "NOT_EXECUTED"
        ):
            row["checks"].append(
                dict(
                    seq=test["test_sequence"],
                    actor=o["worker_id"],
                    tree=test["tree_hash"],
                    passed=test["execution_status"] == "PASSED",
                    tests_run=(test.get("observed", {}).get("counts") or {}).get("tests_run"),
                    final_worktree=graded.get("code", {}).get("candidate_tree_sha256")
                    == test["tree_hash"],
                )
            )
        if tool == "integrate_patch" and value.get("conflict_count") == 0:
            row["integrations"].append(dict(actor=o["worker_id"], command=r["command_id"]))
    for path in sorted((root / "decisions").glob("*/state.json")):
        phase = path.with_name("phase-usage.json")
        if not phase.is_file() or not any(u["phase"] == "draft" for u in batch.read(phase)):
            continue
        s = batch.read(path)
        for q in s["project_graph"].get("organization_requests") or []:
            if q.get("id") in requests:
                assessed.setdefault(q["id"], []).append(path.parent.name)
    for pid, row in table.items():
        # Same actor, patch, ordered test then verdict; a green private test is not sufficient.
        row["returns_after_check"] = [
            dict(
                test_seq=c["seq"],
                verdict_seq=v["seq"],
                decision=v["decision"],
                actor=v["actor"],
                tests_run=c["tests_run"],
                passed=c["passed"],
                final_worktree=c["final_worktree"],
            )
            for v in row["verdicts"]
            if v["after_fork"]
            for c in [
                next(
                    (
                        c
                        for c in reversed(row["checks"])
                        if c["actor"] == v["actor"] and c["seq"] < v["seq"]
                    ),
                    None,
                )
            ]
            if c and c["tests_run"] is not None and c["tests_run"] > 0
        ]
    unique_checks = {
        (c["actor"], c["tree"]) for p in table.values() for c in p["checks"] if c["tests_run"]
    }
    unique_verdicts = {
        (r["actor"], p["source"]["object_id"], p["source"]["version_id"])
        for p in table.values()
        for r in p["returns_after_check"]
    }
    return dict(
        status="observed",
        checkpoint_identity=cut["identity"],
        fork_last_seq=start_sequence,
        public_patches=table,
        code_score=score_detail(root.parent, task, graded.get("code", {})),
        endpoint_identity=endpoint_identity(root.parent,graded),
        successful_tools=successful,
        refused=denials,
        requests=requests,
        request_ids_in_osa_inputs=assessed,
        independent_tests_with_cases=sum(
            bool(t["tests_run"]) for p in table.values() for t in p["checks"]
        ),
        independent_tests_on_final_tree=sum(
            bool(t["tests_run"]) and t["final_worktree"]
            for p in table.values()
            for t in p["checks"]
        ),
        returned_versioned_verdicts=sum(len(p["returns_after_check"]) for p in table.values()),
        distinct_independently_tested_member_trees=len(unique_checks),
        distinct_member_versions_with_verdict=len(unique_verdicts),
        adopted_peer_patches=sum(bool(p["integrations"]) for p in table.values()),
    )


def main():
    plan = batch.read(batch.PLAN)
    out = batch.read(batch.ART / "canonical-outcomes.json")
    groups = {task: o.get("arms", {}) for task, o in out["rows"].items() if o["admitted"]}
    others = [
        dict(task=t, status=r["status"], kind=r["kind"], watch=r.get("watch"))
        for t, r in out["rows"].items()
        if not r["admitted"]
    ]
    recovered_watch = batch.read(watch_recovery.ART / "outcome.json")
    others.append(dict(task=watch_recovery.TASK, stage=watch_recovery.V, **recovered_watch))
    opening = Decimal(plan["opening_nanoyuan"]) / 10**9
    rare_plan = batch.read(batch.ART / "rare-decisions/protocol.json")
    repair_plan = batch.read(batch.ART / "repair-replay/protocol.json")
    critic_plan = batch.read(batch.ART / "evidence-critic/protocol.json")
    panel = common.ReportPanel(
        [(batch.OUT, batch.V, groups), (watch_recovery.OUT, watch_recovery.V, {})],
        [
            batch.V,
            watch_recovery.V,
            rare_plan["version"],
            repair_plan["version"],
            critic_plan["version"],
        ],
        opening,
        others,
        out["not_started"],
        batch.ART,
    )
    common.report(panel)
    chains = {}
    for task, rs in groups.items():
        cp = batch.OUT / task / "branch/checkpoint"
        cut = dict(
            events=software_events(cp / "world/control/state.json"),
            identity=batch.read(cp / "manifest.json")["identity"],
        )
        chains[task] = {arm: chain(task, arm, cut, v) for arm, v in rs.items()}
    rare = []
    for path in sorted(batch.OUT.glob("*/*/future-sites/*/eligibility.json")):
        rare.append(
            dict(
                task=path.parents[3].name,
                arm=path.parents[2].name,
                receipt=str(path.relative_to(batch.ROOT)),
                cut=batch.read(path),
            )
        )
    batch.save(
        batch.ART / "patch-access.json", dict(episodes=chains, additional_prospective_cuts=rare)
    )


if __name__ == "__main__":
    main()
