"""Audit individual v301 attempts and report the factorial, repeat and fork populations separately."""

from collections import Counter
from functools import lru_cache
from datetime import datetime
import fcntl
import json
from pathlib import Path
import sqlite3
import sys
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
V = "osa-lifecycle-v301"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V


def read(f):
    return json.loads(f.read_bytes()) if f.is_file() else {}


@lru_cache(maxsize=2048)
def worker_wire(file):
    d = read(file)["payload"]
    w = d["wire"]
    return (
        d.get("member_id"),
        any(
            "close the package again before submission" in str(m.get("content", "")).lower()
            for m in w.get("messages", [])
            if m["role"] in ("system", "user")
        ),
    )


def process(ep):
    decisions = []
    ledger = read(ep / "assignment-ledger.json")
    orders = {v["assignment_id"]: v for v in ledger} if isinstance(ledger, list) else {}
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        d = read(f)
        status = d["status"]
        row = dict(at=d["opportunity"], status=status, cost_tokens=d.get("tokens", 0))
        if status not in ("KEEP", "ABSTAIN", "unassessed_budget"):
            st = read(f.parent / "state.json")
            prop = read(f.parent / "proposal.json")
            cand = st.get("candidates", {}).get(prop.get("choice"), {})
            order = orders.get(d.get("key"), {})
            products = order.get("native_products", [])
            art = order.get("artifacts", [])
            who = cand.get("producer")
            end_at = (order.get("released_at") or {}).get("event")
            row.update(
                key=d.get("key"),
                ordered_operations=cand.get("operations", []),
                producer=who,
                channel_request=cand.get("request"),
                verified_product_evidence=[
                    a.get("verification_ids") for a in art if a.get("verification_ids")
                ]
                + [p.get("verified") for p in products if p.get("verified")],
                formed_native_patch_ids=[p["patch"] for p in products if p.get("formed")],
                peer_receipt_evidence=[p.get("handoffs") for p in products if p.get("handoffs")]
                + [a.get("delivered_at") for a in art if a.get("delivered_at")],
                adoption_receipts=[
                    p.get("adoptions") for p in products + art if p.get("adoptions")
                ],
                previously_observed_product=[p.get("previously_observed") for p in products],
                recipient=cand.get("consumer"),
                expected=cand.get("artifact"),
                graph_before=d.get("version_before"),
                graph_after=d.get("version_after"),
                next_graph_hash=d.get("after"),
                assignment_end_event=end_at,
                native_products=products,
                explicit_products=art,
                prior_patch_routes=order.get("existing_patch_routes", []),
                findings=order.get("addressed_findings", []),
                attributable_problem_resolution=None,
                receiver_new_information=None,
                source=str(f.relative_to(ROOT)),
            )
        decisions.append(row)
    log = ep / "runtime/experience.jsonl"
    changes = [d for d in decisions if d["status"] == "CHANGE"]
    if changes and log.exists():
        for d in changes:
            d["producer_next_opportunity"] = None
        with log.open() as stream:
            for line in stream:
                if '"organization_work_opportunity_v049"' not in line[:140]:
                    continue
                e = json.loads(line)
                v = e["payload"]
                for d in changes:
                    if (
                        d["producer_next_opportunity"] is None
                        and e.get("worker_id") == d["producer"]
                        and v["opportunity_ordinal"] > d["at"]
                        and (
                            d["assignment_end_event"] is None
                            or v.get("world_event_sequence", 0) < d["assignment_end_event"]
                        )
                    ):
                        d["producer_next_opportunity"] = v["opportunity_ordinal"]
    transitions = ep / "relation-transitions.jsonl"
    if transitions.exists():
        history = [json.loads(line) for line in transitions.open()]
        for d in changes:
            if d["channel_request"]:
                d["channel_outcome"] = [
                    e
                    for e in history
                    if e["request"] == d["channel_request"] and e["step"] >= d["at"]
                ]
    return decisions


@lru_cache(maxsize=100)
def closed_process(ep):
    return process(ep)


def contrasts(rows, tasks):
    weights = {
        "opening_with_unchanged_graph": {"O-Init": 1, "K": -1},
        "dynamic_after_fixed_opening": {"O-Dynamic": 1, "K": -1},
        "dynamic_after_model_opening": {"O-Full": 1, "O-Init": -1},
        "opening_with_dynamic_control": {"O-Full": 1, "O-Dynamic": -1},
        "interaction": {"O-Full": 1, "O-Init": -1, "O-Dynamic": -1, "K": 1},
    }
    result = {}
    for metric in ("delivery", "code"):
        table = {(r["task"], r["arm"]): r[metric] for r in rows if r["phase"] == "main"}
        result[metric] = {}
        for name, settings in weights.items():
            differences = {
                t: sum(w * table[t, a] for a, w in settings.items())
                for t in tasks
                if all(type(table.get((t, a))) is bool for a in settings)
            }
            result[metric][name] = dict(
                known=len(differences),
                planned=len(tasks),
                by_task=differences,
                confirmed_mean=sum(differences.values()) / len(differences)
                if differences
                else None,
            )
    return result


def result():
    plan = read(DEST / "protocol.json")
    with sqlite3.connect(f"file:{GEN / 'cash.sqlite'}?mode=ro", uri=True) as db:
        money = list(db.execute("select id,task,arm,status,tokens,amount,usage from calls"))
    rows = []
    for phase, tasks, arms in (
        ("main", plan["pilot"], plan["arms"]),
        ("repeat", plan["repetitions"], [a + "-r2" for a in plan["arms"]]),
        ("pair", plan["pilot"], ["O-Full-KEEP", "O-Full-ADAPT"]),
    ):
        for t in tasks:
            for a in arms:
                folder = GEN / a / t
                ep = folder / "episode"
                start = read(folder / "started.json")
                end = read(folder / "generation-status.json")
                grade = read(folder / "endpoints.json")
                if (
                    phase == "pair"
                    and not start
                    and not (GEN / "O-Full" / t / "episode/first-eligible/boundary.json").exists()
                ):
                    continue
                prefix = V + "-" + a
                costs = {
                    role: Counter()
                    for role in ("opening_osa", "midtask_osa", "worker", "unattributed")
                }
                for rid, task, arm, status, tok, amt, body in money:
                    if task != t or arm not in (prefix, prefix + "-opening") or status != "settled":
                        continue
                    uid = rid.rsplit(":", 1)[-1]
                    role = (
                        "opening_osa"
                        if arm.endswith("-opening")
                        else (
                            "midtask_osa"
                            if (ep / "osa-api" / uid).is_dir()
                            else "worker"
                            if (ep / "api" / uid).is_dir()
                            else "unattributed"
                        )
                    )
                    u = json.loads(body)
                    costs[role].update(
                        calls=1,
                        input=u["prompt_tokens"],
                        output=u["completion_tokens"],
                        tokens=tok,
                        nano_yuan=amt,
                    )
                wires = [
                    worker_wire(f)
                    for f in (ep / "api").glob("*/request.json")
                    if f.with_name("usage.json").is_file()
                ]
                inherited = read(folder / "inherited-prefix.json")
                graph = read(ep / "opening-contract.json").get("receipt", {}).get("after", {})
                receipts = read(ep / "closure/lock.json")
                rows.append(
                    dict(
                        task=t,
                        arm=a,
                        phase=phase,
                        status=end.get("status", "running" if start else "not_started"),
                        termination=end.get("termination"),
                        error=end.get("error"),
                        saved=bool(receipts) if end else None,
                        active_finish=receipts.get("submitted"),
                        code=grade.get("code", {}).get("resolved"),
                        delivery=grade.get("delivery", {}).get("resolved"),
                        code_receipt=grade.get("code", {}).get("receipt"),
                        physical_by_role=costs,
                        physical_tokens=sum(c["tokens"] for c in costs.values()),
                        nano_yuan=sum(c["nano_yuan"] for c in costs.values()),
                        logical_tokens=end.get("logical_tokens"),
                        inherited=inherited or None,
                        elapsed_generation_s=end["finished"] - start["time"]
                        if end and start
                        else None,
                        opening=read(folder / "opening.json").get("status"),
                        initial_graph=graph,
                        events=str((ep / "graph-history.jsonl").relative_to(ROOT)),
                        born_members=read(ep / "boundary.json").get("born_members"),
                        decisions=closed_process(ep) if end else None,
                        worker_requests_checked=len(wires),
                        old_notice_matches=sum(hit for _, hit in wires),
                        opportunity=read(ep / "progress.json").get("opportunity"),
                        fork_equivalence=read(folder / "fork-equivalence.json") or None,
                    )
                )
    return dict(
        measured_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        rows=rows,
        paired_contrasts=contrasts(rows, plan["pilot"]),
        budget_yuan=300,
        paid_nano=sum(r[5] for r in money if r[3] == "settled"),
        held_nano=sum(r[5] for r in money if r[3] == "pending"),
        finished=(GEN / "queue-ended.json").is_file(),
    )


def publish(j):
    from proworksim.storage import atomic_write

    lines = [
        "# v301 同题组织生命周期对照",
        "",
        f"北京时间 {j['measured_at']}。主面板 8 道题，每题 4 组，另有事前选定的重复诊断和有条件的同点续跑。",
        "",
        "| 条件 | 主回合已启动／计划 | 已有代码判定 | 代码通过 | 主动正确交付 | token 边界终止 | 主回合实际 token | 实付 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for a in ("K", "O-Init", "O-Dynamic", "O-Full"):
        rs = [r for r in j["rows"] if r["phase"] == "main" and r["arm"] == a]
        lines.append(
            f"| {a} | {sum(r['status'] != 'not_started' for r in rs)}/8 | {sum(type(r['code']) is bool for r in rs)} | {sum(r['code'] is True for r in rs)} | {sum(r['delivery'] is True for r in rs)} | {sum(r['termination'] == 'budget_boundary_without_delivery' for r in rs)} | {sum(r['physical_tokens'] for r in rs):,} | ¥{sum(r['nano_yuan'] for r in rs) / 1e9:.2f} |"
        )
    for phase, label in (("repeat", "重复诊断"), ("pair", "同现场续跑")):
        rs = [r for r in j["rows"] if r["phase"] == phase]
        lines += [
            "",
            f"{label}已启动 {sum(r['status'] != 'not_started' for r in rs)} 条，正常结束 {sum(r['status']=='closed' for r in rs)} 条，技术中断 {sum(r['status']=='technical_unknown' for r in rs)} 条。有确定评分的已保存候选共 {sum(type(r['code']) is bool for r in rs)} 份。",
        ]
    lines += [
        "",
        f"全批实付 ¥{j['paid_nano'] / 1e9:.2f}，在途调用预约 ¥{j['held_nano'] / 1e9:.2f}，现金硬上限 ¥300。",
        "",
        "[逐尝试及成果证据](results.json) · [审计修订、实验条件与统计口径](../../docs/experiments/v301-organization-lifecycle.md)",
    ]
    atomic_write(
        DEST / "results.json", (json.dumps(j, ensure_ascii=False, indent=2) + "\n").encode()
    )
    atomic_write(DEST / "online-results.md", ("\n".join(lines) + "\n").encode())


if __name__ == "__main__":
    while True:
        j = result()
        publish(j)
        if "--watch" not in sys.argv or j["finished"]:
            break
        with (GEN / "queue.lock").open("rb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                break
        time.sleep(60)
