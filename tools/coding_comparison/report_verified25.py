"""Publish canonical results only after all 75 episodes and their scoring controls finish."""

import json
import time
from itertools import combinations
from status_verified25 import status, ROOT, RUN


def main():
    while True:
        data = status()
        if all(
            r["state"] not in {"queued", "running", "awaiting_score", "awaiting_control"}
            for r in data["rows"]
        ):
            break
        time.sleep(30)
    out = ROOT / "artifacts/coding-baselines-25-20261130"
    (out / "results.json").write_text(json.dumps(data, indent=2) + "\n")
    lines = [
        "# Verified 25 题三种 baseline 的正式结果",
        "",
        "分母为每组全部 25 题。技术未定列入区间上界，已结算费用按峰值价格保守折算。",
        "",
        "| 方法 | 通过 | 未通过 | 技术未定 | 完成率可能范围 | 平均每个计划回合已结算 token | 保守费用 |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for method, c in data["counts"].items():
        ok = c.get("resolved", 0)
        failed = c.get("unresolved", 0)
        unknown = 25 - ok - failed
        paid = next(
            (r for r in data["ledger"] if r["method"] == method and r["status"] == "settled"), {}
        )
        rate = f"{4 * ok}%" if not unknown else f"{4 * ok}%–{4 * (ok + unknown)}%"
        lines.append(
            f"| {method} | {ok} | {failed} | {unknown} | {rate} | {paid.get('tokens', 0) / 25:,.0f} | ¥{paid.get('nanoyuan', 0) / 1e9:.2f} |"
        )
    lines.extend(
        [
            "",
            "## 逐题配对",
            "",
            "每行只比较两组均取得可判定结果的同一批题。",
            "",
            "| 两组 | 均通过 | 仅前者通过 | 仅后者通过 | 均未通过 | 未定配对 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    outcomes = {(r["method"], r["instance"]): r["state"] for r in data["rows"]}
    ids = sorted({r["instance"] for r in data["rows"]})
    for a, b in combinations(data["counts"], 2):
        sums = [0] * 5
        for iid in ids:
            left, right = outcomes[a, iid], outcomes[b, iid]
            if left not in ("resolved", "unresolved") or right not in ("resolved", "unresolved"):
                sums[4] += 1
            else:
                sums[2 * (left == "unresolved") + (right == "unresolved")] += 1
        lines.append("| " + " | ".join([a + " / " + b, *map(str, sums)]) + " |")
    settled = sum(r["nanoyuan"] for r in data["ledger"] if r["status"] == "settled") / 1e9
    lines.extend(
        [
            "",
            f"本批限额 400 元，已结算调用按峰值折算 {settled:.2f} 元。这是保守核算。",
            "",
            "完整任务共享 500 万 token 上限。Agentless 的样本及定位请求、MAGIS 的角色沟通、OpenHands 的历史压缩均随各自回合计费。三道评分修订题保留原始回执，逐题结果列出实际采用的修订。候选自身导致测试无法加载的情形，附原预测和错误日志摘要独立裁定。",
        ]
    )
    lines.extend(
        [
            "",
            "[实验条件与选择规则](verified-25-three-baselines-20261130.md) · [逐题评分及账单](../../artifacts/coding-baselines-25-20261130/results.json)",
        ]
    )
    (ROOT / "docs/experiments/verified-25-three-baselines-results-20261130.md").write_text(
        "\n".join(lines) + "\n"
    )


if __name__ == "__main__":
    main()
