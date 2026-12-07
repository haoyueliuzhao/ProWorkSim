"""Report only post-fork worker receipts, keeping inherited work and new costs separate."""

from collections import Counter
import json
from pathlib import Path
import sqlite3

from report_lifecycle_v301 import ROOT, process, read

DEST = ROOT / "artifacts/osa-restored-pair-v302"


def worker_receipts(episode):
    calls = {}
    actions = []
    for line in (episode / "runtime/experience.jsonl").open():
        event = json.loads(line)
        kind, p = event["kind"], event["payload"]
        if kind == "model_response":
            for choice in p["response"].get("choices", []):
                for tool in choice["message"].get("tool_calls") or []:
                    calls[(p["call_id"], tool["id"])] = tool["function"]
        if kind != "model_tool_result":
            continue
        key = (p["call_id"], p["model_tool_call_id"])
        fn = calls.get(key, {})
        response = p.get("world_response") or {}
        result = response.get("result") or {}
        op = fn.get("name")
        row = dict(actor=event["worker_id"], action=op, ok=response.get("ok"))
        if op in ("run_tests", "run_patch_review_tests"):
            row.update(
                {
                    k: result.get(k)
                    for k in (
                        "source_reference",
                        "executed",
                        "passed",
                        "counts",
                        "selection_normalization",
                    )
                }
            )
        if op in (
            "send_message",
            "handoff_patch",
            "integrate_patch",
            "fix_patch",
            "submit_integration",
        ):
            row.update(
                {
                    k: result[k]
                    for k in (
                        "message_sequence",
                        "recipient",
                        "patch_id",
                        "source_reference",
                        "submitted",
                        "delivered",
                        "adopted",
                    )
                    if k in result
                }
            )
        actions.append(row)
    return actions


def main():
    protocol = read(DEST / "fork-protocol.json")
    base = ROOT / "runs/coding-baselines-25-20261130"
    name, task = protocol["attempt"], protocol["task"]
    controls = read(DEST / "restore-control.json")
    rows = {}
    with sqlite3.connect(f"file:{ROOT / protocol['ledger']}?mode=ro", uri=True) as db:
        for arm in protocol["pair"]:
            folder = base / "generation" / name / arm / task
            ep = folder / "episode"
            end, score = read(folder / "generation-status.json"), read(folder / "endpoints.json")
            if not end or not score:
                raise RuntimeError(f"Missing terminal or scoring receipt for {arm}")
            physical = list(
                db.execute(
                    "select status,tokens,amount,usage from calls where task=? and arm=?",
                    (task, name + "-" + arm),
                )
            )
            cost = Counter()
            for status, tokens, amount, usage in physical:
                cost[status + "_calls"] += 1
                if status == "settled":
                    u = json.loads(usage)
                    cost.update(
                        tokens=tokens,
                        input=u["prompt_tokens"],
                        output=u["completion_tokens"],
                        nanoyuan=amount,
                    )
            if (
                cost["pending_calls"]
                or end["logical_tokens"] != controls["inherited_per_arm"] + cost["tokens"]
            ):
                raise ValueError("Unreconciled fork usage")
            score_dir = base / "scores" / name / arm / task
            reports = list(score_dir.glob("logs/run_evaluation/*/*/*/report.json"))
            checks = read(folder / "fork-equivalence.json")["checks"]
            rows[arm] = dict(
                status=end["status"],
                termination=end["termination"],
                error=end.get("error"),
                endpoints=score,
                official_cases=read(reports[0]).get(task) if len(reports) == 1 else None,
                submitted=read(ep / "closure/lock.json").get("submitted"),
                inheritance_verified=all(checks.values()),
                restoration_checks=checks,
                inherited=controls["inherited_per_arm"],
                logical=end["logical_tokens"],
                new_usage=dict(cost),
                decisions=process(ep),
                actions=worker_receipts(ep),
                receipts=str(folder.relative_to(ROOT)),
            )
        paid, pending = db.execute(
            "select sum(case when status='settled' then amount else 0 end), "
            "sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()
    result = dict(
        task=task,
        manifest=controls["manifest"],
        step=controls["step"],
        arms=rows,
        complete_pair=all(
            r["status"] == "closed"
            and r["inheritance_verified"]
            and type(r["endpoints"]["code"].get("resolved")) is bool
            for r in rows.values()
        ),
        ledger_settled_nanoyuan=paid,
        ledger_pending_nanoyuan=pending,
    )
    (DEST / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
