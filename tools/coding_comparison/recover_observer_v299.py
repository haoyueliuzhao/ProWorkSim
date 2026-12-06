"""One independently identified recovery per v299 episode interrupted at the selection observer."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from collections import Counter
from pathlib import Path
from functools import lru_cache
import fcntl
import json
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_experience25_v295 as panel
from prepare_experience25_v295 import ROOT, GEN as BASE, freeze_file, read, digest
from organization_pilot_v294 import save
from score_verified25 import score

MAIN = "osa-original25-online-v299"
V = MAIN + "-observer-r1"
SRC = BASE.parent / MAIN
GEN = BASE.parent / V
DEST = ROOT / "artifacts" / V
PLAN = DEST / "protocol.json"
MAIN_PLAN = ROOT / "artifacts" / MAIN / "protocol.json"
TASK = panel.bind(panel.task, PLAN=PLAN)
invoke = panel.bind(panel.invoke, __file__=__file__, GEN=GEN, CAMPAIGN_ARGS=[])


def fault(task):
    folder = SRC / "OE" / task
    if not (folder / "generation-status.json").is_file():
        return False
    return bool(signature(task))


@lru_cache(maxsize=None)
def signature(task):
    folder = SRC / "OE" / task
    status = read(folder / "generation-status.json")
    if status["status"] != "technical_unknown" or status.get("error") != "KeyError('node')":
        return None
    trace = read(folder / "episode/result.json").get("traceback", "")
    # Source excerpts are resolved lazily by linecache. The frozen worker's last frame
    # and the actual archived receipt identify this exception even after a source edit.
    frame = trace.rsplit('  File "', 1)[-1].splitlines()[0]
    if frame != str(
        ROOT / "src/proworksim/software_osa_events_v264.py"
    ) + '", line 259, in observe' or not trace.rstrip().endswith("KeyError: 'node'"):
        return None
    last = None
    with (folder / "episode/runtime/experience.jsonl").open() as stream:
        for line in stream:
            if '"tool_call"' in line:
                e = json.loads(line)
                if e["kind"] == "tool_call":
                    last = e["payload"]
    if not last or last.get("action") not in {"run_tests", "run_patch_review_tests"}:
        return None
    rec = (last["response"].get("result") or {}).get("versioned_test") or {}
    items = [
        g
        for g in (rec.get("public_failure_summary") or {}).get("groups", [])
        if g["classification"] != "also_on_baseline"
    ]
    if (
        not items
        or items[0].get("record_kind") != "incomplete_selection_receipt"
        or "node" in items[0]
    ):
        return None
    return "original_excerpt" if 'target=primary["node"]' in trace else "updated_excerpt"


def prepare():
    original = read(MAIN_PLAN)
    GEN.mkdir(exist_ok=True, parents=True)
    plan = dict(
        original,
        version=V,
        parent=MAIN,
        repair=digest(ROOT / "src/proworksim/software_osa_events_v264.py"),
        authorization="One new attempt per exact missing-node failure only, same original task, team limits and shared cash ceiling. Preserve all original results. Recovery outcomes reported separately.",
    )
    freeze_file(PLAN, plan)
    return plan


def funding(plan):
    amounts = Counter()
    usage = Counter()
    with sqlite3.connect(f"file:{ROOT / plan['ledger']}?mode=ro", uri=True) as db:
        for t, arm, status, amount in db.execute(
            "select task,arm,status,sum(amount) from calls where status in ('pending','settled') group by task,arm,status"
        ):
            amounts[status] += amount
            for lane in (MAIN, V):
                if arm in {lane + "-OE", lane + "-OE-opening"}:
                    usage[lane, t] += amount
    return plan["cash_ceiling"] - amounts.total(), usage


def coordinate(*, supplement=False):
    p = prepare()
    estimates = p["dispatch"]["estimated_nano"]
    with (
        (GEN / ("supplement.lock" if supplement else "coordinator.lock")).open("a") as lock,
        ThreadPoolExecutor(6 if supplement else 8) as generators,
        ThreadPoolExecutor(2) as scorers,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dispatched = set()
        graded = set()
        excluded = {}
        jobs = {}
        errors = []
        while True:
            original_done = (MAIN_PLAN.parent / "results.json").is_file()
            eligible = [
                t
                for t in p["pilot"]
                if fault(t) and (not supplement or signature(t) == "updated_excerpt")
            ]
            active = {
                t for t in p["pilot"] if not (SRC / "OE" / t / "generation-status.json").is_file()
            }
            recoveries = {t for kind, t in jobs.values() if kind == "worker"}
            other_active = {
                d.name
                for d in (GEN / "OE").glob("*")
                if (d / "started.json").is_file() and not (d / "generation-status.json").is_file()
            } - recoveries
            available, spent = funding(p)
            free = (
                available
                - sum(max(0, estimates[t] - spent[MAIN, t]) for t in active)
                - sum(max(0, estimates[t] - spent[V, t]) for t in recoveries | other_active)
            )
            for t in eligible:
                base = GEN / "OE" / t
                result = base / "generation-status.json"
                if result.is_file():
                    dispatched.add(t)
                    if (
                        read(result)["status"] == "closed"
                        and not (base / "endpoints.json").exists()
                        and t not in graded
                    ):
                        graded.add(t)
                        jobs[scorers.submit(invoke, "score", t)] = ("score", t)
                    continue
                if t in dispatched or t in excluded:
                    continue
                if (base / "started.json").exists():
                    excluded[t] = "prior_start_requires_reconciliation"
                    continue
                if len(recoveries | other_active) >= 8 or (supplement and len(recoveries) >= 6):
                    break
                if free < estimates[t]:
                    if original_done and not jobs:
                        excluded[t] = "estimated_cost_exceeds_remaining_budget"
                    continue
                dispatched.add(t)
                recoveries.add(t)
                free -= estimates[t]
                jobs[generators.submit(invoke, "worker", t)] = ("worker", t)
            save(
                GEN / ("supplement-queue.json" if supplement else "queue.json"),
                dict(
                    eligible=eligible,
                    dispatched=sorted(dispatched),
                    excluded=excluded,
                    errors=errors,
                ),
            )
            if (
                original_done
                and not jobs
                and all(t in dispatched or t in excluded for t in eligible)
            ):
                break
            if jobs:
                done, _ = wait(list(jobs), timeout=15, return_when=FIRST_COMPLETED)
                for f in done:
                    kind, t = jobs.pop(f)
                    try:
                        rc = f.result()
                        if rc:
                            errors.append(dict(task=t, phase=kind, code=rc))
                    except Exception as exc:
                        errors.append(dict(task=t, phase=kind, error=repr(exc)))
            else:
                time.sleep(15)
        if supplement:
            # The original coordinator publishes its own cohort first.
            with (GEN / "coordinator.lock").open("a") as previous:
                fcntl.flock(previous, fcntl.LOCK_EX)
                initial = read(GEN / "queue.json")
                summarize(
                    [t for t in p["pilot"] if fault(t)],
                    {**initial["excluded"], **excluded},
                    initial["errors"] + errors,
                )
        else:
            summarize(eligible, excluded, errors)


def residual():
    """Use the released concurrency cushion only after all incumbent attempts have closed."""
    plan = read(PLAN)
    with (GEN / "supplement.lock").open("a") as extra, (GEN / "coordinator.lock").open("a") as main:
        fcntl.flock(extra, fcntl.LOCK_EX)
        fcntl.flock(main, fcntl.LOCK_EX)
        if (
            not (DEST / "results.json").is_file()
            or not (MAIN_PLAN.parent / "results.json").is_file()
        ):
            raise RuntimeError("Wait for the original results and both recovery queues")
        if (DEST / "residual-admission.json").exists():
            return
        historical = [
            read(ROOT / "artifacts" / tag / "results.json")["rows"]
            for tag in ("osa-original25-experience-v295", "osa-original25-online-v297")
        ]
        lower = {}
        for rows in historical:
            for row in rows:
                if row["status"] == "closed" and row["scored"]:
                    fee = row["usage"]["settled"]["nano_yuan"]
                    lower[row["task"]] = min(lower.get(row["task"], fee), fee)
        decision = []
        for t in plan["pilot"]:
            if not fault(t) or (GEN / "OE" / t / "started.json").exists():
                continue
            free, _ = funding(plan)
            cost = lower[t]
            row = dict(task=t, available_nano=free, lower_observed_task_cost_nano=cost)
            decision.append(row)
            if free < cost:
                row["status"] = "insufficient_cash_for_observed_task_cost"
                continue
            row["generation_exit"] = invoke("worker", t)
            end = GEN / "OE" / t / "generation-status.json"
            if end.is_file() and read(end)["status"] == "closed":
                row["scoring_exit"] = invoke("score", t)
            row["status"] = read(end)["status"] if end.is_file() else "missing_completion"
        save(DEST / "residual-admission.json", decision)


def summarize(eligible, excluded, errors):
    p = read(PLAN)
    first = read(MAIN_PLAN.parent / "results.json")
    left, _ = funding(p)
    admissions = (
        {x["task"]: x for x in read(DEST / "residual-admission.json")}
        if (DEST / "residual-admission.json").exists()
        else {}
    )
    attempts = []
    final = []
    for row in first["rows"]:
        t = row["task"]
        base = GEN / "OE" / t
        endpoints = read(base / "endpoints.json") if (base / "endpoints.json").is_file() else {}
        current = dict(row["current"])
        if t in eligible:
            status = (
                read(base / "generation-status.json")
                if (base / "generation-status.json").exists()
                else {}
            )
            current = {k: endpoints.get(k, {}).get("resolved") for k in current}
            attempts.append(
                dict(
                    task=t,
                    status=status.get(
                        "status", admissions.get(t, {}).get("status", excluded.get(t, "unknown"))
                    ),
                    final_admission=admissions.get(t),
                    opening=read(base / "opening.json")["status"]
                    if (base / "opening.json").is_file()
                    else None,
                    original=row["current"],
                    recovery=current,
                    receipt=str((base / "endpoints.json").relative_to(ROOT)) if endpoints else None,
                )
            )
        selected = (GEN if t in eligible else SRC) / "OE" / t
        selected_status = selected / "generation-status.json"
        final.append(
            dict(
                termination=read(selected_status).get("termination")
                if selected_status.is_file()
                else None,
                task=t,
                source="independent_recovery" if t in eligible else "first_attempt",
                current=current,
                prior=row["historical"],
            )
        )
    totals = {}
    with sqlite3.connect(f"file:{ROOT / p['ledger']}?mode=ro", uri=True) as db:
        for status, cnt, tok, cost in db.execute(
            "select status,count(*),sum(tokens),sum(amount) from calls where arm in (?,?) group by status",
            (V + "-OE", V + "-OE-opening"),
        ):
            totals[status] = dict(calls=cnt, tokens=tok, nano_yuan=cost)
    save(
        DEST / "results.json",
        dict(
            first=str((MAIN_PLAN.parent / "results.json").relative_to(ROOT)),
            attempts=attempts,
            final=final,
            recovery_usage=totals,
            remaining_nano=left,
            errors=errors,
        ),
    )
    counts = {k: Counter(r["current"][k] for r in final) for k in ("code", "delivery")}
    paid = first["physical"].get("nano_yuan", 0) + totals.get("settled", {}).get("nano_yuan", 0)
    tok = first["physical"].get("tokens", 0) + totals.get("settled", {}).get("tokens", 0)
    lines = [
        "# v299 观察器异常恢复与 25 题最终覆盖",
        "",
        "首轮使用相同题单。仅对测试选择回执导致观察器 KeyError 的中断题，使用修订版各独立运行一次。下列覆盖表每题只取一个结果，首轮确定的失败均保留。",
        "",
        "| 指标 | v297 | 本轮首轮已确认通过 | 恢复后已确认通过 | 恢复后已确认失败 | 未定 | 25 题可能范围 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key, title in (("code", "官方代码"), ("delivery", "正确交付")):
        n = counts[key]
        lines.append(
            f"| {title} | {sum(r['prior'][key] is True for r in final)}/25 | {first['endpoints'][key]['counts'].get('passed', 0)} | {n[True]} | {n[False]} | {n[None]} | {n[True] / 25:.0%}–{(n[True] + n[None]) / 25:.0%} |"
        )
    comparable = [r for r in final if all(type(v) is bool for v in r["current"].values())]
    gaps = [r for r in comparable if r["current"] == dict(code=True, delivery=False)]
    started = min(read(f)["time"] for f in SRC.glob("OE/*/started.json"))
    ended = max(
        max(read(f)["finished"] for f in folder.glob("OE/*/generation-status.json"))
        for folder in (SRC, GEN)
    )
    scored = max(
        f.stat().st_mtime for folder in (SRC, GEN) for f in folder.glob("OE/*/endpoints.json")
    )
    lines += [
        "",
        f"首轮峰值 25 题同时生成，上轮为 6 题。自本轮首次启动至最后一次运行或评分结束约 {(max(ended, scored) - started) / 60:.1f} 分钟，包含中断和独立恢复。首轮 25 题共 36 份开局答复，全部参数完整，14 题初稿通过、8 题修订后通过、3 题回退；上轮回退 10 题。",
        "",
        f"在两轮均有确定结果的 {len(comparable)} 题上，代码通过从 {sum(r['prior']['code'] for r in comparable)} 题变为 {sum(r['current']['code'] for r in comparable)} 题，正确交付从 {sum(r['prior']['delivery'] for r in comparable)} 题变为 {sum(r['current']['delivery'] for r in comparable)} 题。本轮其中 {len(gaps)} 题代码正确却未正确交付，{sum(r['termination'] == 'budget_boundary_without_delivery' for r in gaps)} 题终止记录为到达单题 token 边界仍未提交。",
        "",
        "Requests-2317 的测试回执 29 暴露了观察器错误：回执只有原测试选择与报告编号，旧观察器仍读取具名用例字段。独立恢复使用同一冻结输入，修订只涉及对这类回执的观察。",
    ]
    lines += [
        "",
        f"首轮与恢复合计 {tok:,} token、¥{paid / 1e9:.2f}，账本可用余额 ¥{left / 1e9:.2f}。恢复本身实付 ¥{totals.get('settled', {}).get('nano_yuan', 0) / 1e9:.2f}。",
        "",
        "| 独立恢复任务 | 状态 | 代码 | 交付 |",
        "|---|---|---|---|",
    ]
    labels = {True: "通过", False: "失败", None: "未定"}
    for a in attempts:
        lines.append(
            f"| {a['task']} | {a['status']} | {labels[a['recovery']['code']]} | {labels[a['recovery']['delivery']]} |"
        )
    for a in attempts:
        if a["status"] == "technical_unknown":
            log = GEN / "OE" / a["task"] / "episode/runtime/experience.jsonl"
            if log.is_file():
                with log.open() as f:
                    if any(
                        '"Batch cash ceiling"' in line and '"model_attempt"' in line for line in f
                    ):
                        lines.append(
                            f"\n{a['task']} 的恢复回合在下一次 API 调用预约时触发累计现金上限，未取得正常终态。"
                        )
        gate = a.get("final_admission") or {}
        if a["status"] == "insufficient_cash_for_observed_task_cost":
            lines.append(
                f"\n{a['task']} 保留为未定。准入时可用 ¥{gate['available_nano'] / 1e9:.2f}，这道题前两轮中较低的完整运行费用为 ¥{gate['lower_observed_task_cost_nano'] / 1e9:.2f}。"
            )
    lines += [
        "",
        "[首轮逐题结果](v299-original25-online.md) · [恢复回执和逐题数据](../../artifacts/osa-original25-online-v299-observer-r1/results.json)",
    ]
    (ROOT / "docs/experiments/v299-observer-recovery.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "residual":
        residual()
    elif cmd == "reconcile":
        # Only close after both independent coordinators have released their producer locks.
        with (
            (GEN / "supplement.lock").open("a") as extra,
            (GEN / "coordinator.lock").open("a") as primary,
        ):
            fcntl.flock(extra, fcntl.LOCK_EX)
            fcntl.flock(primary, fcntl.LOCK_EX)
            if (
                not (DEST / "results.json").is_file()
                or not (MAIN_PLAN.parent / "results.json").is_file()
            ):
                raise RuntimeError("Missing closed results; preserve pending state")
            counts = panel.bind(
                panel.snapshot,
                V=MAIN,
                PLAN=MAIN_PLAN,
                GEN=SRC,
                OLD=ROOT / "artifacts/osa-original25-online-v297",
            )()
            save(MAIN_PLAN.parent / "results.json", counts)
            originals = read(GEN / "queue.json")
            rest = read(GEN / "supplement-queue.json")
            summarize(
                [t for t in read(PLAN)["pilot"] if fault(t)],
                {**originals["excluded"], **rest["excluded"]},
                originals["errors"] + rest["errors"],
            )
            import report_online_v297 as report

            name = ROOT / "docs/experiments/v299-original25-online.md"
            panel.bind(
                report.report,
                DEST=MAIN_PLAN.parent,
                GEN=SRC,
                PRIOR=ROOT / "artifacts/osa-original25-online-v297",
                REPORT=name,
            )()
            print("reconciled primary and independent attempts")
    elif cmd in ("go", "supplement"):
        coordinate(supplement=cmd == "supplement")
    elif cmd == "prepare":
        prepare()
    else:
        t = args[0]
        if not fault(t):
            raise ValueError("Outside the authorized observer incidents")
        if cmd == "worker":
            if digest(ROOT / "src/proworksim/software_osa_events_v264.py") != read(PLAN)["repair"]:
                raise ValueError("Observer changed")
            panel.bind(panel.worker, GEN=GEN, V=V, PLAN=PLAN, task=TASK)(t)
        elif cmd == "score":
            panel.bind(panel.grade, GEN=GEN, V=V, invoke=invoke)(t)
        elif cmd in ("official", "official-r2"):
            method = args[1]
            retry = cmd == "official-r2"
            if retry and t != "pylint-dev__pylint-4970":
                raise ValueError("Outside Pylint scoring control")
            rev = V + "-bounded-r2" if retry else V
            if not (
                ROOT / "runs/coding-baselines-25-20261130/scores" / rev / method / t / "score.json"
            ).is_file():
                score(t, method, rev, V, bounded_pylint_retry=retry, frozen_panel=PLAN)
        else:
            raise ValueError(cmd)
