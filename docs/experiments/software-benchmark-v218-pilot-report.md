# v218 阶段与组织选择机会试跑报告

计划8题、最多24续跑；实际取得1个面板，完整1个，完整确认0个。

本批固定两Agent、DeepSeek Flash非思考、每完整任务5M。统一修订前缀/续跑提示，最多两次有界全员等待提醒；只接纳有真实结构差异的候选面板。全部候选独立续跑，评分不反馈给求解器。

当前策略由v217最终参数开始，再进行最多两轮新开发更新，最后冻结确认。不能与旧不同任务直接相减宣称阶段修复因果收益；本批是机制筛选，不作显著性结论。

完整面板内代码通过2/2，合法交付0/2；实际有界等待提醒0次，未交付静止2条。

| 条件 | 加权代码正确率 | 加权合法交付率 | 平均完整任务Token | 效用 |
|---|---:|---:|---:|---:|

平均值逐题等权、题内按冻结概率加权；不把候选重复当独立任务。共同前缀与候选生成计入各逻辑任务，物理总账只支付一次。

现金与实际使用：{"version": "v218-shared1100-no-increase", "cap_CNY": 1100, "settled_total_CNY_upper": 636.11341688, "remaining_CNY": 463.88658311999995, "requests": [{"status": "settled", "requests": 3111, "tokens": 174289954, "cost_CNY_upper": 293.29336024}], "phase_estimated_exposure_CNY": {"development": 139.01171968, "confirm": 154.28164056}, "confirmation_plan_reserved_CNY": 392, "estimated_exposure_CNY": 636.11341688, "worst_exposure_CNY": 636.11341688, "v218_requests": [{"status": "settled", "requests": 362, "tokens": 17740408, "cost_CNY_upper": 29.11295896}], "v218_planning_admission_CNY": 300}

[完整状态及分母](../../artifacts/software-benchmark-v218/results-r1/summary.json)；[逐题候选](../../artifacts/software-benchmark-v218/results-r1/panels.json)；[冻结确认](../../artifacts/software-benchmark-v218/results-r1/confirmation.json)。
