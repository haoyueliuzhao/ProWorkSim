# v297 修订版 OSA 在原 25 题上的在线重测

北京时间 12-06 10:35。本批正在运行，已取得 0/25 份评分汇总回执。

本批复用 v295 的同一批 SWE-bench Verified 任务、原始仓库版本及顺序，每题从头运行一次。使用 DeepSeek Flash 非思考模式，起步两名成员，可按需增至三名。每队的 500 万输入加输出 token 由开局、OSA 和成员共享。每个决策最多展示一张其他仓库的经验卡。模型可选择保持或调整分工，也可在没有卡片时自主决策。

与 v295 相比，本批启用共享需求引用和独立主责、开局修订反馈、按证据推荐经验、按实际合入回执统计成果，以及当前版本具名检查提示。整套配置一同改变，采用上次同题成绩作历史参照；这项比较无法单独估计经验卡的因果收益。

| 指标 | v295 | 本批已确认通过 | 已确认失败 | 未定或未运行 | 失败转通过／通过转失败 |
|---|---:|---:|---:|---:|---:|
| 官方代码 | 13/25 | 0 | 0 | 25 | 0／0 |
| 正确交付 | 11/25 | 0 | 0 | 25 | 0／0 |

## 开局、经验和费用

本批初稿通过 2 题，修订后通过 2 题，回退 2 题。上轮对应为 3、5、17 题。开局展示经验 4 题。

本批有执行回执的中途策略决策 5 次，其中展示经验 2 次；实际调整组织 1 次，其中 1 次与卡片建议一致。建议与行动一致仍不足以证明卡片促成了该行动。

本批可用 ¥100.91，已结算 ¥2.70，实际 2,481,116 token，104 次调用。上轮 25 题共 ¥79.57、92,180,621 token。

## 同题结果

| 任务 | 开局 | 代码 v295 → v297 | 交付 v295 → v297 | 已结算 token | 元 |
|---|---|---|---|---:|---:|
| matplotlib__matplotlib-26342 | 修订通过 | 通过 → 未定 | 通过 → 未定 | 11,115 | 0.03 |
| pylint-dev__pylint-4970 | 初稿通过 | 失败 → 未定 | 失败 → 未定 | 352,654 | 0.39 |
| mwaskom__seaborn-3069 | 初稿通过 | 失败 → 未定 | 失败 → 未定 | 555,841 | 0.58 |
| psf__requests-1142 | 修订通过 | 通过 → 未定 | 失败 → 未定 | 604,460 | 0.60 |
| pydata__xarray-3993 | 回退 | 失败 → 未定 | 失败 → 未定 | 465,617 | 0.48 |
| pytest-dev__pytest-7236 | 回退 | 通过 → 未定 | 通过 → 未定 | 491,429 | 0.62 |
| pallets__flask-5014 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| astropy__astropy-13977 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| scikit-learn__scikit-learn-14629 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| sympy__sympy-13878 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| django__django-14765 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| sphinx-doc__sphinx-8621 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| matplotlib__matplotlib-25122 | not_started | 通过 → 未定 | 失败 → 未定 | 0 | 0.00 |
| pylint-dev__pylint-4551 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| mwaskom__seaborn-3187 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| psf__requests-2317 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| pydata__xarray-4629 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| pytest-dev__pytest-5840 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| astropy__astropy-7606 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| scikit-learn__scikit-learn-13135 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| sympy__sympy-19637 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| django__django-11138 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |
| sphinx-doc__sphinx-9230 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| matplotlib__matplotlib-24627 | not_started | 通过 → 未定 | 通过 → 未定 | 0 | 0.00 |
| pylint-dev__pylint-4661 | not_started | 失败 → 未定 | 失败 → 未定 | 0 | 0.00 |

[运行协议](../../artifacts/osa-original25-online-v297/protocol.json) · [逐题证据与费用](../../artifacts/osa-original25-online-v297/comparison.json) · [上一轮正式结果](organization-experience-original25-v295.md)
