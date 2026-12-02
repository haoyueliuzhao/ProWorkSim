"""Join locked endpoint receipts, actual provider usage and observed post-fork actions."""

from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
VERSION = "osa-workflow-v261"
ART = ROOT / "artifacts" / VERSION
RUN = ROOT / "runs/coding-baselines-25-20261130"
OUT = RUN / "generation" / VERSION


def read(path):
    return json.loads(path.read_bytes())


def actions(episode):
    boundary = read(episode / "boundary.json")
    counts = Counter()
    rejections = Counter()
    decisions = Counter()
    for e in boundary["outcomes"]:
        tool = (e.get("decision") or {}).get("action")
        if not tool:
            continue
        counts["tool_calls_with_receipt"] += 1
        reply = e.get("response") or {}
        r = reply.get("result") or {}
        if not reply.get("ok"):
            err = reply.get("error") or {}
            rejections[(err.get("rejection") or {}).get("code") or err.get("type") or "other"] += 1
        if tool in ("run_tests", "run_patch_review_tests") and r.get("executed"):
            counts["public_tests"] += 1
        if tool == "send_message" and r.get("message_sequence"):
            counts["messages_delivered"] += 1
        if tool == "handoff_patch" and r.get("handoff_sequence"):
            counts["patch_handoffs_delivered"] += 1
        if r.get("channel_request") and r.get("delivered") is False:
            counts["channel_request_replies"] += 1
        if tool == "integrate_patch" and r.get("patch_id") and r.get("conflict_count") == 0:
            counts["clean_integrations"] += 1
        if tool == "record_public_check" and r.get("binding_sequence"):
            counts["checks_bound"] += 1
        if tool == "org_review_patch" and r.get("review_id"):
            counts["reviews_recorded"] += 1
        if tool == "submit_integration" and r.get("delivery_id"):
            counts["formal_submissions"] += 1
        if tool == "submit_integration" and r.get("submitted") is False:
            counts["explicit_closeouts_awaiting_external_work"] += 1
    for p in (episode / "decisions").glob("*/decision.json"):
        data = read(p)
        decisions[data["status"]] += 1
        if data["status"] in ("KEEP", "ABSTAIN"):
            proposal = read(p.with_name("proposal.json"))
            if "work_plan" not in proposal:
                counts["incumbent_decisions_without_a_new_check"] += 1
        if data["status"] == "CHANGE":
            counts["channel_grants"] += len(
                {o["request"] for o in data["completed"] if o.get("request")}
            )
            counts["two_person_transfers"] += sum(
                bool(o.get("base_review")) for o in data["completed"]
            )
    wire_counts = Counter()
    menu_sizes = Counter()
    for path in (episode / "api").glob("*/request.json"):
        wire = read(path)["payload"]["wire"]
        if not wire.get("tools"):
            continue
        wire_counts["physical_action_requests"] += 1
        menu_sizes[len(wire["tools"])] += 1
        texts = [m.get("content") or "" for m in wire["messages"] if m["role"] == "user"]
        if any("must call select_arrangement" in s for s in texts):
            wire_counts["old_arrangement_instruction_present"] += 1
        if any(
            s.startswith("Common real-work prefix, before any intervention assignment.")
            for s in texts
        ):
            wire_counts["old_split_instruction_present"] += 1
    return dict(
        counts=counts,
        rejected=rejections,
        osa_decisions=decisions,
        wire_counts=wire_counts,
        worker_menu_sizes=menu_sizes,
    )


def main():
    plan = read(ART / "protocol.json")
    rows = []
    with sqlite3.connect(f"file:{RUN / 'cash.sqlite'}?mode=ro", uri=True) as db:
        for task in [r["task"] for r in plan["screen"] if r["pre_edit"]]:
            p = read(ART / task / "protocol.json")
            outcome = read(ART / task / "outcomes.json")
            for arm in plan["arms"]:
                ep = OUT / task / arm / "episode"
                raw = read(ep / "result.json")
                fork = read(ep / "fork.json")["proof"]
                assert (
                    fork["checkpoint_identity"] == p["checkpoint_identity"]
                    and not fork["prefix_recharged"]
                )
                records = db.execute(
                    "select status,tokens,amount,usage from calls where task=? and method=?",
                    (task, VERSION + "/" + arm),
                ).fetchall()
                assert records and all(status == "settled" for status, *_ in records)
                t = sum(r[1] for r in records)
                prompt = sum(json.loads(r[3])["prompt_tokens"] for r in records)
                output = sum(json.loads(r[3])["completion_tokens"] for r in records)
                assert t == prompt + output
                if raw["status"] == "closed":
                    assert t + fork["prefix_tokens"] == raw["logical_tokens"]
                scores = outcome["rows"][arm]["scores"]
                cleanup = read(ep / "actor/cleanup.json")
                official = {}
                if scores.get("code", {}).get("status") == "official_report":
                    report = read(ep.parent / "score-code/receipt.json")
                    result = report["official_result"][1][task]
                    official = {
                        group: {"passed": len(values["success"]), "failed": values["failure"]}
                        for group, values in result["tests_status"].items()
                    }
                rows.append(
                    dict(
                        task=task,
                        arm=arm,
                        generation=raw["status"],
                        official_code_tests=official,
                        actor_cleanup=cleanup,
                        termination=raw.get("termination"),
                        code=scores.get("code", {}).get("resolved"),
                        delivery=scores.get("delivery", {}).get("resolved"),
                        score_status={k: v["status"] for k, v in scores.items()},
                        prefix_tokens=fork["prefix_tokens"],
                        new_team_tokens=t,
                        new_input_tokens=prompt,
                        new_output_tokens=output,
                        model_requests=len(records),
                        osa_tokens=raw.get("osa_tokens"),
                        logical_team_tokens=raw.get("logical_tokens"),
                        cny=str(Decimal(sum(r[2] for r in records)) / 10**9),
                        **(actions(ep) if (ep / "boundary.json").exists() else {}),
                    )
                )
        unsettled = db.execute(
            "select count(*) from calls where method like ? and status not in ('settled','released')",
            (VERSION + "/%",),
        ).fetchone()[0]
        spent = db.execute("select sum(amount) from calls where status='settled'").fetchone()[0]
    summary = dict(
        rows=rows,
        batch_cny=str(sum(Decimal(r["cny"]) for r in rows)),
        batch_tokens=sum(r["new_team_tokens"] for r in rows),
        unresolved_cash_records=unsettled,
        cumulative_cash_cap_cny=str(Decimal(plan["cash_cap"]) / 10**9),
        cumulative_cash_spent_cny=str(Decimal(spent) / 10**9),
    )
    (ART / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    for r in rows:
        print(r["task"], r["arm"], r["code"], r["delivery"], r["new_team_tokens"], r["cny"])


if __name__ == "__main__":
    main()
