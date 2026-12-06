"""Join generation, finish, scoring and metering by the original registered attempt."""

import fcntl
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import sys
import time
from tempfile import NamedTemporaryFile
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
NAME = "osa-common-workflow-v300"
DEST = ROOT / "artifacts" / NAME
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / NAME


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


@lru_cache(maxsize=24)
def trajectory(folder, locked):
    ep = folder / "episode"
    decisions = [read(p) for p in (ep / "decisions").glob("*/decision.json")]
    exposures = folder / "experience.jsonl"
    if exposures.exists():
        experiences = [json.loads(line) for line in exposures.read_text().splitlines()]
    else:
        experiences = []
    detail = dict(
        opening=read(folder / "opening.json").get("status"),
        opening_cards=[c["id"] for c in read(folder / "opening.json").get("shown", [])],
        changes=[
            dict(
                opportunity=d.get("opportunity"),
                before=d.get("version_before"),
                after=d.get("version_after"),
            )
            for d in decisions
            if d.get("status") == "CHANGE"
        ],
        response_cards_shown=sum(bool(e.get("shown")) for e in experiences),
    )
    if not locked:
        return detail
    log = ep / "runtime/experience.jsonl"
    step = 0
    last_change = None
    end = None
    after = 0
    # Only signer actions that actually changed the selected source object count.
    # The source delta is derived from native success receipts; budget-only stops have no finish interval.
    ref = None
    with log.open() as stream:
        for line in stream:
            kind = line[:140]
            if not any(
                tag in kind
                for tag in (
                    '"tool_call"',
                    '"model_response"',
                    '"organization_work_opportunity_v049"',
                )
            ):
                continue
            event = json.loads(line)
            v = event["payload"]
            if event["kind"] == "organization_work_opportunity_v049":
                step = v["opportunity_ordinal"]
            elif event["kind"] == "model_response":
                after += (v.get("usage") or {}).get("total_tokens", 0)
            elif (
                event["kind"] == "tool_call"
                and event.get("worker_id") == "member_001"
                and v["response"].get("ok")
            ):
                res = v["response"].get("result") or {}
                if (
                    v["action"]
                    in {
                        "write_file",
                        "replace_file",
                        "create_file",
                        "delete_file",
                        "rename_file",
                        "integrate_patch",
                        "apply_patch",
                    }
                    and res.get("source_reference")
                    and res["source_reference"] != ref
                ):
                    ref = res["source_reference"]
                    last_change = step
                    after = 0
                if v["action"] == "submit_integration" and res.get("submitted"):
                    end = step
    lock = read(ep / "closure/terminal-code/lock.json")
    detail["final_reference_seen_in_edit_receipt"] = bool(
        ref and ref == lock.get("source_reference")
    )
    if (
        end is not None
        and last_change is not None
        and detail["final_reference_seen_in_edit_receipt"]
    ):
        detail["edit_to_explicit_finish"] = dict(
            opportunities=end - last_change,
            worker_reported_tokens=after,
            osa_tokens=sum(
                d.get("tokens", 0)
                for d in decisions
                if last_change <= d.get("opportunity", -1) < end
            ),
            final_edit_opportunity=last_change,
            finish_opportunity=end,
        )
    return detail


def make_report():
    protocol = read(DEST / "protocol.json")
    regrade = read(DEST / "pylint-rescore.json")
    amendment = read(DEST / "final-triple-admission.json")
    with sqlite3.connect(f"file:{GEN / 'cash.sqlite'}?mode=ro", uri=True) as db:
        account = list(
            db.execute(
                "select task,arm,status,count(*),sum(tokens),sum(amount) from calls group by 1,2,3"
            )
        )
    rows = []
    for task in protocol["pilot"]:
        for arm in protocol["arms"]:
            folder = GEN / arm / task
            end = read(folder / "generation-status.json")
            ep = folder / "episode"
            progress = read(ep / "progress.json")
            grade = read(folder / "endpoints.json")
            if task == regrade.get("task"):
                updated = regrade["candidates"][arm]
                original = grade["code"]
                if (updated["patch"], updated["tree"], updated["original"]) != (
                    original["patch"],
                    original["tree"],
                    original["resolved"],
                ):
                    raise ValueError("Supplementary score has a different candidate")
                grade["code"] = {
                    **original,
                    "resolved": updated["resolved"],
                    "receipt": updated["receipt"],
                }
            lock = read(ep / "closure/lock.json")
            meter = [
                r
                for r in account
                if r[0] == task
                and r[1] in (NAME + "-" + arm, NAME + "-" + arm + "-opening")
                and r[2] == "settled"
            ]
            active = lock.get("submitted")
            if active is True and lock.get("same_tree") is not True:
                raise ValueError("Active finish and locked terminal tree diverged")
            rows.append(
                dict(
                    task=task,
                    arm=arm,
                    status=end.get(
                        "status", "running" if (folder / "started.json").exists() else "not_started"
                    ),
                    termination=end.get("termination"),
                    technical_detail=end.get("error"),
                    terminal_saved=True if lock else False if end else None,
                    active_finish=active,
                    code=grade.get("code", {}).get("resolved"),
                    correct_delivery=grade.get("delivery", {}).get("resolved"),
                    calls=sum(r[3] for r in meter),
                    physical_tokens=sum(r[4] for r in meter),
                    physical_nano=sum(r[5] for r in meter),
                    logical_tokens=end.get("logical_tokens"),
                    actions=progress.get("opportunity"),
                    receipts=str(folder.relative_to(ROOT)),
                    code_score_receipt=grade.get("code", {}).get("receipt"),
                    process=trajectory(folder, bool(lock)) if end else None,
                )
            )
    return dict(
        rows=rows,
        spent_nano=sum(r[5] for r in account if r[2] == "settled"),
        pending_nano=sum(r[5] for r in account if r[2] == "pending"),
        budget_nano=amendment.get("cash_ceiling", protocol["cash_ceiling"]),
        admission_stop=None if amendment else read(GEN / "stop.json"),
        final_triple_admission=amendment or None,
        coordinator_finished=(
            GEN / ("final-triple-ended.json" if amendment else "queue-ended.json")
        ).exists(),
    )


def put(path, content):
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
        f.write(content)
    Path(f.name).replace(path)


def publish(result):
    result["measured_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    put(DEST / "results.json", json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    lines = [
        "# v300 三组真实运行记录",
        "",
        f"北京时间 {result['measured_at']}。预定 4 题，每题 3 组。",
        "",
        "| 条件 | 已启动／计划 | 有代码判定 | 官方代码通过 | 已主动提交 | 主动正确交付 | 总 token | 实付 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in ("K", "O0", "OE"):
        group = [r for r in result["rows"] if r["arm"] == arm]
        yes = lambda key: sum(r[key] is True for r in group)
        lines.append(
            f"| {arm} | {sum(r['status'] != 'not_started' for r in group)}/4 | {sum(type(r['code']) is bool for r in group)} | {yes('code')} | {yes('active_finish')} | {yes('correct_delivery')} | {sum(r['physical_tokens'] for r in group):,} | ¥{sum(r['physical_nano'] for r in group) / 1e9:.2f} |"
        )
    lines.extend(
        [
            "",
            "| 任务 | 条件 | 运行状态 | 终态已保存 | 主动完成 | 官方代码 | 主动正确交付 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    label = {True: "是", False: "否", None: "—"}
    statuses = {
        "closed": "已结束",
        "running": "运行中",
        "not_started": "未启动",
        "technical_unknown": "技术异常",
    }
    for r in result["rows"]:
        lines.append(
            f"| {r['task']} | {r['arm']} | {statuses.get(r['status'], r['status'])} | {label[r['terminal_saved']]} | {label[r['active_finish']]} | {label[r['code']]} | {label[r['correct_delivery']]} |"
        )
    lines.extend(
        [
            "",
            f"累计已结算 ¥{result['spent_nano'] / 1e9:.2f}，待结算预约 ¥{result['pending_nano'] / 1e9:.2f}，本批上限 ¥{result['budget_nano'] / 1e9:.2f}。破折号表示尚无该项结论。",
        ]
    )
    stop = result["admission_stop"]
    if stop:
        lines.append(
            f"调度在 {stop['task']} 前停止准入，可用 ¥{stop['available_nano'] / 1e9:.2f}，下一整题三组需要预约 ¥120。"
        )
    lines.extend(
        [
            "",
            "[条件、选题和工程验证](../../docs/experiments/v300-common-workflow-and-pilot.md) · [逐题用量、终止原因及轨迹索引](results.json)",
        ]
    )
    put(DEST / "online-results.md", "\n".join(lines) + "\n")


if __name__ == "__main__":
    while True:
        result = make_report()
        publish(result)
        print(
            "Closed:",
            sum(r["status"] == "closed" for r in result["rows"]),
            "graded:",
            sum(type(r["code"]) is bool for r in result["rows"]),
            "CNY",
            result["spent_nano"] / 1e9,
            flush=True,
        )
        if "--watch" not in sys.argv or result["coordinator_finished"]:
            break
        with (GEN / "queue.lock").open("rb") as guard:
            try:
                fcntl.flock(guard, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                break
        time.sleep(60)
