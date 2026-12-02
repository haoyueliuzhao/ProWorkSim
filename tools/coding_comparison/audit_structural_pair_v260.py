"""Join actual activated operations to the offered menu, worker receipts and locked endpoints."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
V = "osa-structural-pair-v260-1"
ART = ROOT / "artifacts" / V
OUT = ROOT / "runs/coding-baselines-25-20261130/generation" / V
MATERIAL = {
    "begin_work",
    "complete_work",
    "complete_evidence",
    "reopen_work",
    "fix_patch",
    "handoff_patch",
    "integrate_patch",
    "org_review_patch",
    "submit_integration",
}
TESTS = {"run_tests", "run_patch_review_tests"}


def read(path):
    return json.loads(path.read_bytes())


def arm_receipts(arm, plan, outcomes, run_root):
    folder = run_root / arm / "episode"
    result = read(folder / "result.json")
    if result["status"] != "closed":
        return dict(status=result["status"], error=result.get("error"))
    boundary = read(folder / "boundary.json")
    fork = read(folder / "fork.json")
    source = ROOT / plan["source"]
    start = read(source / "decision-state.json")
    state = read(source / "checkpoint/state.json")
    offset = dict(dict(state["__dict__"])["runtime"]["__dict__"])["opportunities"]
    assert fork["proof"]["checkpoint_identity"] == plan["checkpoint_identity"]
    assert fork["proof"]["prefix_tokens"] == plan["prefix_tokens"]
    decisions = []
    for f in sorted((folder / "decisions").glob("*/decision.json")):
        d = read(f)
        menu = read(f.with_name("state.json"))
        candidates = menu["candidates"]
        proposal = f.with_name("proposal.json")
        choice = read(proposal).get("choice") if proposal.exists() else None
        cid = choice.split("/", 1)[0] if isinstance(choice, str) else None
        selected = candidates.get(cid, {})
        status = d["status"]
        if status == "CHANGE":
            assert d["completed"] == selected["operations"]
        decisions.append(
            dict(
                step=d["opportunity"],
                status=status,
                choice=choice,
                offered_new=sorted({c["family"] for c in candidates.values() if c.get("family")}),
                activated_family=selected.get("family") if status == "CHANGE" else None,
                effective_operations=d.get("completed", []),
                error=d.get("error", "").splitlines()[:1],
            )
        )
    actions = Counter()
    actors = Counter()
    tests = Counter()
    receipts = []
    for i, event in enumerate(boundary["outcomes"], offset + 1):
        dec = event.get("decision") or {}
        action = dec.get("action")
        reply = event.get("response") or {}
        if not action:
            continue
        r = reply.get("result") or {}
        actor = event["worker_id"]
        actors[actor] += 1
        actions[action] += 1
        if action in TESTS:
            status = "not_executed"
            if reply.get("ok") and r.get("executed") and r.get("command_executed", True):
                status = (
                    "passed"
                    if r.get("passed") is True
                    else "failed"
                    if r.get("passed") is False
                    else "unknown"
                )
            tests[status] += 1
        if action in MATERIAL | TESTS:
            args = dec.get("arguments") or {}
            err = reply.get("error")
            receipts.append(
                dict(
                    step=i,
                    actor=actor,
                    action=action,
                    ok=reply.get("ok"),
                    command=reply.get("command_id"),
                    task=args.get("task_id") or args.get("task_ids"),
                    patch=r.get("patch_id") or args.get("patch_id"),
                    destination=args.get("to_member"),
                    source_reference=r.get("source_reference"),
                    passed=r.get("passed"),
                    conflict_count=r.get("conflict_count"),
                    rejection=(err.get("code") or err.get("error_type"))
                    if isinstance(err, dict)
                    else None,
                )
            )
    settled = next(
        x for x in outcomes["charges"] if x[0] == plan["version"] + "/" + arm and x[1] == "settled"
    )
    assert settled[3] + plan["prefix_tokens"] == result["logical_tokens"], (
        settled,
        result["logical_tokens"],
    )
    scores = {}
    for k in ("code", "delivery"):
        record = read(run_root / arm / ("score-" + k) / "receipt.json")
        assert record["instance_id"] == plan["task"]["instance_id"]
        scores[k] = {
            key: record[key]
            for key in (
                "status",
                "resolved",
                "run_id",
                "official_image",
                "cleanup_errors",
                "candidate_tree_sha256",
                "episode_lock",
            )
            if key in record
        }
        files = list((run_root / arm / ("score-" + k)).rglob("report.json"))
        if len(files) == 1:
            by_instance = read(files[0]).get(plan["task"]["instance_id"], {})
            scores[k]["test_status"] = by_instance.get("tests_status")
    prefix_identity = start["delivery_readiness"]["final_identity"]
    lock = read(Path(read(folder / "candidate-lock.json")["path"]))
    code = read(Path(lock["terminal_code"]["path"]))
    identity_keys = ("source_reference", "files_sha256", "entry_metadata_sha256")
    for key in ("files_sha256", "entry_metadata_sha256"):
        assert key in code and key in prefix_identity
    actor_cleanup = read(folder / "actor/cleanup.json")
    return dict(
        arm=arm,
        prefix_step=offset,
        prefix_tokens=plan["prefix_tokens"],
        prefix_packages=sorted(start["graph"]["work"]),
        source_identity=fork["proof"]["checkpoint_identity"],
        terminal=result["termination"],
        prefix_code_identity={k: prefix_identity[k] for k in identity_keys},
        final_code_identity={k: code[k] for k in identity_keys},
        final_files_equal_prefix=all(
            prefix_identity[k] == code[k] for k in ("files_sha256", "entry_metadata_sha256")
        ),
        actor_cleanup=actor_cleanup,
        logical_tokens=result["logical_tokens"],
        new_paid_requests=settled[2],
        new_tokens=settled[3],
        cost_nanoyuan=settled[4],
        strategy_tokens=result["osa_tokens"],
        decisions=decisions,
        worker_actions=actions,
        actors=actors,
        public_tests=tests,
        work_receipts=receipts,
        scores=scores,
        cleanup_errors=result.get("cleanup_errors", []),
    )


def audit_folder(art, run_root):
    plan = read(art / "protocol.json")
    result = read(art / "outcomes.json")
    audit = {a: arm_receipts(a, plan, result, run_root) for a in plan["arms"]}
    (art / "trajectory-audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
    )


def batch_summary(extra):
    folders = [ART, *sorted((ROOT / "artifacts" / extra).glob("*/trajectory-audit.json"))]
    folders = [p.parent if p.is_file() else p for p in folders]
    if len(folders) != 3:
        raise ValueError("All three paired trajectory audits are required")
    totals = {arm: Counter() for arm in ("existing", "expanded")}
    cases = {}
    for folder in folders:
        plan = read(folder / "protocol.json")
        iid = plan["task"]["instance_id"]
        cases[iid] = {}
        for arm, record in read(folder / "trajectory-audit.json").items():
            decisions = record["decisions"]
            scores = record["scores"]
            summary = dict(
                logical_tokens=record["logical_tokens"],
                new_tokens=record["new_tokens"],
                cost_nanoyuan=record["cost_nanoyuan"],
                requests=record["new_paid_requests"],
                strategy_tokens=record["strategy_tokens"],
                decisions=len(decisions),
                decisions_offering_new=sum(bool(row["offered_new"]) for row in decisions),
                activated_changes=sum(row["status"] == "CHANGE" for row in decisions),
                activated_new=sum(bool(row["activated_family"]) for row in decisions),
                code=bool(scores["code"]["resolved"]),
                delivery=bool(scores["delivery"]["resolved"]),
            )
            assert scores["code"]["status"] == "official_report" and scores["delivery"][
                "status"
            ] in {"official_report", "no_legal_delivery"}
            assert (
                record["actor_cleanup"]["owned_actor_removed"]
                and not record["actor_cleanup"]["other_objects_touched"]
            )
            assert not record["cleanup_errors"] and not any(
                score.get("cleanup_errors") for score in scores.values()
            )
            totals[arm].update(summary)
            cases[iid][arm] = {
                **summary,
                "terminal": record["terminal"],
                "final_files_equal_prefix": record["final_files_equal_prefix"],
                "code_score": scores["code"]["status"],
                "delivery_score": scores["delivery"]["status"],
            }
    probes = [
        row
        for v in ("osa-structural-v260", "osa-structural-v260-1")
        for row in read(ROOT / "artifacts" / v / "decisions.json")["ledger"]
    ]
    assert all(r[1] == "settled" for r in probes)
    probe_cost = sum(x[4] for x in probes)
    total_cost = probe_cost + sum(v["cost_nanoyuan"] for v in totals.values())
    opening = read(ROOT / "artifacts/osa-field-repair-v257-1/outcomes.json")["balance_nanoyuan"]
    import sqlite3

    with sqlite3.connect(f"file:{OUT.parent.parent / 'cash.sqlite'}?mode=ro", uri=True) as db:
        active = db.execute(
            "select count(*) from calls where method like 'osa-structural-%' and status in ('pending','block_hold')"
        ).fetchone()[0]
    summary = dict(
        cases=cases,
        per_arm_totals=totals,
        physical_requests=sum(x[2] for x in probes) + sum(v["requests"] for v in totals.values()),
        physical_tokens=sum(x[3] for x in probes) + sum(v["new_tokens"] for v in totals.values()),
        physical_cost_nanoyuan=total_cost,
        opening_balance_nanoyuan=opening,
        remaining_after_this_batch_nanoyuan=opening - total_cost,
        active_batch_reservations=active,
        identity="Historical prefix counted logically per arm; physical charges count only new work. Three development pairs, four repository endpoints per issue. No automatic model retries.",
    )
    assert not active
    (ROOT / "artifacts" / extra / "batch-audit.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    audit_folder(ART, OUT)
    extra = "osa-structural-preedit-v260-1"
    for result in sorted((ROOT / "artifacts" / extra).glob("*/outcomes.json")):
        audit_folder(result.parent, OUT.parent / extra / result.parent.name)
    batch_summary(extra)
