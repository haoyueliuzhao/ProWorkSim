"""Online accounting and same-task comparison for the revised experience policy."""

from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_experience25_v295 import bind, read, save, ROOT
from report_experience25_v295 import finish as publish
from prepare_experience25_v295 import DEST as PRIOR, GEN as PRIOR_GEN

DEST = ROOT / "artifacts/osa-original25-online-v297"
GEN = PRIOR_GEN.parent / DEST.name
REPORT = ROOT / "docs/experiments/v297-original25-online.md"


def report():
    current = DEST.name.rsplit("-", 1)[-1]
    baseline = PRIOR.name.rsplit("-", 1)[-1]
    revised = current == "v299"
    ended = (DEST / "results.json").exists()
    s = read(DEST / "results.json" if ended else GEN / "live-summary.json")
    p = read(DEST / "protocol.json")
    original = read(PRIOR / "results.json")
    phases, decisions = Counter(), Counter()
    detail = []
    intervals = []
    arguments = Counter()
    for row in s["rows"]:
        root = GEN / "OE" / row["task"]
        rec = read(root / "opening.json") if (root / "opening.json").exists() else {}
        raw = rec.get("raw", {})
        opening = None
        if rec:
            opening = (
                "回退"
                if rec["status"] == "controller_fallback"
                else "初稿通过"
                if raw["phases"] == ["draft"]
                else "修订通过"
            )
            for attempt in raw.get("attempts", []):
                arguments["attempts"] += 1
                arguments["complete"] += bool(attempt.get("complete_arguments"))
                arguments["compiled"] += bool(attempt.get("compiled"))
            phases[opening] += 1
            phases["开局展示经验"] += bool(rec["shown"])
        trace = root / "experience.jsonl"
        if trace.is_file():
            receipts = {
                r["key"]: r
                for f in root.glob("episode/decisions/*/decision.json")
                if (r := read(f)).get("key")
            }
            for line in trace.read_text().splitlines():
                event = json.loads(line)
                if not (receipt := receipts.get(event["key"])):
                    continue
                decisions["有回执"] += 1
                if receipt["status"] == "CHANGE":
                    decisions["组织已调整"] += 1
                if event["shown"]:
                    decisions["展示经验"] += 1
                    if (
                        event["shown"][0]["choice"] == event["choice"]
                        and receipt.get("disposition_source") == "model"
                        and receipt["status"] == "CHANGE"
                    ):
                        decisions["按卡片调整"] += 1
        status = root / "generation-status.json"
        generation = read(status) if status.is_file() else {}
        termination = generation.get("termination")
        if (root / "started.json").exists():
            start = read(root / "started.json")["time"]
            if start <= s["measured_at"]:
                intervals.append((start, 1))
                stop = generation.get("finished")
                if stop and stop <= s["measured_at"]:
                    intervals.append((stop, -1))
        detail.append(
            dict(
                **row,
                opening=opening,
                opening_reason=raw.get("reason"),
                termination=termination,
                **(
                    {"submission_attempts": generation["submission_attempts"]}
                    if "submission_attempts" in generation
                    else {}
                ),
            )
        )
    concurrency = peak = 0
    for _, change in sorted(intervals):
        concurrency += change
        peak = max(peak, concurrency)
    summary = dict(
        **s,
        opening=phases,
        decisions=decisions,
        task_detail=detail,
        opening_arguments=arguments,
        peak_active_generation=peak,
    )
    recorded = [
        r["submission_attempts"]
        for r in detail
        if r.get("submission_attempts", {}).get("available")
    ]
    if recorded:
        counts = Counter()
        for item in recorded:
            counts.update(item["counts"])
        summary["submission_stages"] = dict(
            episodes=len(recorded),
            intent=sum(
                a.get("intent_recorded", True) for item in recorded for a in item["attempts"]
            ),
            outcomes=counts,
        )
    save(DEST / "comparison.json", summary)
    stamp = datetime.fromtimestamp(s["measured_at"], ZoneInfo("Asia/Shanghai")).strftime(
        "%m-%d %H:%M"
    )
    text = [
        f"# {current} 修订版 OSA 在原 25 题上的在线重测",
        "",
        f"北京时间 {stamp}。{'调度及评分队列已结束' if ended else '本批正在运行'}，已取得 {s['scored']}/25 份评分汇总回执。",
        "",
        "本批复用相同的 SWE-bench Verified 题单及原始仓库版本，每题从头运行一次。使用 DeepSeek Flash 非思考模式，起步两名成员，可按需增至三名。每队的 500 万输入加输出 token 由开局、OSA 和成员共享。每个决策最多展示一张其他仓库的经验卡。模型可选择保持或调整分工，也可在没有卡片时自主决策。",
        "",
        "本批使用 v298 开局执行合同、按阶段交接、字段级修订反馈、签署窗口和同版本收尾提示。生成并发上限 25、评分 4 路，优先启动上轮耗时长的题。相同题目的独立运行与 v297 作历史比较。"
        if revised
        else "与 v295 相比，本批启用共享需求引用和独立主责、开局修订反馈、按证据推荐经验、按实际合入回执统计成果，以及当前版本具名检查提示。整套配置一同改变，采用上次同题成绩作历史参照；这项比较无法单独估计经验卡的因果收益。",
        "",
        f"| 指标 | {baseline} | 本批已确认通过 | 已确认失败 | 未定或未运行 | 失败转通过／通过转失败 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, title in (("code", "官方代码"), ("delivery", "正确交付")):
        e = s["endpoints"][key]
        n = e["counts"]
        count = n.get("passed", 0)
        confirmed = f"{count}/25（{count / 25:.0%}）" if e["rate"] is not None else str(count)
        text.append(
            f"| {title} | {e['historical_passed']}/25 | {confirmed} | {n.get('failed', 0)} | {n.get('unresolved_or_pending', 0)} | {n.get('gain', 0)}／{n.get('loss', 0)} |"
        )
    m = s["physical"]
    old = original["physical"]
    old_open = (
        read(PRIOR / "comparison.json").get("opening", {})
        if revised
        else {"初稿通过": 3, "修订通过": 5, "回退": 17}
    )
    text += [
        "",
        "## 开局、经验和费用",
        "",
        f"本批初稿通过 {phases['初稿通过']} 题，修订后通过 {phases['修订通过']} 题，回退 {phases['回退']} 题。上轮对应为 {old_open.get('初稿通过', 0)}、{old_open.get('修订通过', 0)}、{old_open.get('回退', 0)} 题。开局展示经验 {phases['开局展示经验']} 题。",
        "",
        f"本批有执行回执的中途策略决策 {decisions['有回执']} 次，其中展示经验 {decisions['展示经验']} 次；实际调整组织 {decisions['组织已调整']} 次，其中 {decisions['按卡片调整']} 次与卡片建议一致。建议与行动一致仍不足以证明卡片促成了该行动。",
        "",
        f"本批可用 ¥{p['starting_available_nano'] / 1e9:.2f}，已结算 ¥{m.get('nano_yuan', 0) / 1e9:.2f}，实际 {m.get('tokens', 0):,} token，{m.get('calls', 0)} 次调用。上轮 25 题共 ¥{old['nano_yuan'] / 1e9:.2f}、{old['tokens']:,} token。",
    ]
    if revised:
        text.extend(
            [
                "",
                f"开局共 {arguments['attempts']} 份答复，其中 {arguments['complete']} 份参数完整，{arguments['compiled']} 份通过编译。同时处在生成阶段的题目最高为 {peak} 道；该数含准备工作、公开测试和模型调用。",
            ]
        )
    if recorded:
        text += [
            "",
            f"在有提交轨迹的 {len(recorded)} 题中，模型表达提交意图 {summary['submission_stages']['intent']} 次，格式拒绝 {counts['format_rejected']} 次、执行器拒绝 {counts['executor_rejected']} 次、取得正式提交回执 {counts['accepted']} 次。",
        ]
    if len(detail) == 25 and all(x["status"] == "closed" for x in detail) and not m.get("pending"):
        text += [
            "",
            f"25 个正常闭合回合平均每题 {m.get('tokens', 0) / 25:,.0f} token，¥{m.get('nano_yuan', 0) / 25e9:.2f}。",
        ]
    if ended and s["scored"] == 25:
        gap = [r for r in detail if r["current"] == {"code": True, "delivery": False}]
        stopped = sum(r["termination"] == "budget_boundary_without_delivery" for r in gap)
        previous_gap = sum(r["historical"] == {"code": True, "delivery": False} for r in detail)
        dependencies = sum(
            r["opening_reason"] == "Blocking dependencies require confirmed public evidence"
            for r in detail
        )
        losses = [
            r["task"]
            for r in detail
            if r["historical"]["delivery"] and r["current"]["delivery"] is False
        ]
        text += [
            "",
            "## 交付差距",
            "",
            f"上轮有 {previous_gap} 题最终代码正确却没有正确交付，本轮为 {len(gap)} 题。其中 {stopped} 题记录为到达单题 token 边界时仍未交付。上轮交付通过、本轮未通过的任务为 {'、'.join(losses)}。",
            "",
            "本次多项合同修订一同启用；单次同题历史对照无法分离各项修订的效果。"
            if revised
            else f"开局回退下降，但剩余 {phases['回退']} 次回退中有 {dependencies} 次来自模型提出了缺少公开证据的强制前置依赖。预算边界解释了回合在哪里停止；仅凭这一次独立生成，还不能判断增加预算能挽回多少交付。",
        ]
    text += [
        "",
        "## 同题结果",
        "",
        f"| 任务 | 开局 | 代码 {baseline} → {current} | 交付 {baseline} → {current} | 已结算 token | 元 |",
        "|---|---|---|---|---:|---:|",
    ]
    labels = {True: "通过", False: "失败", None: "未定"}
    for x in detail:
        outcomes = [
            f"{labels[x['historical'][k]]} → {labels[x['current'][k]]}"
            for k in ("code", "delivery")
        ]
        u = x["usage"].get("settled", {})
        text.append(
            f"| {x['task']} | {x['opening'] or x['status']} | {' | '.join(outcomes)} | {u.get('tokens', 0):,} | {u.get('nano_yuan', 0) / 1e9:.2f} |"
        )
    text += [
        "",
        f"[运行协议](../../artifacts/{DEST.name}/protocol.json) · [逐题证据与费用](../../artifacts/{DEST.name}/comparison.json) · [上一轮正式结果]({'v297-original25-online.md' if revised else 'organization-experience-original25-v295.md'})",
    ]
    REPORT.write_text("\n".join(text) + "\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--v299"]:
        args = args[1:]
        PRIOR = DEST
        DEST = ROOT / "artifacts/osa-original25-online-v299"
        GEN = GEN.parent / DEST.name
        REPORT = ROOT / "docs/experiments/v299-original25-online.md"
    if args == ["finish"]:
        bind(publish, ROOT=ROOT, DEST=DEST, GEN=GEN, REPORT=REPORT, report=report)()
    else:
        report()
