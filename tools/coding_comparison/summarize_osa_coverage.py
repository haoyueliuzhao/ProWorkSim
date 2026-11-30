"""Produce a self-contained block-level interim or final report from official sealed results."""

from collections import Counter
import json
from pathlib import Path
from report_osa_coverage_pair import ART, ROOT, OUT, report


def main():
    status = report()
    spec = json.loads((ART / "protocol.json").read_bytes())
    prior = json.loads((ART / "prefix-admission.json").read_bytes())
    cases = []
    paid = 0
    for iid in spec["order"]:
        branch = status["cases"].get(iid)
        if not branch:
            continue
        for v in branch.values():
            paid += sum(n for s, c, t, n in v["costs"] if s == "settled")
        evidence = ART / (iid + "-paired-result.json")
        cases.append(
            dict(
                iid=iid,
                prefix=branch["prefix"]["status"],
                prefix_token=prior.get(iid, {}).get("physical_tokens"),
                pair=json.loads(evidence.read_bytes()) if evidence.exists() else None,
            )
        )
    paired = [z for z in cases if z["pair"]]
    totals = {}
    for a in ("current", "coverage"):
        arms = [v["pair"]["arms"][a] for v in paired]
        counts = Counter(d["status"] for arm in arms for d in arm["decisions"])
        totals[a] = dict(
            code=sum(v["code"] for v in arms),
            delivery=sum(v["delivery"] for v in arms),
            logical_tokens=sum(v["logical_tokens"] for v in arms),
            decisions=counts,
            incremental_yuan=sum(
                n / 1e9 for v in arms for s, c, t, n in v["incremental_usage"] if s == "settled"
            ),
        )
    common_total = (
        sum(sum(n for s, c, t, n in z["pair"]["prefix_costs"] if s == "settled") for z in paired)
        / 1e9
    )
    lines = [
        "# OSA 覆盖机制开发实验：分块结果",
        "",
        "同题两臂从前瞻采集、经完整性校验的相同保存点续跑。候选顺序及每对收支上限均在首次请求前固定。保留未入组的前缀与其费用。",
        "",
        "| 已取得双臂四项回执的条件 | 任务数 | 代码通过 | 正确交付 | 含前缀团队 token | 分支增量费用 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for a, t in totals.items():
        lines.append(
            f"| {a.title()} | {len(paired)} | {t['code']} | {t['delivery']} | {t['logical_tokens']:,} | ¥{t['incremental_yuan']:.2f} |"
        )
    lines.extend(
        [
            "",
            f"已完成配对的共同前缀实际合计 ¥{common_total:.2f}，只付费一次。全部本批物理请求截至快照累计 ¥{paid / 1e9:.2f}，含未入组前缀及尚未评分的运行。",
            "",
            "|任务|前缀状态|前缀 token|两臂终态代码补丁相同|Current 代码／交付|Coverage 代码／交付|",
            "|---|---|---:|---|---|---|",
        ]
    )

    def outcome(z):
        return "／".join("通过" if z[k] else "失败" for k in ("code", "delivery"))

    for z in cases:
        pair = z["pair"]
        state = {
            "no_eligible_state": "未取得合格保存点",
            "qualified": "合格",
            "running": "进行中",
        }.get(z["prefix"], z["prefix"])
        lines.append(
            f"| {z['iid']} | {state} | {z['prefix_token'] or '待结算'} | "
            + (
                f"{'是' if pair['identical_code_patch'] else '否'} | {outcome(pair['arms']['current'])} | {outcome(pair['arms']['coverage'])} |"
                if pair
                else "— | — | — |"
            )
        )
    lines.extend(
        [
            "",
            "本表记录开发现场，未取得保存点的任务没有两臂结果。分支消耗差异包含独立生成波动；新增职责、重复验证与实际采用的解释见主报告。",
            "",
            "[机制与逐题核查](osa-coverage-v1.md) · [入组记录](../../artifacts/osa-coverage-v1/prefix-admission.json)",
        ]
    )
    (ROOT / "docs/experiments/osa-coverage-v1-results.md").write_text("\n".join(lines) + "\n")
    return totals


if __name__ == "__main__":
    print(main())
