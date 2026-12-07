# v219 阶段与组织选择机会试跑报告

计划6题、最多15续跑；实际取得5个面板，完整5个，完整确认4个。

本批固定两Agent、DeepSeek Flash非思考、每完整任务5M。统一修订前缀/续跑提示，最多两次有界全员等待提醒；只接纳有真实结构差异的候选面板。全部候选独立续跑，评分不反馈给求解器。

当前策略由v218已完成的第三次更新参数开始，再进行最多两轮新开发更新，最后冻结确认。不能与旧不同任务直接相减宣称阶段修复因果收益；5题复用旧检查点及原提案修复，1题为原技术故障后的一次独立前缀重跑，旧费用和结果保留。本批是机制筛选，不作显著性结论。

完整面板内代码通过2/12，合法交付2/12；实际有界等待提醒5次，未交付静止0条。

| 条件 | 加权代码正确率 | 加权合法交付率 | 平均完整任务Token | 效用 |
|---|---:|---:|---:|---:|
| KEEP | 25.0000% | 25.0000% | 4776445.5 | 0.154471 |
| q0 | 25.0000% | 25.0000% | 4482282.2 | 0.160354 |
| L_CN | 25.0000% | 25.0000% | 4497982.9 | 0.160040 |
| P_C | 25.0000% | 25.0000% | 4484535.8 | 0.160309 |
| P_CN | 25.0000% | 25.0000% | 4483311.7 | 0.160334 |

平均值逐题等权、题内按冻结概率加权；不把候选重复当独立任务。共同前缀与候选生成计入各逻辑任务，物理总账只支付一次。

现金与实际使用：{"version": "v219-shared1100-no-increase", "cap_CNY": 1100, "settled_total_CNY_upper": 689.70007472, "remaining_CNY": 410.29992528, "requests": [{"status": "settled", "requests": 3111, "tokens": 174289954, "cost_CNY_upper": 293.29336024}], "phase_estimated_exposure_CNY": {"development": 139.01171968, "confirm": 154.28164056}, "confirmation_plan_reserved_CNY": 392, "estimated_exposure_CNY": 689.70007472, "worst_exposure_CNY": 689.70007472, "v219_requests": [{"status": "settled", "requests": 690, "tokens": 40946078, "cost_CNY_upper": 53.58665784}], "v219_planning_admission_CNY": 270}

[完整状态及分母](../../artifacts/software-benchmark-v219/results-r1/summary.json)；[逐题候选](../../artifacts/software-benchmark-v219/results-r1/panels.json)；[冻结确认](../../artifacts/software-benchmark-v219/results-r1/confirmation.json)。
