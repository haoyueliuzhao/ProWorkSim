# 项目关系与C/N协作选择实验报告

实际取得24个任务候选面板，完整面板23个；完成2次真实反馈更新。确认任务数12，计划28个状态、最多84条主续跑。

项目关系选择器与工作台账选择器共用候选和实际结果；比较只识别同一候选支持下的选择增量。每候选一次生成，模型波动未消除，不能把各候选当成独立任务。

## 冻结确认比较

| 比较 P_CN减参照 | 完整任务数 | 平均效用差 |
| --- | ---: | ---: |
| q0 | 12 | 0.00030215129167124555 |
| L_CN | 12 | -0.00042568001689032134 |
| P_C | 12 | -9.795160384312256e-07 |
| KEEP | 12 | -0.028325995652773214 |

效用＝合法且正确交付−0.1×完整任务Token/500万。所有选择器按同题完整候选结果概率加权；KEEP也承担共同候选准备成本。缺失候选结果的题不填0，其面板和原计划分母保留。

## 实际范围和费用

请求状态：[{"status": "settled", "requests": 3111, "tokens": 174289954, "cost_CNY_upper": 293.29336024}]。共享1100元账本累计607.00045792元（峰值费率上界），余额492.99954208元。逻辑任务前缀不能再次加到物理账本。

## 四张主表

- [项目关系与来源](../../artifacts/software-benchmark-v217/results-r3/project-relations.json)
- [候选选择、真实组织操作与后继结果](../../artifacts/software-benchmark-v217/results-r3/organization-chains.json)
- [两轮C/N、拟合参数与分布变化](../../artifacts/software-benchmark-v217/results-r3/development-updates.json)
- [逐题冻结确认、仓库和留一敏感度](../../artifacts/software-benchmark-v217/results-r3/frozen-confirmation.json)
- [完整统计及状态](../../artifacts/software-benchmark-v217/results-r3/summary.json)

仅完整面板用于当前可计算效用，未完成和技术未知需结合原计划规模解释。负收益、KEEP概率提高或无改善均保留；不据确认成绩追加样本。
