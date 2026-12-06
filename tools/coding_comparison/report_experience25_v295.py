"""Emit auditable historical paired changes for the registered single-arm experiment."""

from pathlib import Path
import sys
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience25_v295 import ROOT, DEST, GEN, PLAN, read
from run_experience25_v295 import save, snapshot

REPORT = ROOT / "docs/experiments/organization-experience-original25-v295.md"


def percent(n):
    return f"{n / 25:.0%}"


def label(v):
    if v is None:
        return "待定"
    return "通过" if v else "失败"


def report():
    s = snapshot()
    p = read(PLAN)
    ranks = Counter()
    dispositions = Counter()
    card_decisions = Counter()
    shown = 0
    with_card = 0
    detail = []
    for r in s["rows"]:
        root = GEN / "OE" / r["task"]
        opening = root / "opening.json"
        if opening.exists():
            rec = read(opening)
            ranks[rec["status"]] += 1
            shown += len(rec.get("shown", []))
            with_card += bool(rec.get("shown"))
        exp = root / "experience.jsonl"
        if exp.exists():
            import json

            decisions = {
                v["key"]: v
                for file in root.glob("episode/decisions/*/decision.json")
                if (v := read(file)).get("key")
            }
            for line in exp.read_text().splitlines():
                e = json.loads(line)
                key = "change_proposal" if e["choice"] not in ("KEEP", "ABSTAIN") else e["choice"]
                dispositions[key] += 1
                matched = decisions.get(e["key"])
                if not matched:
                    card_decisions["awaiting_receipt"] += 1
                    continue
                card_decisions["linked_decisions"] += 1
                if e.get("shown"):
                    card_decisions["card_present"] += 1
                    if (
                        e["shown"][0].get("choice") == e["choice"]
                        and matched.get("disposition_source") == "model"
                    ):
                        if matched.get("status") in ("KEEP", "CHANGE"):
                            card_decisions[matched["status"]] += 1
        detail.append(dict(r, opening=read(opening)["status"] if opening.exists() else None))
    summary = dict(
        **s,
        opening_counts=ranks,
        opening_cards=shown,
        openings_with_cards=with_card,
        dynamic_proposals=dispositions,
        dynamic_card_alignment=card_decisions,
    )
    summary["interpretation"] = (
        "One new experienced-policy run per original task; historical paired difference is descriptive."
    )
    save(DEST / "comparison.json", summary)
    now = datetime.fromtimestamp(s["measured_at"], ZoneInfo("Asia/Shanghai")).strftime(
        "%Y-%m-%d %H:%M"
    )
    c = s["physical"]
    nclosed = s["statuses"].get("closed", 0)
    lines = [
        "# 原 25 题的经验增强 OSA 单组复测",
        "",
        f"数据截至 {now}（北京时间）。原 25 道 SWE-bench Verified 任务、12 个仓库，每题一次，从原仓库初态运行。本批仅设置经验增强组。共有 {nclosed} 个正常闭合回合，{s['scored']} 个回合取得评分汇总回执。",
        "",
        "## 主要结果",
        "",
        "| 终点 | 历史 v265 | 本批确认通过 | 本批确认失败 | 待定或尚未运行 | 本批完整面板可能范围 | 失败转通过／通过转失败 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k, n in [("code", "官方代码"), ("delivery", "正确交付")]:
        e = s["endpoints"][k]
        counts = e["counts"]
        lo, hi = e["range"]
        lines.append(
            f"| {n} | {e['historical_passed']}/25（{percent(e['historical_passed'])}） | {counts.get('passed', 0)} | {counts.get('failed', 0)} | {counts.get('unresolved_or_pending', 0)} | {lo:.0%}–{hi:.0%} | {counts.get('gain', 0)}／{counts.get('loss', 0)} |"
        )
    if (GEN / "coordinator.lock").exists() and (DEST / "results.json").is_file():
        lines.extend(["", "**结案判断**", ""])
        for key, title in (("code", "官方代码"), ("delivery", "正确交付")):
            ep = s["endpoints"][key]
            base = ep["historical_passed"]
            yes = ep["counts"].get("passed", 0)
            unknown = ep["counts"].get("unresolved_or_pending", 0)
            if unknown:
                direction = (
                    "即使全部未定都失败，仍高于历史值"
                    if yes > base
                    else "即使全部未定都通过，仍低于历史值"
                    if yes + unknown < base
                    else "现有边界不足以确认严格升降"
                )
                lines.append(f"- {title}确认通过 {yes} 题，另有 {unknown} 题未定，{direction}。")
            else:
                delta = yes - base
                direction = (
                    "持平"
                    if delta == 0
                    else f"{'高' if delta > 0 else '低'} {abs(delta)} 题（{abs(delta) * 4} 个百分点）"
                )
                lines.append(f"- {title}通过 {yes}/25，历史为 {base}/25，相对历史{direction}。")
    lines += [
        "",
        "分母固定为 25。技术中断、未取得可信评分、预算未准入和仍在运行的任务保留原题身份。正确交付要求末次合法提交通过官方评分；最终代码另按终止时的锁定工作树评分。相同树、相同补丁复用同一官方判定。",
        "",
        "## 实验条件与解释",
        "",
        "沿用 v294 的 DeepSeek Flash 非思考模式、原生受管双人起步、允许第三成员和动态组织调整的接口。每题共用 500 万输入加输出 token，包括开局 OSA、后续组织决策及 Worker。经验库采用 v291 的 80 个有来源案例，开局和中途均只向 OSA 提供排名第一的合格卡，可返回空；检索排除目标题所在仓库。固定首张是本批的呈现选择，历史回放中第二张未增加确认命中。批内冻结经验库，开局草案和修订均未通过校验时按原有机制回退并照计费用。",
        "",
        "历史参照采用 v265 同 25 题一次预定运行的原判。历次挑失败题重测再合并的分数不参与主表。模型生成有波动，且新旧执行接口和开局规划也有差异；本次只能判断历史同题观测值升降，不能分离经验本身的因果效应。该面板有开发复用历史，结果不可外推到整个 Verified。",
        "",
        f"本批沿用旧账本余额 ¥{p['inherited_available_nano'] / 1e9:.2f}，不扩额。实际已支出 ¥{c.get('nano_yuan', 0) / 1e9:.2f}，已结算 {c.get('tokens', 0):,} token，{c.get('calls', 0)} 次调用。账本扣除在途预约后可用 ¥{s['available_nano'] / 1e9:.2f}。生成最多六路，评分最多两路，预算收紧时减少新启回合。",
        "",
        f"已记录的初始组织图中，模型合法输出 {ranks['model_valid']} 次，控制器回退 {ranks['controller_fallback']} 次。{with_card} 次开局实际展示经验；展示不等于采纳。",
        "",
        f"中途组织决策中，已有 {card_decisions['linked_decisions']} 个能关联执行回执，{card_decisions['card_present']} 个实际呈现了首张经验。模型选择与卡片相同且获执行的决定中，维持分工 {card_decisions['KEEP']} 次，改变分工 {card_decisions['CHANGE']} 次。选择一致能说明建议与最终行动相符，不能证明模型因这张卡才做出该选择。",
        "",
        "## 逐题记录",
        "",
        "| 任务 | 运行状态 | 历史代码 → 本轮 | 历史交付 → 本轮 | 实耗 token | 费用（元） |",
        "|---|---|---|---|---:|---:|",
    ]
    for r in detail:
        old = r["historical"]
        new = r["current"]
        u = r["usage"].get("settled", {})
        state = {
            "started": "运行中",
            "closed": "已闭合",
            "technical_unknown": "技术中断",
            "not_started": "未启动",
            "cash_not_started": "现金未准入",
        }.get(r["status"], r["status"])
        lines.append(
            f"| {r['task']} | {state} | {label(old['code'])} → {label(new['code'])} | {label(old['delivery'])} → {label(new['delivery'])} | {u.get('tokens', 0):,} | {u.get('nano_yuan', 0) / 1e9:.2f} |"
        )
    lines += [
        "",
        "[冻结题单与来源摘要](../../artifacts/osa-original25-experience-v295/protocol.json) · [逐题状态与评分回执](../../artifacts/osa-original25-experience-v295/comparison.json) · [历史正式结果](../../artifacts/osa-full25-v265/results.json)",
        "",
    ]
    tmp = REPORT.with_suffix(".md.tmp")
    tmp.write_text("\n".join(lines))
    tmp.replace(REPORT)


def finish():
    import fcntl
    import subprocess

    # The collector holds this lock until generation and asynchronous grading both finish.
    with (GEN / "coordinator.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        if not (DEST / "results.json").is_file():
            raise RuntimeError("Collector stopped without a final result; preserve pending state")
        report()
    files = [
        str(p.relative_to(ROOT))
        for p in (
            DEST / "comparison.json",
            DEST / "results.json",
            DEST / "queue-exceptions.json",
            REPORT,
        )
    ]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    if (
        git("branch", "--show-current") != "main"
        or git("remote", "get-url", "origin") != "https://github.com/haoyueliuzhao/ProWorkSim.git"
    ):
        raise RuntimeError("Completion report saved; publication target changed")
    git("add", "--", *files)
    if git("diff", "--cached", "--name-only", "--", *files):
        git(
            "commit",
            "--only",
            "-m",
            "Publish final single-arm original 25 task outcomes and historical paired changes",
            "--",
            *files,
        )
    git("push", "origin", "main")


if __name__ == "__main__":
    if sys.argv[1:] == ["finish"]:
        finish()
    elif sys.argv[1:] == ["monitor"]:
        import fcntl
        import time

        with (GEN / "coordinator.lock").open("a") as guard:
            while True:
                try:
                    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    report()
                    time.sleep(60)
                else:
                    report()
                    break
    else:
        report()
