# ProWorkSim

## Coding 实验入口

[v358 四图与动态组织验证](docs/experiments/v358.md) · [历史回放](artifacts/local-v358/history.json) · [接口对照](artifacts/local-v358/a.json) · [同题三组](artifacts/local-v358/b.json)

新入口使用安装了 Pydantic 2 的项目解释器。v358 不注入经验。下列 v357 链接保留旧实验口径。

[v357 设计、来源和验收](docs/experiments/v357.md) · [执行代码](src/proworksim_coding/) · [历史回放](artifacts/local-v357/replay.json) · [SDK 验收](artifacts/local-v357/sdk.json)

新任务使用 `PYTHONPATH=src python3 -m proworksim_coding --help`。S 为原生 OpenHands 单人，F 为固定双人，D 可由 OSA 改派或结束伙伴工作。三组共用主执行者、原生终端和公开测试。每名成员使用独立工作区，双人可以分享报告、检查指定候选并自行决定是否采用。经验默认关闭。已登记的实验仍使用各自冻结的版本。

## 历史实验档案

下列时间、资源占用和运行状态仅描述各记录发布时的情况。

> 最新审计修订（2026-11-09）：[v179真实模型恢复验证](docs/experiments/software-benchmark-v179-recovery-validation-report.md)最终12例通过，三轮开发记录与费用均保留；[v180四条件完整任务协议](docs/experiments/software-benchmark-v180-context-task-pilot-protocol.md)已预选12题及重复子集，共60个预定回合，尚未派发。此前[v175压缩结果](docs/experiments/software-benchmark-v175-context-compression-results.md)保持原数值，M2明确为观察块筛选，单步输入节省不等于完整任务正确率。

> 最新实验报告（2026-11-08）：[40题S1／FREE2／REVIEW2最终对照](docs/experiments/software-benchmark-v155-role-pilot-final-report.md)，包含恢复后的完整结果、实际token消耗、同题配对、协作与系统问题，以及全部尝试的费用。

> 当前资源策略（2026-11-08）：后续不再进行训练，已清理废弃训练数据及四个本地模型的权重；本地模型暂不可加载，不自动重新下载。历史评测结果、报告、分词器和 API 评测／评分依赖保留。详见[清理记录](docs/operations/training-and-local-model-retirement-20261108.md)。以下带日期的运行状态均为历史记录，不代表当前任务仍在使用 GPU。

> 2026-10-21 19:19 更新：三组原库存已恢复，GPU3／6各两个MATCH／PROJECT会话，GPU7一个REF会话，共五回合并发；75个生成回合闭合、5在途、1420待运行，73槽必要评分已明确。单题评分超时保留为技术未知，新宿主协调器将局部异常留到末尾处理，原五个在途worker完整接管，未重载模型或重跑正式生成。见[恢复与异常处理](docs/experiments/software-benchmark-v054-recovery-and-deferred-scoring-r1.md)及[性能分析](docs/experiments/software-benchmark-v054-performance-recovery-r1.md)。此前[同卡交错准入及准备成本](docs/experiments/software-benchmark-v054-interleaved-execution-r1.md)另行保留。

## v0.54：完整500题三组评价运行中，保留常驻模型并扩展资源调度（2026-10-21）

[新方案](docs/experiments/software-benchmark-v054-protocol.md)改为SWE-bench Verified完整500题的REF／MATCH／PROJECT比较：MATCH与REF保持相同原生OpenHands接口，PROJECT使用明确修订的真实受管S1。[资源调度授权](config/v054-formal-authorization-r2-dynamic-pool.json)覆盖三组共1,500回合、最多7.5亿输入加输出token；真实模型容量、最终源码和正式bindings已冻结，评测已经启动。预算是上限，不启动训练或多智能体；旧准备阶段的未授权记录保留。

首题历史结果： `matplotlib__matplotlib-25479` 的MATCH槽1、PROJECT槽2、REF槽3均已闭合，合计98次模型调用、1,429,486个实际输入＋输出token，未结0；官方评分的三个 `R_code` 均为false，旧回合没有重跑。这只是一道任务的三条件结果，不能外推完整500题面板。此前12:26:11，REF槽5的 `django__django-11276` 在领取槽前未通过lazy初始化，模型调用和GPU加载均0；该环境准备记录单列保留。详见[准备与正式运行交接](docs/experiments/software-benchmark-v054-preparation-and-launch-r1.md)。

[常驻修订](docs/experiments/software-benchmark-v054-resident-revision-r1.md)用于避免逐题卸载权重后丢失可用显存。GPU6已通过两个独立synthetic会话交接：MATCH输入／输出433／2、PROJECT338／2，共775 token；同一PID、仅加载一次模型，结束后继续驻留。每槽仍独立seed、账本、历史和工作区。常驻REF r1在导入阶段失败、模型请求0；后续r2已通过两个独立会话交接，REF准备调用合计14,955 token。两路resident现已用于正式任务；准备结果不计入正式成绩，r7／r8／r9运行修订分层保留，不混成同一配置的完整500题估计。

用户授权的[文件接口修复](docs/experiments/software-benchmark-v054-file-repair.md)已实现：取消原200文件／2MB准入上限，新增受管创建、删除、跨目录重命名及分页，保留完整文件元数据、同版本提交和最后工作树／最后合法提交双端点。17项必要合成CPU控制及真实OpenHands SDK构造检查通过，新增模型调用为0。

[固定Verified数据及500题／1500槽](docs/experiments/software-benchmark-v054-data-preparation.md)与全部500个官方镜像已在本地，1,195个唯一内容块共131,932,243,128字节完整。下载沿用国内入口直连与固定SHA；不走代理、不重新拉取已有内容。三组共享完整题单，旧v053的280槽保持未启动。

[三组单题执行器](docs/experiments/software-benchmark-v054-runner-preparation.md)已接通真实工具、公开测试、计账、关闭、完整候选与PROJECT双端点，三个程序化CPU回合通过；[实际原生环境](docs/experiments/software-benchmark-v054-native-environment-r2.md)已验证UID、共同4CPU／16GiB内核约束及官方容器评分接缝。[500个共同初态](docs/experiments/software-benchmark-v054-actor-ancestry-r3.md)已全部准入并保持官方运行时版本，完整公开入口500条已绑定。[按需原生环境](docs/experiments/software-benchmark-v054-lazy-runtime-r3.md)在正式槽领取前初始化。这些均不计为模型成绩，也不声称已跑完500个完整测试套件。

[REF编译工具链和模型容量准备](docs/experiments/software-benchmark-v054-model-preparation-r1.md)保留全部中间记录。MATCH／PROJECT共用数值服务的容量检查为23,831 token；REF r6两次真实请求输入／输出分别7,404／73、98,304／46，共105,827 token。容量阶段合计4次真实生成、129,658 token、未结预约0；未重跑已通过的MATCH。REF私有驱动、短IPC、CUDA工具链及 `cc`／`c++` 链接修复均单独记录。首Matplotlib的高UID稀疏映射和PROJECT临时公开树替换也已完成必要控制，复用已有导出和模型资格。

[正式调度plan-r2](docs/experiments/software-benchmark-v054-formal-queue-r2.md)按原题单顺序选择当前GPU可用的任务，保持每张卡内的原相对顺序；旧MATCH槽1与REF槽3先在GPU6／7并行，任务、seed和预算不变。旧三回合的启动服务为 `proworksim-v054-formal-queue-r2.service`，`bindings-r3` SHA为 `512c770ad3cfcb248f241de475ccd7e77689cd36e52b02adc961a219ce607b5c`。12:22:40的在途用量快照保留于交接文档；当前旧三回合已全部结算，不能继续把历史在途请求列为未结。运行 `python3 tools/benchmark_preparation_status_v054.py` 只读取既有回执及文件stat，不重验大文件或启动模型。

## 服务器 249：迁移与运行入口（2026-10-19）

项目已迁移到 `/data0/zhuxinrui/projects/ProWorkSim`，`/data1/zhuxinrui/projects/ProWorkSim` 与 `/home/zhuxinrui/datatmp/projects/ProWorkSim` 在目标宿主指向同一目录。完整数据与外部依赖的迁移元数据检查为零差异，私有运行时的五项 CPU 验收已通过；详见[迁移记录](docs/migrations/server-249-20261019.md)和[运行时说明](docs/migrations/server-249-runtime-20261019.md)。

迁移环境保留原解释器和依赖。使用目标已部署的私有运行时启动项目；例如查看 CLI 帮助：

```bash
/data0/zhuxinrui/proworksim-runtime/run-cpu.sh \
  /data1/zhuxinrui/projects/ProWorkSim/.venv/bin/python -B -m proworksim --help
```

该入口默认只读项目；需要写入时按运行时说明使用 `--write-project`。依赖 Python 3.12 的原虚拟环境必须在私有运行时内使用。下文通用安装步骤不用于重建此迁移环境，实际冻结依赖版本见运行时说明。

目标 Landlock ABI 仍为 **1**。当前代码已完成[服务器执行器适配](docs/migrations/server-249-project-adaptation-20261019.md)：使用独立挂载命名空间和原 seccomp 限制，有限 CPU 隔离及合成执行控制通过，无需升级或重启宿主内核。v052 使用[独立新运行清单](artifacts/server-249-adaptation-20261019/bridge-runtime.json)记录新执行身份；原冻结清单和旧实验记录保持。GPU 数值运行尚未验证，旧实验队列保持暂停。

## v0.52：原十二槽桥接与三槽接续收口（2026-10-18）

原生 OpenHands terminal-only 参照与受管 S1 使用同一原始 Qwen3.5-9B 和项目数值 provider，比较六个固定开发任务。原阶段因 SIGTERM 中断后，仅接续原三个未开始槽；独立宿主修复了 Python 3.14/3.12 的 AST 元数据误拒绝，原科学源码、种子和预算保持。三槽全部闭合，R_code 为 PS1 的 0/1、OH_ref 的 0，共 80 完整调用、888,289 token，无新增费用未知或监督器 SIGTERM/SIGINT 记录。

唯一十二槽为 **8 条正式结果已知、4 条原技术未知、0 条未启动**；已知完整代码通过 1 条。完整六题主均值和条件差仍为 null，不以已知子集替代；历史信号发送者仍未知。累计已知实际 2,683,508 token，另保留 14,512 不确定预约，完整实际费用仍为 null。18 个唯一 worker 区间含零模型启动失败，共约 1.049096132 小时，旧成本只一次。无参数更新、反向或自动后继。

详见[唯一库存合并报告](docs/experiments/software-bridge-v052-completion-final-r2.md)、[机器结果](docs/experiments/software-bridge-v052-completion-final-r2.json)、[历史信号审计](docs/experiments/software-bridge-v052-interruption-audit.md)与[接续观察范围](docs/experiments/software-bridge-v052-resume-signal-observation.md)。原首阶段与 r1 零模型失败记录均保留；六题是有限开发材料，这不是独立确认、完整默认 OpenHands preset 复现或学习收益证据。

## v0.47：原44槽架构、成员名额与预算先导全部闭合（2026-10-12）

七配置、阶段权限与额度、精确固定候选采用及90分钟软截止/10分钟关闭边界已按新审计实现。131项不同CPU控制、Ruff和有限材料资格通过后，冻结原9B完整common 3/3完成28槽250k架构比较与事前锁定的16槽500k预算比较；没有依据A结果筛选B。

原44槽正式结果全部已知：**9次完整成功、2槽提交后验收未完整通过、33槽未提交**，技术未知/行政删失/未启动均0。250k下S1平均完整费用最低，成功率与D2/D4/I2/P2并列1/4；四配置预算响应如下（每格固定四个人工root）：

| 配置 | 250k成功 | 500k成功 | 250k平均实际token | 500k平均实际token |
| --- | --- | --- | --- | --- |
| S1 | 1/4 | 1/4 | 172,164.25 | 258,796.50 |
| D4 | 1/4 | 2/4 | 209,434.25 | 317,645.25 |
| I4 | 0/4 | 1/4 | 244,119.50 | 484,381.25 |
| P4 | 0/4 | 0/4 | 234,162.75 | 445,538.00 |

所有D2/D4实际仍为单成员，全44自主增员0；D4的差异不能归为实际多人协作收益。6次候选采用中5次带来非同值文件、1次采用前已同值；只有A/LA/I2形成非同值伙伴应用、同树公测通过与成功交付的完整链，仍不单独证明因果收益。冻结符号测量40 false/4 null保留。

全批915决定、823次实际调用、12,239,903 token、59次成员公开测试，费用未知0。92次执行前拒绝为55阶段预算、24团队预约、10硬context、3成员fixed先拒绝，原前缀及未呈现反馈保留。实际仅物理GPU4/5，8worker总7.606957594 GPU小时，原生和测试子时长不重复相加。参数/反向更新0，无自动后继；旧v046及训练、Contribution、正式更新、独立确认和缓存生产队列保持暂停。

详见[完整结案报告](docs/experiments/software-organization-v047-final.md)、[机器明细](docs/experiments/software-organization-v047-final.json)、[逐槽及预算表](docs/experiments/software-organization-v047-artifacts/tables.md)、[工作链明细](docs/experiments/software-organization-v047-artifacts/work-chain-compact.json)与[费用/资源凭据](docs/experiments/software-organization-v047-artifacts/final-cost-delivery.json)。[冻结协议](docs/experiments/software-organization-v047-protocol.md)、[准备记录](docs/experiments/software-organization-v047-preparation.md)和[启动快照](docs/experiments/software-organization-v047-launch.md)保留原时点事实。四个反复观察的人工root仅属两个任务家族，这些是有限先导描述，不是44个独立任务或训练收益。

## v0.46：容量资格通过，正式四对未完成（2026-10-11）

新审计授权的唯一容量18,432已完成113项不同CPU测试、5项监督器模拟和一次中性原生资格：精确输入16,384、输出28、实际16,412 token。原common完整3/3恢复后单独绑定新容量身份，权重、数值路径、输出2,048、页长3,072及每槽预算保持。

正式首槽HA/451/F2在物理GPU5触发原40分钟回合资源守卫，未完成闭合与独立验收；后三槽均未启动。首槽R技术未知，四对ΔC为null。31次完整回包为472,582 token；第32次调用已开始但无完整回包，账本按17,389 token预约额处理，累计扣账489,971，不能当作完整实际token费用。唯一资格费用另列，正式与资格worker分配合计0.689349252小时。原始中断、未决费用和未启动身份全部保留，无重跑或自动接续。

详见[本轮停止及证据报告](docs/experiments/software-organization-v046-final.md)、[机器明细](docs/experiments/software-organization-v046-final.json)及[冻结协议](docs/experiments/software-organization-v046-protocol.md)。旧四基准仅只读复用；无第二长度、A模块、追加seed或参数/反向更新。旧训练、Contribution、正式更新、独立确认与缓存生产继续暂停。

## v0.45：原24槽组织诊断全部闭合（2026-10-11）

成员固定预算先拒绝的宿主归因修订完成，27项测量反例、41项宿主CPU控制及全项目Ruff通过。冻结原9B完整common3/3与模型可见协议，按原plan接续唯一14个未开槽；原首槽1＋第一次接续9＋本次14合并为唯一24槽，未重跑、未换seed，旧结果与暂停记录保留。

原24槽全部正式结果已知：12次完整成功、12槽未提交，无提交后验收失败或技术未知。LA/LB各6槽全部成功，HA/HB各6槽全部未提交；原八块等权F2−S1=0、O3−F2=0。四个人工root来自两个相关任务家族，这些结果不构成一般组织优势或训练收益。

| 制度 | 成功/原分母 | 实际调用 | 实际token |
| --- | --- | --- | --- |
| S1 | 4/8 | 151 | 2,069,513 |
| F2 | 4/8 | 225 | 3,038,435 |
| O3 | 4/8 | 236 | 3,188,608 |

共637决定、612次调用、8,296,556 token、42次成员公开测试。25次执行前拒绝分别为8次硬context、14次共享预算预约及3次成员固定预算；612份反馈中572份实际后续呈现，40份无后续原因明确。包含未加载模型的失败启动5.0673秒在内，三阶段worker分配合计4.929264小时，旧10槽成本只计一次；实际模型运行使用物理GPU4/5。

冻结函数跟踪口径之外，LB/452/O3有一次源文件层面的非同值伙伴补丁有效应用；原成功交付在应用之前，接收者未再验证或提交，不能归为新增交付收益。LB/451/F2另有一条真实收到的状态消息，具体工作使用仍未证。原跟踪计数、三条结构unknown与一条语义pending保留；八个S1无伙伴不适用，全24出生0。

预锁HA/HB四条F2中，两条满足容量诊断候选条件；没有支持取得便利性模块的具体摩擦证据。本轮未选择C+长度或启动额外探针，参数与反向更新均0，旧训练/Contribution/正式更新/独立确认/缓存生产继续暂停，无自动后继。

详见[完整结案报告](docs/experiments/software-organization-v045-completion-final.md)、[机器明细](docs/experiments/software-organization-v045-completion-final.json)、[原14槽协议](docs/experiments/software-organization-v045-complete-protocol.md)、[准备记录](docs/experiments/software-organization-v045-complete-preparation.md)和[启动及失败保留](docs/experiments/software-organization-v045-complete-launch.md)。

## v0.45前10槽历史状态（接续前）

原10槽阶段已按冻结测量门收口：原24槽实际执行10槽，6次完整成功、4槽未提交、正式R技术未知0，另14槽未启动，完整主比较仍为null。实际仅覆盖同一人工事件接口家族的LA/HA，不能宣称四root比较完成。共198决定、191次实际调用、2563352token、19次成员公开测试，物理GPU4/5合计1.705169 worker小时；无新增参数或反向更新。

首槽接口标签误报经隔离测量修订后保留原记录并接续原库存；新停止来自HA/452/S1末次成员固定预算拒绝的反馈归因未被测量器覆盖。原件证实该请求已准备、未生成或收费，原feedback unknown和host measurement_pending保持；4次真实硬context与2次共享团队预约拒绝另列。6个有伙伴的已执行槽均无已证成果使用，4个S1无伙伴不适用；未增员。详见[原10槽详细报告](docs/experiments/software-organization-v045-final.md)、[机器明细](docs/experiments/software-organization-v045-final.json)、[冻结协议](docs/experiments/software-organization-v045-protocol.md)与[必要接续修订](docs/experiments/software-organization-v045-resume-protocol.md)。当时额外C/A探针未启用，原暂停记录仍保留，旧Contribution/更新/确认/缓存生产继续暂停。

## v0.44完整结案

v0.44原16槽已全部闭合：9次完整成功、7槽未提交，无技术未知。批次停止范围修订已披露，真实context中断、未呈现反馈和历史门均保留；未证实跨成员成果使用。详见[完整报告](docs/experiments/software-organization-v044-completion-final.md)与[审计后的解释修订](docs/experiments/software-organization-v044-audit-v045-transition.md)。

## v0.44首块历史状态：4槽结束，退休分类遗漏使后12槽未启动

新普通格式反馈生命周期与纠错正文已完成：112历史形状全部复现并通过新投影硬容量，最终8条CPU路线29请求通过，66项必要控制和Ruff通过。两次验证脚本状态断言失败及其全部CPU成本保留，反馈Γ未据容量结果调整。

原9B完整common3/3完成catalog首块PT→SB→ST→PB，正式R为1/0/0/0；仅PT最后固定提交通过原验收。144次真实调用、1892846 token、14次公开测试；6次未生成请求均为共享token预留不足，硬context拒绝0。13条普通错误都进入首次后续输入，5条被替代、8条历史化，12条有后续实际移除证据。未证实跨成员工作使用链。

原机械门false的唯一原因是测量器漏分PT成功的直接自退役，将尾部反馈归unknown；完整原件可确认正常自退役，不是上下文失败或反馈丢失。保持原门/原输入/原R，后12槽未启动，原16槽主比较未完整。实际仅GPU3、worker2806.306秒，actor/critic/反向新增0，旧训练/确认继续暂停，无自动后继。

详见[本轮详细结案](docs/experiments/software-organization-v044-final.md)、[机器审计汇总](docs/experiments/software-organization-v044-final.json)、[自动逐槽报告](docs/experiments/software-organization-v044.md)、[冻结协议](docs/experiments/software-organization-v044-protocol.md)及[CPU准备记录](docs/experiments/software-organization-v044-preparation.md)。[启动快照](docs/experiments/software-organization-v044-launch.md)保持原时点状态。

## v0.43首块4槽完成，真实反馈硬容量门停止其余12槽（2026-10-10）

保持v042模型可见分页、工具、说明与运行时不变，新建分层准入；原CPU证据精确复用，旧三份passed=false保留，1024-token余量改为风险诊断。新准入/调度9项必要检查与Ruff通过后，以原9B完整common 3/3执行catalog首块PT→SB→ST→PB。

四槽正式R为1/0/0/1：PT、PB固定交付通过原验收；SB、ST未提交，出现4次真实反馈后的硬context拒绝。首块机制门因此停止其余12槽，原16槽全库存比较保持未测；没有热改、重采或按成功率筛选。

本轮108次模型调用、1410500 token、21次公开测试，18份报告的页面进入真实输入，4次主动读页（3次后续页、1次重读首页）；无报告完整读完，没有证实跨成员成果使用链。实际仅GPU3，worker占用1699.560秒。新增actor/critic/反向0，旧训练与确认队列继续暂停，无自动后继。

详见[本轮详细结案](docs/experiments/software-organization-v043-final.md)、[机器审计汇总](docs/experiments/software-organization-v043-final.json)、[自动逐槽结果](docs/experiments/software-organization-v043.md)与[冻结协议](docs/experiments/software-organization-v043-protocol.md)。[准备记录](docs/experiments/software-organization-v043-preparation.md)和[启动快照](docs/experiments/software-organization-v043-launch.md)保持各自原时点状态。

## v0.42分页功能路线完成，工程余量门未通过，16模型槽未启动（2026-10-10）

实现固定3072 Unicode字符的精确测试报告分页、机械目录和原测试成员专属的`read_test_result`；翻页自主、不重新测试、不强制读完才提交，保留v041静态去重。原32个历史前缀精确复现，分页复制件32/32满足16K硬容量，30/32满足1024 token工程余量。

16核心＋12原代表＋4分页组合共32条CPU程序路线、370个请求全部操作完成且selected硬容量通过；28阶段protected工程余量不足，最大14284，比13312工程界限超972。**这是工程门失败，未发生这些CPU请求的硬context拒绝。** 36报告/211页精确恢复；程序路线不等于模型成功。

30项必要CPU合同与全局Ruff通过，综合资格false，真实prepare拒绝已核验。新org42的16模型槽（含catalog首块）全部未启动；模型调用、权重/GPU-worker、反向及参数更新均0。单页长候选未调整，旧训练/确认继续暂停，无自动后继。

详见[本轮详细报告](docs/experiments/software-organization-v042.md)、[机器证据](docs/experiments/software-organization-v042.json)与[协议和准入终态](docs/experiments/software-organization-v042-protocol.md)。以下历史结果保持。

## v0.41完成CPU准入实验，容量未通过，新16槽未启动（2026-10-10）

按新审计实现同成员静态快照精确去重，并使用原9B实际tokenizer与原生渲染器验证完整反馈往返。两候选均保留：候选1历史前缀27/32 fit，核心路线4/16通过；候选2提升至31/32、12/16，另12条代表控制全部通过。但catalog shared四形状仍无法容纳完整失败测试返回，超626—728 token；最后一个历史前缀仍超60。

30项必要CPU合同与Ruff通过，综合容量资格仍为false，故**未加载模型、未启动首块或16槽，模型调用/GPU-worker时间/参数更新均0**。未将CPU程序固定提交当成模型成功，未删反馈、扩context或追加seed。下一步需先冻结返回范围/精确分页协议；当前没有自动后继，旧训练与确认队列继续暂停。

详见[本轮详细报告](docs/experiments/software-organization-v041.md)、[机器证据](docs/experiments/software-organization-v041.json)和[协议与准入终态](docs/experiments/software-organization-v041-protocol.md)。v040及以下记录保持原结果。

## v0.40的16槽已结束，全部未提交，受上下文容量限制（2026-10-10）

北京时间2026-10-10 **00:02:52**，预登记16槽全部闭合，正式R均为0、技术未知0。两承接态root的shared/split诊断与base/team说明四条件各4条；主实验没有增员、消息、任务、固定patch或提交。**32名成员均因单请求context容量被生成前拒绝，并非耗尽500000-token共享池**，不能将全零结果解释为模型没有协作能力。详见[本轮完整报告](docs/experiments/software-organization-v040-final.md)和[机器证据](docs/experiments/software-organization-v040-final.json)。

新增初始诊断在保留的first/latest observation中重复出现。已审查的ST例子两次请求各超context上限29/24 token，仅完成两次调用；全批119次调用、1,495,039 token、17次公开测试，两次公开通过但均无后续实际输入消费回执或固定交付。工作使用链为0/16。重复文本独立token成本及去重后结果未测，没有改提示后重采。

未知工具名新政策完成52项CPU控制，真实本批没有触发该分支。16份护栏及4个原3/3 common恢复通过，新增反向/参数更新0；实际GPU3、4、5、7共0.472740 worker小时。用户本轮额外空闲GPU授权已记录，实际没有待分配块而未使用额外卡。旧v039未知与未启动槽、旧训练/确认/缓存生产暂停状态均保留。

方法与原件：[冻结协议](docs/experiments/software-organization-v040-protocol.md)、[任务与诊断](docs/experiments/software-organization-v040-tasks.md)、[准备记录](docs/experiments/software-organization-v040-preparation.md)、[自动终态](docs/experiments/software-organization-v040.md)。本批没有自动后继或追加样本。

## v0.39已结束，21条已知、1条技术未知、2条未启动（2026-10-09）

北京时间 **17:17:55**，v0.39本批监督结束。主24槽中实际执行22条：21条结果已知，其中5条完整合格交付、16条未提交；另1条技术未知，2条按同root停止规则未启动。F2为2成功/7已知，A3为2/7，X3为1/7，各自仍保留原8槽分母，完整平均R不填零。两次独立接口诊断均通过，单列不并入业务成功率。详见[本轮详细报告](docs/experiments/software-organization-v039-final.md)和[机器明细](docs/experiments/software-organization-v039-final.json)。

主实验自然增员0；7个已执行X3槽均加入中性成员，7名都有真实输出，其中1名直接形成最后合格交付。伙伴在该提交之后确有整合，但没有确认伙伴采用新成员成果后形成最后交付的链条。主实验没有任务创建、认领或工作消息；这些结果不等于自然招募或训练收益。

技术未知槽在已有固定提交后生成了未提供的`work_done`，触发冻结授权边界；原固定树验收通过，正式R仍保持未知。原自动报告与所有原件保留，本次没有重跑该槽或补跑剩余两槽。实际主调用866次、诊断23次，共10,767,713 token；含原零生成加载中止成本共 **3.394982 GPU-worker小时**，实际使用物理GPU3、4、5。24份执行护栏通过，actor/critic保持原3/3，新增反向和参数更新0。

方法与过程：[冻结协议](docs/experiments/software-organization-v039-protocol.md)、[旧接口审计](docs/experiments/software-organization-v039-interface-audit.md)、[新任务与CPU控制](docs/experiments/software-organization-v039-tasks.md)、[准备检查](docs/experiments/software-organization-v039-preparation.md)、[恢复启动记录](docs/experiments/software-organization-v039-recovery-launch.md)、[自动终态报告](docs/experiments/software-organization-v039.md)。原26试训、3正式更新、48独立确认及缓存生产验证继续暂停，当前没有自动后继。

## v0.38 的24条组织开发已结案（2026-10-09）

北京时间2026-10-09 **10:44:55**，24条冻结模型组织开发全部闭合，无技术未知。O1固定2人成功 **3/8**，O2固定4人 **1/8**，O3初始2人的动态条件 **3/8**；7条有固定交付且验收通过，17条未提交。O3没有增员调用或新增成员，不能把本轮差异解释为动态招募收益。详见[本轮完整实验报告](docs/experiments/software-organization-v038-final.md)和[机器证据](docs/experiments/software-organization-v038-final.json)。

本轮使用原3/3 common actor、四个已用schema根目标和两个新seed，共972次真实调用、11,643,563个token、95次测试，累计3.115410 GPU-worker小时；监督墙钟55分8秒。物理GPU仅3、4、5、7，24条冻结护栏通过，新增反向及actor/critic更新均为0。机制提供自主任务、明确转交和有限出生/退出，实际仅有1次任务创建与认领，7个成功槽均未建任务。见[冻结协议](docs/experiments/software-organization-v038-protocol.md)、[准备与检查结果](docs/experiments/software-organization-v038-preparation.md)、[启动快照](docs/experiments/software-organization-v038-launch.md)与[原自动结案报告](docs/experiments/software-organization-v038.md)。

共同B已完成682条反传及一次actor／critic更新，开发评估5/16；其余26试训、3次正式更新、48条独立确认和v037缓存生产验证继续暂停，旧队列不重启。已完成结果与全部记录保留。项目只允许使用物理GPU **3、4、5、7**。详见[停止与GPU约束记录](docs/experiments/software-allocation-v037-audit-hold-20261008.md)。以下v036/v037启动说明为历史记录。

[v0.36/v0.37阶段报告](docs/experiments/software-support-v036-v037-report.md)与[对应机器证据](docs/experiments/software-support-v036-v037-report.json)汇总P2的14/16与双类支持、共同B真实更新、开发16条逐槽结果、31.136217真实9B worker GPU小时、缓存优化正反控制及未执行范围；明确区分真实参数变化、有限交付和未测效用增量。

[自主组织汇报材料](docs/experiments/software-organization-v036-briefing.md)按创建、认领、转交、调整和沟通说明任务与职责的形成机制。五个真实案例都先说明体现什么，再呈现关键动作与对应机制，围绕“机制允许自主组织，也允许重复工作、集中完成或先执行后登记”展开。[对应讲稿](docs/experiments/software-organization-v036-speaking-notes.md)使用相同结构和表述，原始事件、验收定位与完整16槽统计保留在主稿末尾的证据索引。

[历史扩大搜索](docs/experiments/software-task-first-expanded-search-20261009.md)核查新增60条真实轨迹，27条先任务后编辑，其中15条双成员；历史正例不混入原v036的16槽统计。

## v0.37 精确加权梯度缓存：保留当前 B，闭合后接续完整清单

为减少 v0.36 从同一完整 common 重复反传的成本，新增独立缓存执行器：只复用相同原决策、相同精确 loss 权重实际反传得到的梯度，保持原顺序累积和各候选的裁剪／AdamW 更新。27 试训的理论反传键数由18,414降为4,338；这不是端到端实测加速，480条开发／独立确认评估仍完整执行。当前原 B 没有逐行梯度缓存，先保留其完成并导入结果，随后26试训需要4,300个新键，正式更新还需38–492个新键，旧B成本另列。

[优化协议](docs/experiments/software-gradient-cache-v037-protocol.md)记录耗时原因、明确拒绝的BF16叶端乘权捷径、逐位数值控制、精确缓存边界和56／56／6GiB共享卡保护。原B训练与评估完成、成功退出并无损归档后才交接；不重采P2、不重跑已闭合B、不减少冻结方向、不改变原学习数值源码。准备与测试证据见[准备记录](docs/experiments/software-gradient-cache-v037-preparation.md)；持续接管与新执行状态见[运行记录](docs/experiments/software-allocation-v037.md)。

2026-10-07 16:05已从独立clean提交`ced3eaa`启动持久接管进程，状态`waiting_for_original_B`；启动快照原B仍在反传，尚未向旧监督进程发信号，新候选／新更新数为0。后续按冻结条件自动继续并更新、提交和推送报告。

## v0.36 已启动监督队列：新16槽与条件完整分配实验

按[审计](docs/reference/audit-v035-next-v036.md)保留v035原结案，沿用同9B完整3／3 common和同训练root；新Mapper区分`local_lineage_delivery`与`evidenced_peer_product_delivery`，允许有时序与生产单元证据的冲突恢复，同时拒绝无关／no-op／缺信息和不可追溯覆盖。成员自测采用新的结构化完成证据，原容量去重、基础学习器和分配公式保持。旧16条仅作影子开发诊断，不进入新支持。

[冻结协议](docs/experiments/software-support-v036-protocol.md)预登记16新seed、4root×4seed开发与独立确认面板。用户已明确批准条件自动推进：新支持合格后先冻结完整实际方向，再共同B真实消费与成本测量，随后全部G-raw／I-P试训、三次正式更新及独立确认。最大592条在线经历和36次完整更新是条件上界，不是已执行规模；未通过任一门时保留实际状态，不追加样本或修改奖励。北京时间2026-10-07 00:51:29已从隔离clean提交`e26ab99…`启动；启动快照仍等待空闲GPU，新增9B调用0。见[启动记录](docs/experiments/software-support-v036-launch.md)、[P2运行报告](docs/experiments/software-support-v036.md)和[P3运行报告](docs/experiments/software-allocation-v036.md)。

## v0.35 P2已结案：15/16完整成功，冻结Mapper仅形成单类支持

北京时间2026-10-06 21:22:54全部闭合，16条记录均可信；同一新sqlparse训练情境取得15份完整通过的最终固定交付，另1槽未提交。固定原9B完整3／3 common、v0.34呈现Γ、member_a先手和16个事前seed，沿用团队128决定／500000 token／32测试预算。详见[详细结案报告](docs/experiments/software-support-v035-final.md)／[详细机器证据](docs/experiments/software-support-v035-final.json)；[原自动报告](docs/experiments/software-support-v035.md)／[原机器账](docs/experiments/software-support-v035.json)保留。

冻结Mapper将10条映射为`own_tree_delivery`，另5条成功经历因历史冲突导入与连续文件保留条件不满足而保持unmapped；其中3条最终生产文件逐字等于伙伴patch，不能把单类支持解释为没有伙伴交互。两成员各M=16、n+=10、v=0.625，I-P类别组成自由度0；按事前门结束，未补采或启动共享B、G-raw／I-P试训及独立确认。共701次真实调用、7286778 token、77次run_tests，worker占用3.297644 GPU小时，排队另列；完整common恢复，本轮actor／critic新增更新均为0。

训练、贡献开发、独立确认分为1＋2＋2个新root，旧题与Marshmallow开发轨迹不改标。一次P1只读复核确认9B两条成功均为自有交付链，不能当成两类支持；新Mapper绑定实际selected输入与固定产物祖先，后台细迹不补入成员信息或训练目标。新学习接口消费原token／行为概率，分配桥复用既有logN和B／G-raw／I-P规则，保留原始分母与失败残余。[完整协议](docs/experiments/software-support-v035-protocol.md)、[准备证据](docs/experiments/software-support-v035-preparation.md)、[方法复核](docs/experiments/software-method-review-v035.md)及[启动记录](docs/experiments/software-support-v035-launch.md)给出CPU控制和证据范围。

本批G-raw在原始分支上仍有形式方向，但没有达到协议要求的共同多类支持块；未生成P3实际清单，真实贡献与I−B／I−G保持未测。详细报告区分公开／私有有限检查、成员自测异常、20次提交与15个最终验收版本，以及静态训练材料完整性与真实参数学习收益。

[16条真实轨迹审计包](docs/experiments/software-support-v035-trajectories/index.md)逐条总结任务分工、实际协作与最终交付链，附全部710个决定、701份真实输入／原输出和完整工具参数／回执。原seq及hash可核对；9次生成前拒绝不补造输入全文或输出。逐轨迹抽取也纠正了旧派生统计：10条own轨迹的另一成员均有公开两组通过，9条有整体测试通过，原R与方法标签保持。

## v0.34 已结案：4/8完整成功，9B作为P2局部载体

北京时间2026-10-06 14:30:21全部闭合，8条记录均可信，无技术未知。9B与Devstral各完整成功2/4，成功覆盖根目标分别为2与1，因此按事前第二排序项选择9B；9B四槽1981827 token高于Devstral的1908379，不是因更省成本胜出。五份固定提交中四份内容通过，一份内容失败；三条未提交内容与过程仍未知。详见[完整运行报告](docs/experiments/software-local-feasibility-v034.md)／[机器汇总](docs/experiments/software-local-feasibility-v034.json)。

共380次决定、371次实际调用、3890206 token、63次run_tests，逐卡worker并集1.395206 GPU小时，排队不计GPU成本；新增优化步骤0。两模型完整common均恢复。新低领域负担目标与新呈现共同变化，不能将成功单独归因提示压缩；有限成功不是稳定能力认证或两类支持。

原合同、程序路线、窄输入核查和启动范围见[P0证据](docs/experiments/software-local-feasibility-v034-p0.md)、[冻结协议](docs/experiments/software-local-feasibility-v034-protocol.md)及[启动快照](docs/experiments/software-local-feasibility-v034-launch.md)。旧16槽和全部历史成绩保持。

## v0.33 已结案：同根目标S/T共16槽，完整交付0/16

北京时间2026-10-05 21:23:20全部闭合。9B和Devstral在相同ledger／settings根目标、相同团队总预算下完成S/T各两seed；每模型S/T均为0/4，八个配对均两侧未通过。16槽全部记录可信，无技术未知；6份固定提交均通过公开7项检查，但独立内容均未通过，另10条未提交且内容／过程保持未知。详见[完整实验报告](docs/experiments/software-paired-o1-v033-final.md)和[最终机器证据](docs/experiments/software-paired-o1-v033-final.json)。

原4条经过离线记录修复，与只接续的12条合为原16槽，没有重采或重新验收旧交付。共594次决定、575次实际模型调用、7,118,669 token、98次run_tests；本轮逐卡worker占用并集2.591725 GPU小时。所有common与学习／RNG保护通过，新增优化步骤为0。Devstral实际三次省略提交message均获受理，但未产生完整交付通过；13/16槽终止于token预算，不能据此断言扩大预算会成功。

按[原协议](docs/experiments/software-paired-o1-v033-protocol.md)的事前结束规则，没有新训练来源的局部团队载体，`support_collection_candidate=null`。单人也在相同根目标失败，不能将全零仅归因协作；未执行B/G/I或形成参数学习收益。后续方向为领域负担更小、仍保持真实API—消费者依赖和空任务表的新根目标，本报告未启动该后继。旧36槽与原无赢家结论不改，当前开发经历不进入训练。

[原启动快照](docs/experiments/software-paired-o1-v033-launch.md)、[原记录异常](docs/experiments/software-paired-o1-v033.md)、[修复接续协议](docs/experiments/software-paired-o1-v033-recovery-protocol.md)、[修复控制与启动记录](docs/experiments/software-paired-o1-v033-recovery-launch.md)和[接续自动终态](docs/experiments/software-paired-o1-v033-recovery.md)保存完整实施谱系。历史v0.30—v0.32的[GPU占用并集核算](docs/experiments/gpu-occupancy-v030-v032.md)独立保留，不混入本轮2.591725小时。

## v0.30—v0.32 已结案：36槽闭合，无合格入选组合

最后一个Devstral worker已于北京时间2026-10-05 00:54:47正常结束。原9B、SWE r2和Devstral v0.31各有12槽实际结果：API／修复／O1分别为9B **2/4、4/4、0/4**，SWE **0/4、0/4、0/4**，Devstral **3/4、1/4、0/4**。按原定每类至少2/4门槛，无合格候选；未启动经验分配训练。去重worker成本5.945 GPU小时，996次真实新采样，正式筛选零更新。[综合详细报告](docs/experiments/software-model-selection-v030-v032-final.md)与[机器数据](docs/experiments/software-model-selection-v030-v032-final.json)汇总逐槽成绩、版本谱系、失败机制、技术资格、成本和结论边界。

无参说明、原生错误首因、精确resident token预约和终态说明已修订；两旧SWE请求的真实tokenizer重算确认新预算可放行，但不代表工作改善。v0.32新GPU补验数值／反向与恢复通过，第三条工具选择未过操作门，故未启动新12槽。旧r2的0/12和全部历史失败保持，未宣称参数训练或分配收益。详见[终止审计](docs/experiments/software-termination-audit-v031r2.md)与[修复实测](docs/experiments/software-harness-recovery-v032-summary.md)。

此前SWE r2路径补验和原12槽记录保持：[路径修订协议](docs/experiments/software-path-recovery-v031r2-protocol.md)、[当时启动记录](docs/experiments/software-path-recovery-v031r2-launch.md)和[已结束运行报告](docs/experiments/software-path-recovery-v031r2.md)。新轮短补验继承原数值正证据，未重复近16K压力资格。

v0.31原生协议与密集模型重算修订记录继续保留：[旧trace GPU证明](docs/experiments/software-model-selection-v031-launch.md)、[CPU记录](docs/experiments/software-model-selection-v031-cpu.md)、[本轮协议](docs/experiments/software-model-selection-v031-protocol.md)、[数值设计](docs/design/dense-replay-v031.md)和[官方原生协议依据](docs/research/software-native-protocol-v031.md)。


## v0.30 模型与 O1 选型：9B已完成，两新模型修复加载记录后接续

最新进度：9B完成12槽，API2/4、修复4/4、O1 0/4；两个新模型均已下载完整，但旧尝试在零采样阶段写加载记录失败。现已修复set的JSON表示，8项定向恢复测试和Ruff通过，GPU5于20:27成功预约，SWE-Next于20:39从干净快照在GPU5进入真实资格，Devstral继续排队。原结果与失败成本保留，详见[恢复记录](docs/experiments/software-model-selection-v030-recovery.md)。以下首段为原启动阶段记录。

更新于2026-10-04。按[新审计](docs/reference/audit-v029-next-v030.md)实施[本轮协议](docs/experiments/software-model-selection-v030-protocol.md)：保留v0.29完整工作0/8、无有效支持、依约停止的结论，后续先验证共同模型载体的API使用、真实失败修复与可微更新能力。三个候选的监督队列已于北京时间2026-10-04 13:54启动：9B于13:59在GPU4开始运行，恢复原3/3状态后进入真实资格测试；14B与24B等待完整权重下载及校验。当前尚无正式开发筛选成绩或参数训练收益；后续按条件自动接续并在整批结束时更新[运行报告](docs/experiments/software-model-selection-v030.md)。[启动记录](docs/experiments/software-model-selection-v030-launch.md)保存冻结版本、计划和进程凭据。

新工作世界从共同根目标和空任务表开始，成员自行形成、修订任务、责任与依赖；公开反馈分别呈现上游回归、consumer正常路径、成员自测和未测部分。[六个新开发合同](examples/software-sources-v030/README.md)复用一个固定Marshmallow仓库，分为2个API正常路径、2个真实故障修复和2个双成员O1根目标案例。它们永远属于模型／接口开发池，不用于参数训练、贡献估计或独立确认；不是六个独立仓库，也不重复旧sqlparse同题窗口。

候选固定为当前9B端点、SWE-Next-14B和Devstral-Small-2507，最多6案例×2seed×3模型＝36条正式筛选经历，三类成绩分别报告。每臂先经过最多4次原生技术诊断、1次可逆诊断更新和1次更新后单调用回流；保持原概率门及全部实际token，训练就绪还要求真实近16K序列完整反传。诊断后完整恢复共同actor／critic／两个optimizer／RNG，筛选不更新参数；未通过资格或全部候选不合格均按协议结束，不因低分增加候选或补采。

源码参考解、坏控制、O1生命周期和一阶分配已做CPU核验，[最终集成控制](docs/experiments/software-model-selection-v030-cpu.md)71项通过且Ruff通过；[原生模板资格](docs/experiments/software-native-templates-v030.md)的18个模型／案例组合、72次脚本化SDK请求全部通过，真实模型调用为0。CPU小模型的真实反传与恢复控制、脚本化规则执行、候选真实模型资格和软件工作成绩分别记账。新[一阶数学修订](docs/design/experience-allocation-v030.md)采用对数N、显式历史／覆盖双锚，并分开G-raw、G-lift与I-P；本地未取得完整V1.3原文，只声明可见一阶条款的实现，本轮不执行分配效果实验。

[候选来源与模型研究](docs/research/software-model-candidates-v030.md)记录固定revision、许可和有限重合检查；[旧27B清理记录](docs/operations/model-27b-cleanup-2026-10-04.md)记录已删除的权重、专属缓存与探针，合计约51.75GiB分配块，9B及历史实验、检查点均保留。[当前研究入口](docs/research/id-vtdo.md)汇总现状与回到同模型B／G-raw／I-P比较的条件。

## v0.29 新来源首窗已结案：完整工作0/8，无配置更新

[详细结案报告](docs/experiments/software-allocation-v029-final.md)：同一sqlparse情境、固定A先手的8个预登记seed全部可评，7槽有固定交付但consumer失败、1槽无固定交付，完整工作0/8。七份固定成果的库API和所选上游回归均通过，consumer均把Statement当Comparison而提前异常。一次交付后的成员自测实际暴露该错误，但预算内未修复；不能把全部测试绿色或模型自述扩大为任务通过。

两成员各M=8、n+=0、v=0，无可配置支持，按[冻结协议](docs/experiments/software-allocation-v029-protocol.md)结束。没有B/G/I试训、正式更新、schema开发、TextFSM确认或后继工作；actor/critic累计仍为3/3，本轮未得到ID-VTDO效果结果。478次真实响应和全部失败原件保留，详见[结案机器账](docs/experiments/software-allocation-v029-summary.json)。

北京时间10月4日04:28全部结束，实际使用GPU2一个owner，worker占用1.783123 GPU小时，原进程已退出。新来源、过程Mapper、实际token学习桥接及[36项CPU检查](docs/experiments/software-allocation-v029-qualification.md)与真实模型结果分别记录；[启动快照](docs/experiments/software-allocation-v029-launch.md)和[自动终态报告](docs/experiments/software-allocation-v029.md)保留原状态，不把等待记录误作当前运行状态。

## v0.28 动态职责修订与后续软件实验

按[10月3日审计](docs/reference/audit-v027-next-v028.md)实施[新协议](docs/software-allocation-v028-plan.md)：补编辑前消息、转交通知与归还、等待唤醒及有界阻塞。稳定成员自主承担预定义子任务，不声称完整任务分解。新Mapper以固定交付净定义及实际输入/验证关系分类，撤销或无关注释不制造第二类。

阶段1为2情境×2先手×2seed共8条9B开发经历，冻结参数、零更新；生成前原请求、SDK流、版本、独立验收与中断全部保存。[原运行记录](docs/experiments/software-development-v028.md)给出实际等待/启动/终态，未启动不补零。该轮恢复按当时指令仅在GPU5排队、单实例运行，原等待截止为北京时间2026-10-06 00:00；这不是当前v0.30的GPU范围。原运行与[修复恢复轮](docs/experiments/software-development-v028-context-repair.md)已于10月3日19:44结束：8槽全部可评，4通过/4未交付，GPU5已释放；原异常attempt保留，新旧接口结果仅作状态总账，详见[恢复运行报告](docs/experiments/software-development-v028-recovery.md)。 完整协议、九次尝试、故障与成本汇总见[本轮实验报告](docs/experiments/software-development-v028-summary.md)。

[SWE-smith来源阶段](docs/experiments/software-sources-v028.md)已取得3个整仓分用途的可执行任务：sqlparse训练、schema贡献开发、TextFSM独立确认，已实跑缺陷/修复及联合依赖控制。程序结果、开发模型工作和B/G/I效果分开；现有配置器登记为单窗口线性N/基础锚变体，并区分坐标斜率与b中心化C。

## v0.27 转向软件协作中的在线经验分配

按[10月2日审计](docs/reference/audit-v026-next-software-v027.md)完成[协议修订](docs/software-allocation-v027-plan.md)：保留世界内核、受管OpenHands SDK和共享学习器，主线改为模型自行分工、代码工作与集成，再比较基础B、一般成员—轨迹重加权G和结构化成员配置I的独立更新后表现。零售SQL保留历史结果与迁移控制，不再优先扩建。

本次新增两成员私有代码副本、轻量任务板、固定补丁与真实三方集成；软件工作证据接入原始成员投影。[通用配置器](docs/design/experience-allocation-v027.md)支持多情境、多成员、多类别、完整配对有限差分C、支持覆盖N及双KL锚，试训和正式配置都进入原actor损失。原始分母、critic与可信失败残余保持独立；接口开发资产即使删掉附加标签也不能进入训练。

[实施与验证报告](docs/experiments/software-alignment-v027.md)区分真实CPU代码执行、受控SDK响应、小模型反向控制和研究效果。已有Marshmallow仅用于接口开发；[SWE-smith来源方案](docs/research/software-sources-v027.md)完成用途和谱系准入，实际任务、环境与新运行预算尚未冻结。尚未运行9B软件采集、B/G/I效果比较或新GPU队列，不继承v0.26资源上限。[当前理论入口](docs/research/id-vtdo.md)已重组，旧V1与历史阶段[原文归档](docs/research/id-vtdo-v1-through-v026.md)。

## v0.26 相互依赖载体验证已结案：完整职责0/16

[本轮详细报告](docs/experiments/collaboration-v026-final.md)：四情境×两通信条件×两次固定seed的16个逻辑槽经恢复全部可评分，normal与single_pass完整职责均0/8、均分均0。共17次实际业务尝试，含1次原中断；[原R2](docs/experiments/collaboration-v026-c1-r2.md)的完整主比较仍未知，[恢复描述性结果](docs/experiments/collaboration-v026-c1-recovered.md)不覆盖原缺失。未执行训练更新，完整状态从旧3/3恢复；没有学习或配置算法收益结论。

[业务附录](docs/experiments/collaboration-v026-work-analysis.md)区分局部成果与完整合同：恢复后16槽的源端6次SQL执行成功，其中2份固定提交的表内容与单位正确，但类型和显式元数据依赖仍不合格；消费端成功构建0次、提交0次，未形成双向闭环。[C0审计](docs/experiments/collaboration-v026-c0.md)和[CPU资格](docs/experiments/collaboration-v026-qualification.md)分别保留；12条程序正路径通过不等于真实模型成功，CPU最小上下文余量仅4 token。

北京时间10月1日21:47:36全部模型结束，含两次加载失败与一次显存保护中断累计 **2.468925 GPU小时**。用户授权的累计预算为8 GPU小时、显存保护为80GiB；本轮未触发时间预算停止。[资源附录](docs/experiments/collaboration-v026-resource-analysis.md)保留恢复、末态证明缺失及退出核验，[精简结案数据](docs/experiments/collaboration-v026-summary.json)提供分母与证据摘要。C2新支持、C3配置对照及额外Q=B更新均未启动。

## v0.25 当前支持与更新后工作已结案

[本轮详细报告](docs/experiments/composition-pilot-v025-final.md)覆盖原采集、R1整窗重算和R2评价恢复：16条当前策略联合经历中只有1条完整有效主动交接，未达到每类至少2条的配置支持门；因此实际保持Q=B，没有运行非单位权重贡献探测或正式配置。R1完成283/283决定和92010自身输出token的一次actor/critic更新，完整状态累计由2/2变为3/3。

R2独立确认12/12均可评分，完整职责2/12（16.7%）；成功分别为正确初稿核准和数值不变维护，不能称作新修复。2个新后继均可评分、完整职责0/2，没有额外更新。没有这些确认情境的更新前配对端点，所以参数学习收益和ID-VTDO配置增量均未估计，不能与v0.24另一批材料上的3/12直接相减。

原单次资源查询失败、R1确认的系统临时目录磁盘故障及其成本完整保留；R2把临时目录迁到数据卷，沿用原模型/世界/评分代码完成后续工作。北京时间9月30日14:56:38全部阶段结束，本轮含两次中断累计26.524491 GPU小时。[精简结案数据](docs/experiments/composition-pilot-v025-summary.json)、[工作详析](docs/experiments/composition-v025-work-analysis.md)、[训练与支持详析](docs/experiments/composition-v025-training-analysis.md)和[资源附录](docs/experiments/composition-v025-resource-analysis.md)给出逐项证据。

[原方案](docs/domain-collaboration-v025-plan.md)、[分项程序准入](docs/experiments/retail-work-v025-qualification.md)、[原停止记录](docs/experiments/composition-v025-stop-note.md)、[R1恢复](docs/domain-collaboration-v025-r1-plan.md)和[R2仅评价恢复](docs/domain-collaboration-v025-r2-plan.md)保留历史边界。三份自动终态报告均原样归档，不将原失败改写为正常完成。

原支持窗口16条经历可通过[含成员协作有向图的HTML审阅页](docs/reviews/v025-joint-experiences/index.html)、[中文导读](docs/reviews/v025-joint-experiences/reading-notes.md)与[离线ZIP](docs/reviews/v025-joint-experiences.zip)查看。报告工作仅只读整理已有证据，未新开模型实验。

## v0.24 MC／交接RTG对照已结案：MC出现有限工作改善

[本轮完整报告](docs/experiments/credit-pilot-v024-final.md)：54个新episode全部闭合，MC与Handoff-RTG各完成两次actor/critic更新，θ0/MC/RTG评价各12/12已知。完整职责分别为0/12、3/12、0/12；预定主比较RTG−MC为−0.25，MC相对θ0为+0.25。MC的三个成功包括一次新正确交付、同一正确初稿B情境的两次独立核准；不将后两者称为修复，也不将单训练seed结果推广为稳定总体优势。

共同D0来自本次θ0，两个分支的完整状态恢复与同轨迹消费证明通过；第二窗各自新采。[训练信用分析](docs/experiments/credit-pilot-v024-training-analysis.md)与[工作成果详表](docs/experiments/credit-pilot-v024-work-analysis.md)区分目标变化、局部成果和完整职责。两方法三端点维护完整职责均0/4；RTG有局部内容改正，但没有完整职责成功。

北京时间9月29日07:32全部模型阶段结束，累计19.408172 GPU小时、墙钟11.130216小时。RTG训练有同卡竞争，耗时差不能直接解释为方法效率差；原模型进程均已退出。[精简结案数据](docs/experiments/credit-pilot-v024-summary.json)及[自动原始汇总](docs/experiments/credit-pilot-v024.json)保留证据、56次本地上下文拒绝和全部成本。外部九例、144例后继与ID-VTDO干预未启动；[原计划](docs/domain-collaboration-v024-plan.md)、[启动快照](docs/experiments/credit-pilot-v024-launch.md)和旧v0.23结果保留。

## v0.23 四窗Q=B学习已结案：未见完整职责改善

[本轮完整报告](docs/experiments/learning-pilot-v023.md)：24个训练episode全部完成，actor/critic各更新4次；内部终评24/24、外部初末6/6完成。内部初评在原2.5小时门停止，仅19/24闭合，因此预定完整主点估计未知。19个已知配对完整职责1/19→0/19，全部24个终评均未完整完成职责；外部完整职责0/3→0/3，没有工作改善证据。

训练已出现一次对继承正确产物的独立核准，以及一次正确构建但未交付；没有成功修复正例。外部评分需区分产物检查、实际验证和最终声明，公开缺失数值规则仍有解释限制。资源累计21.890127GPU小时，所有模型进程已结束；原失败、缺失和评分保留。[精简结案数据](docs/experiments/learning-pilot-v023-summary.json)及[自动原始汇总](docs/experiments/learning-pilot-v023.json)可核对；新增报告分析未运行模型或评分。144例及ID-VTDO干预未启动。

## v0.22 可微路径与真实更新桥接

[本轮完整报告](docs/experiments/domain-v022.md)：函数式状态候选通过小模型梯度控制、三条9B实际反向及原概率门；公开复核合同已修正，6个新同源情境×两种呈现的完整职责均为0/6，没有呈现收益证据。原四片段B1在整窗时限停止；保留失败后，R1从原完整快照恢复同一24决策窗口，完成一次actor/critic更新，再由新策略执行两段新联合片段（0.2／0，均未完整完成职责）。这是新组合的工作—更新—再次工作接通，尚不能证明能力提升。

N1/W1准备后在GPU2/3并行，B1及R1使用GPU2；全部已结束，含失败与重算共1.602136 GPU小时，模型网络API调用0。指定TeamBench D2修订变体通过实际OS角色隔离和程序控制，外部模型成绩仍未产生。[阶段计划](docs/domain-collaboration-v022-plan.md)与[机器账](docs/experiments/domain-v022.json)分开保留数值资格、工作结果、更新和外部入口；144例pilot与ID-VTDO干预未启动。


## v0.21 数值／工作／任务三线修订

[本轮报告](docs/experiments/domain-v021.md)：N缓存重演与原采样概率逐项一致，完整有图／无图前向相同但仍未通过原训练数值门；独立E六例全部可评，分数1／0.4／0／0.25／0.2／0，仅一例完整完成职责，A/B尚未完整完成。新N/E共用GPU4约20.3分钟，0反向／更新／模型API，已结束释放。A/B合同及CPU正反控制已接通；TeamBench显式D2修复变体通过程序控制，角色隔离与外部模型入口仍未准入。[新方案](docs/domain-collaboration-v021-plan.md)保留四种资格分离，旧P1不回填，144例学习不自动启动。


## v0.20 同领域协作研究（P0完成，P1数值门未通过）

按[新审计方案](docs/domain-collaboration-v020-plan.md)，当前目标收敛到数据分析与数据工程协作；一个共享模型顺序服务独立角色会话。新增真实BF16基座/FP32 LoRA与概率归约配置，单常驻、无prefix或采样副本。用户仅恢复最多1 GPU小时的9B单卡P1，原27B双副本及144例后继不自动启动。来源/谱系和有限CPU准入与P1分别记录；[结构化后继方案](examples/id-vtdo-v20/study-proposal.json)明确不可执行，尚未产生基础学习或ID-VTDO增量结论。

[本轮实验报告](docs/experiments/domain-collaboration-v020.md)：真实来源3例33项CPU控制通过；两种9B单卡配置各在首条自身概率门停止，合计92.691 GPU秒，0业务/反向/更新，未启动144例后继。原数据、FP32 head的有限作用及资源竞争均分别归档。


**面向 ID-VTDO 的软件协作与在线经验分配研究环境。** ProWorkSim 提供持续世界、局部工具与可核验联合经历；模型选择分工、调度与执行，算法配置当前经历的训练权重，检验更新后团队相对基础分配和一般重加权的独立工作增量。世界运行、基础学习和分配收益分别验证。

[当前研究设计与实现状态](docs/research/id-vtdo.md)是研究入口；[v0.19 吞吐计划](docs/throughput-v019-plan.md)等历史实现和[v0.15 原线](docs/learning-v015-plan.md)独立终态继续保留。历史Q=B基础学习、旧H1和v0.26结论不重判。v0.27的新配置比较须使用相同完整学习状态、同批当前经历与独立确认；无可配置支持时停止本次有限研究，不自动追加无对照训练。

WorldCore管理权限、版本、采用、工作义务和问题处理；工作人员决定业务动作；场景控制器执行预声明事件。机构接受、内容正确、未知、服务故障和训练奖励分别记录。

## v0.19 执行吞吐优化（GPU 后续实验已暂停）

[本轮正式实验报告](docs/experiments/round-v019-final.md)汇总审计修订、原H1终态、两候选完整请求控制、失败与成本，并明确暂停后未完成事项；[机器记录](docs/experiments/round-v019-final.json)保留派生数值及原证据SHA。

[优化计划](docs/throughput-v019-plan.md)保留原业务预算、概率门和唯一共享学习器，新增显式 FP32/high 执行配置、精确 token 前缀缓存及独立世界双副本采集。副本只加载真实当前 actor 快照，不构造 critic/optimizer；整个窗口闭合并核验后才允许父进程更新。原 H1 不切换配置，尚未开始的 v0.18 后继等待进程已实际停止。

开发阶段9B两条真实请求的64输出诊断中，high使延迟约从10.8/17.1秒降到4.8/7.0秒；长请求进一步暴露旧Math-GQA的反向内存问题，新candidate已改用项目既有explicit-KV efficient-only路径。原数值门保留，真实长输出/反向与相应副本数的验收仍分别记录，不能将局部通过称为完整容量或学习收益。见[优化实验](docs/experiments/throughput-v019.md)。

原H1已在原冻结环境完成48/48已知评分，按预定完整责任优先规则选择 **Qwen3.8-27B＋OpenHands SDK**；这不是修复环境的完整四臂排名，也不是按均分最大化选择。[终态报告](docs/experiments/harness-v019-original-H1.md)保留5次NOT误拒、逐臂成本与缺失。正式学习初末均用同一新执行配置，118例主pilot仍为Q=B。

9B、27B均已完成原3条请求、2048输出上限下的两卡概率与真实反向控制。用户因资源需求于2026-09-27暂停后续路线，GPU等待配置已撤下，未启动新队列等待进程、27B双副本验证、迁移、主pilot或四项目评价。[暂停记录](docs/experiments/throughput-v019-withdrawal.json)保留未部署边界；已有代码、原H1与性能结果保留，不自动改跑其他模型。当前容量结论限于已测请求，尚无本轮学习收益结论。

## v0.18 执行器修订、交叉复核与基础学习（机制保留，未启动后继由v0.19接续）

[实验报告](docs/experiments/harness-v018.md)记录真实 WorldCore/DuckDB 对照与 SDK 控制。已窄修合法 `NOT (...)` 被当函数拒绝的问题；四项目将终止、记录可信性与独立可评分开，可信格式失败保留已知业务结果。同一来源/口径下实际准备正确、错票数、错金额三类固定提交，解除旧复核目录的确定性关联；18 个真实准备世界通过独立内容检查，没有将标签提供给模型。

原 H1 源和 48 个槽保持，旧后继在尚未启动模型时已实际停止。新阶段将原 H1 选择限定为旧环境下的候选，修复环境确认并入 8 例实际迁移；迁移通过后 fresh 开始 **64 训练＋27 初始评价＋27 最终评价＝118 例**，四任务主效用各占 1/4。四项目静态/变更各 2 例另行评价。这些预算不代表已完成模型样本；实际进程与终态见报告。

主 pilot 每情境当窗最多 2 条、每类支持门槛 2，最多只有 1 类达标，组成自由度为 0。独立的两联合情境各 8 次计划必须绑定完成后 pilot 的最终权重；它只测支持，不执行 ID-VTDO 配置干预。

## v0.17 组合比较与四项目评价（历史协议，原 H1 已收口）

[实验报告](docs/experiments/harness-v017.md)记录了来源选择指令与两级格式反馈修订。原S1已经全部结束；27B有14个OOM未知，旧选型及后继准确停止，未填零。该阶段新H1单独固定9B两卡/27B四卡，两条长请求容量通过后实际启动48例比较；当时尚无最终选择，其后终态见v0.19。

原后继的 112 例 pilot 尚未开始，已在 v0.18 明确替换为上述 118 例协议，不回写本阶段记录。四项目正式评价已能拒绝共同错误而差额为零等负例；其模型采集后汇总缺陷及修订见 v0.18。

## v0.16 SDK 工作人员与独立实验（历史阶段）

[实验报告](docs/experiments/harness-v016.md)记录了真实 OpenHands Software Agent SDK 1.49.6、角色私有工作支持、受管版本编辑与原始模型 token 的接入。独立六情境来自新 UCI 实体；四项目已通过两版合同与混合版本错误的 CPU 见证。

真实 9B H0 已完成3例、33次生成、0次参数更新：接口校准接通；实现任务正确构建但未提交（R=0.5）；双成员未完成交接（R=0）。该阶段尚无 harness 收益比较，H1 当时为不可直接执行的规划；其后实际启动见 v0.17，后继边界修订见 v0.18。完整失败、资源、SDK表示修订与协议描述勘误均保留。

## v0.15 真实来源与候选模型实验（已结案）

[实验报告](docs/experiments/learning-v015.md)区分真实来源准入、模型接口、开发筛选和未执行的学习阶段。UCI Online Retail已进入可实际编辑SQL、构建、固定提交和独立复核的世界；Marshmallow已具备隔离代码工作与父进程独立验收，原验收绕过反例保留。

旧7B完成36例、完整责任0例；修正EOS后的9B完成36例、完整责任3例。27B全部36次尝试结束，其中14例因CUDA OOM不可评，22个已知结果中完整责任11例；全批评分不完整，旧选择器及N0/N1后继准确停止。旧错误EOS运行仍排除比较。[结案证据](docs/experiments/v017-original-s1-closure.md)保留未知、成本和逐事实重复结果；不能宣称完整排名或学习收益。

## v0.14 工作学习与数值修订

[实验报告](docs/experiments/learning-v014.md)记录了新的显式事实/持有者/规则任务、工具返回与上下文对照、分组真梯度诊断，以及同终局合同的 MC/联合 RTG。E0 六例在12k下消除了当组上下文停点，业务回报仍未改变；局部返回压缩没有减少总体token消耗。

正式两条件各3seed原计划744例，实际闭合264例；六个运行均在预设概率门停止，actor/critic各完成3次更新，480例未启动。最终评价缺失，**尚不能判断工作学习收益或MC/RTG优劣**。旧失败不填零或补采，当前多方法支持与单岗位交接分别报告。

[数值修订](docs/learning-v014-numeric-repair.md)复现了六个失败点，并验证完整FP32显著减小这些缓存/整序列概率差。新入口默认 `matmul_precision=highest`；显式high旧协议及历史冻结结果保留。新精度四例容量已完成，行为/反向各41项核验通过；该结果与原正式失败对照分开，不将数值稳定性当作学习收益。当前仍只有一个构造SQL来源家族。

- [工作任务与显式因子](docs/design/learning-work-v014.md)
- [公开呈现与确切检索](docs/design/work-presentation-v014.md)
- [时间信用、实际梯度与评价保护](docs/online-credit-v014.md)
- [冻结协议](examples/learning-v14/)

新精度有限运行示例（输出目录必须不存在）：

```bash
PYTHONPATH=src CUDA_VISIBLE_DEVICES=0 .train-venv/bin/python scripts/online_learning_v013.py \
  --protocol examples/learning-v14/capacity-highest12.json \
  --model /absolute/Qwen2.5-7B-Instruct \
  --weight-manifest /absolute/qwen-weights.json \
  --output runs/learning-capacity-new
```

## v0.13 历史在线工作与训练

严格复现历史结果应使用报告中的冻结提交；当前入口对未指定精度的新协议默认使用highest，不能把当前重新运行视作原数值协议。

[实验报告](docs/experiments/online-v013.md)区分接口对照、开发故障、正式在线更新和冻结新事实评价，全部失败保留。本轮真实Qwen已完成两次共享actor/critic更新；初始与最终各8例评测的回报逐项相同（平均均0.3），尚无工作成果提升证据。[冻结协议](examples/online-work-v13/)包括四种等份额短任务、两轮基础RL、初始/最终模型的单岗位与团队评测。当前只有一个development来源家族，内部锁定事实不等于独立来源泛化。

- [公开工作接口](docs/work-interface-v013.md)：按别名/确切版本读取拆分，完整公开schema，角色工具集合与可追溯观察压缩；真实拒绝不修答案。
- [短任务及奖励](docs/online-work-v013.md)：交接、实现、复核、完整链，真实准备前缀排除于当前目标动作/奖励，按一次工作成果计分。
- [共享在线训练器](docs/online-learning-v013.md)：单actor/LoRA/optimizer、独立critic，真实token概率核验，全成员同步更新、清KV；无信号明确零步。
- [在线窗口合同](docs/online-window-contract-v013.md)：当前权重/情境/协议绑定，原始分母、未知与基础mask分开，无支持不阻断Q=B。

实际训练使用独立.train-venv（Torch/Transformers/PEFT及项目openpyxl、固定duckdb1.5.5均需安装）。完整基座文件manifest校验、单卡FP32与数值profile按协议执行；本轮使用A100 80GB，其他显存配置尚未验证；运行前选择有容量的GPU，代码不会终止其他任务。以下输出目录必须不存在：

```bash
PYTHONPATH=src CUDA_VISIBLE_DEVICES=3 .train-venv/bin/python scripts/online_learning_v013.py \
  --protocol examples/online-work-v13/o1-online.json \
  --model /absolute/Qwen2.5-7B-Instruct \
  --weight-manifest /absolute/qwen-weights.json \
  --output runs/online-new
```

冻结评测改用`o2-evaluate.json`；不带restore使用初始actor，带`--restore-checkpoint runs/online-new/online/window-1/checkpoint`恢复完整最终共同状态，使用新的output。evaluate完全跳过学习前向/反向/概率复算。resident_direct为进程内真实模型计算，网络HTTP=0，原attempt字段名不代表HTTP。

## v0.12 历史预检结果

新增三名真实模型工作人员的手动信息交接、联合经历与完整成员投影、三值工作有效性、支持统计和多轮PPO准入。详见[实验报告](docs/experiments/id-vtdo-v012.md)和[冻结配置目录](examples/id-vtdo-v12/README.md)。

- 规则见证13条、73/73项判据通过，证明有限工作链与两种交接方式可行。
- D0的16段接口比较中，两后端均未通过跨报告/SQL的预声明完整工作门槛。
- DeepSeek的16条三成员联合经历中，V=true有3条，分属不同情境；缺实际token IDs/行为概率，本批无可训练actor支持；也不跨后端补Qwen支持。
- 原Qwen队列中断后，另冻新数值路径与公开合同，完成16条本地联合经历、952次实际响应，全部为可评零奖励。两批不合并，原失败不回填。
- 完整多轮PPO配方与CPU的Q=B损失/梯度/优化器恒等核验已建立；本轮未执行真实模型更新，D4–D5贡献调权和学习收益未建立。

以下单角色API示例保留原入口配置；历史v0.12三角色采集、只读物化与训练准入方式见该目录及[模型接口](docs/model-interface-v012.md)、[联合经历合同](docs/team-rollouts-v012.md)、[多轮PPO合同](docs/multiturn-ppo-v012.md)。

## 安装与真实模型运行

需要 Python 3.11+；DeepSeek密钥放在`.env`的`DEEPSEEK_API_KEY`，密钥不进入检查点或提交。

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'

.venv/bin/proworksim scenario-build runs/model-report-demo --spec examples/model-v11/report-deepseek.json
.venv/bin/proworksim staff-run runs/model-report-demo --output runs/model-report-demo.json
.venv/bin/proworksim episode-assess runs/model-report-demo --experience runs/model-report-demo.json --output runs/model-report-grade.json
```

使用新世界目录及世界目录外的新输出文件。模型通过真实公开工具读写、采用、提交和回应，不由规则策略补答案。模板的有限输出语法与字段约束公开给角色。调用、失败、重试、usage和真实动作分开保存；单动作JSON不合规会保留并停止，不猜测修正。

[模型配置与本地服务](examples/model-v11/README.md)提供两个单角色API示例及冻结实验协议。每角色有决策、attempt、token、请求大小和金额上限，可能在名义120次决策之前停止。latest_observation仅从实际HTTP请求筛除旧观察，完整经历不删改，选择过程可核对。

## 可执行公开项目群

将上例spec替换为`examples/model-v11/sql-deepseek.json`，可让DeepSeek承担P1 SQL指标工作，其余角色固定。纯规则可行链使用：

```bash
.venv/bin/proworksim scenario-build runs/sql-rule-demo --spec examples/public-projects-v11/dynamic.json
.venv/bin/proworksim staff-run runs/sql-rule-demo --output runs/sql-rule-demo.json
```

P0准备数据，P1经营指标与P2客户分析协调客户／月份粒度，P3汇合核验。SQL、配置、构建结果及执行错误形成真实世界版本；SQL查询使用当前工作采用的确切共享版本。复制结果或篡改项目自测不能替代独立业务评价。

来源为固定版本的官方`jaffle_shop_duckdb`虚构数据；新增组织流程属于研究设计。当前使用受限DuckDB执行，不宣称完整dbt、生产CI或任意终端沙箱。[公开项目说明](examples/public-projects-v11/README.md)列出来源、权限、SQL范围与资源限制。

## 历史评价、继续与奖励

每次staff-run保存可读的起止快照、原经历区间、责任工作、确切提交/产物和终止原因。`episode-assess`只评价该段结束时刻；`world-assess`另查当前进度。后来完成的工作不能回填旧episode。

`staff-run --max-opportunities N`可在完整行动后截断；随后用`--checkpoint 上次输出`及新output继续，生成另一个有父子关系的episode。声明的真实准备前缀单列，不伪造历史。模型done、等待、场景边界、机构接受和内容通过是不同事实。

RewardSpec可通过`episode-assess --reward-spec 文件.json`显式启用。原分项评价保留；真实可评失败为0，未知依据、评价故障或服务重试耗尽等导致不可评的故障没有可训练奖励，不能混作0。重复批准、发布或消息数量没有正奖励。

## v0.11 历史实验结果与边界

v0.11阶段完成36个真实单模型开发episode，另单列原协议pilot、双模型协作、公开项目和接口校准；失败全部保留。

- **36个目标奖励均为0。**DeepSeek的2次制度completed仍未通过独立质量合同；其余为预算／格式失败。Qwen18次均在当前单JSON协议下格式失败。
- 公开项目模型试跑已实际改SQL、运行构建和查询，并根据SQL错误再次修改；完整交付及后继工作仍有失败，不能称可靠完成。
- 规则机制：条件范围7/7、历史边界14/14、四项目SQL58/58、奖励反例21/21。
- 第一冻结完整测试643项通过；第二冻结675项通过，Ruff通过。后续窄补修与数值诊断分别记录，不倒填旧结果。
- 首决策训练保留两次未更新的失败尝试；修订后用原3条零奖励轨迹完成1次LoRA更新、保存与重载。独立adapter接入试跑仍格式失败，未测得学习收益。

[详细实验报告](docs/experiments/model-executable-v011.md)区分规则结果、真实模型、接口修订及训练证据；[实施计划](docs/model-executable-v011-plan.md)、[模块设计](docs/model-executable-v011.md)、[模型协议](docs/model-policy-v011.md)和[首决策训练范围](docs/first-decision-rl-v011.md)给出具体合同。

```bash
.venv/bin/python scripts/condition_scope_experiment_v011.py --output runs/conditions-new
.venv/bin/python scripts/episode_boundary_experiment_v011.py --output runs/boundary-new
.venv/bin/python scripts/executable_project_experiment.py --output runs/sql-new --workers 3
.venv/bin/python scripts/reward_contract_experiment_v011.py --output runs/reward-new --executable-episode runs/sql-new/tests_tampered/episode
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check src tests scripts
```

Git保存协议与紧凑证据，完整世界、实际模型请求/响应和检查点保留在服务器runs。仍是有限模板、单一来源家族、单写者及完整行动边界；历史144次主批及正式ID-VTDO学习收益对照尚未执行。当前各阶段的已完成与进行中结果以对应版本报告为准。

## 历史与语义

核心世界格式沿用world-core-v0.9，模块分别版本化；旧世界不静默迁移。原经营单模板仍保留自身0.5格式入口。以新版实现为准，旧冻结结果仅作各自范围的历史证据。

- [核心语义](CORE_SEMANTICS.md)、[行动合同](ACTION_CONTRACTS.md)、[状态归属](STATE_OWNERSHIP.md)
- [当前ID-VTDO审计](docs/reference/id-vtdo-audit-v011.md)、[v0.11依据审计](docs/reference/model-executable-audit.md)
- [v0.10模块实验](docs/experiments/platform-modules-v010.md)
- [v0.9双模板实验](docs/experiments/template-expansion-v09.md)
- [v0.8持续工作](docs/continuous-work-v08.md)、[v0.7工作能力](docs/work-capabilities-v07.md)
- [v0.6多项目世界](docs/world-core-v06.md)、[v0.5状态一致性](docs/state-consistency-v05.md)
- [原始设计](docs/reference/design-v0.1.md)
