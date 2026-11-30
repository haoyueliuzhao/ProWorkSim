# 仓库级 Coding Benchmark 与 Baseline 准备报告

2026-11-30。本批按调研末尾的实验矩阵接入五套核心基准，另为原版 CAID 准备 Commit0。已在服务器本地落盘任务与固定版本的源码，建立项目私有依赖环境；23 项离线检查和一次 Verified 容器补丁导出通过。模型 API 调用 0 次，费用 0 元。数据、软件安装与一次配置检查均不代表正式实验成绩。[验收回执](../../artifacts/coding-comparison-20261130/preparation.json) · [数据版本、源码提交及目录](../../config/coding-comparison/sources.json)

## 本地有哪些任务

| 基准 | 实际取得 | 本机验证 |
| --- | --- | --- |
| SWE-bench Verified | 500 题、12 个仓库 | 新任务表与已有冻结记录的 500 个 ID、代码基线、问题、参考补丁、测试补丁一致；500 个修订镜像按配置摘要命中项目专用 Docker 缓存 |
| SWE-bench Pro V2 | 642 题、11 个仓库；Python 237、Go 256、JS 145、TS 4 | 单独导出 237 道 Python 题；642 个官方 Harbor 任务目录与任务表 ID 一致，按上游 SHA256SUMS 核对任务文件 |
| FeatureBench | full 200 题、24 个仓库 | 官方推理入口与评分入口离线读取同一固定文件，ID 全部一致；166 题 Level 1、34 题 Level 2 |
| CooperBench | 652 个功能对，来自 30 项仓库任务、12 个仓库 | 按官方 all 题单逐对读取两份功能要求并检查对应测试补丁；solo、coop、team 保留官方语义 |
| AsynCodeBench | v0.4.2，19 项任务、52 条依赖 | 官方 release index 校验通过；在 cachetools 示例上分别 dry-run 单人、串行专家、异步独立工作区、CAID 型管理者及在线管理者五种协议 |
| Commit0（CAID 补充） | 54 个库的官方任务表 | 已转成 CAID 原生磁盘格式，原版任务加载器实际读取了 minitorch；库镜像和工作区按题另计 |

**Verified 有一处影响历史对照的版本差异。** 解析测试清单后，所有 FAIL_TO_PASS 都一致；新版 PASS_TO_PASS 为 Astropy-7606 增加 1 项、Django-10097 增加 5 项。新面板已单独锁定。涉及这两题的旧分数若用于严格配对，应先统一评分版本。Pro V2 使用官方 default/test 与 v2 评分器；v1 的 731 题不进入此面板。[Verified 数据源](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) · [Pro V2 官方版本与评分协议](https://github.com/scaleapi/SWE-bench_Pro-os/tree/66f92766bba642462d4bbe5479e83f91f9211862/v2)

本地缓存根目录为 `runs/benchmark-intake-20261130/`。三个主基准完整任务表位于 `datasets/`；提供给求解器的精简数据位于 `public/<基准>/test.jsonl`，其中 `public/pro-v2-python/` 为 Python 子集。CooperBench 的功能对索引供调度器使用；各成员的输入由官方协作协议生成。AsynCodeBench 的任务、依赖、权限和评分元数据在 `src/asyncodebench/manifests/release/v0.4/`；正式评分侧持有检查器。各仓库基线、评测资料与求解器工作区应独立放置。[FeatureBench](https://github.com/LiberCoders/FeatureBench) · [CooperBench](https://github.com/cooperbench/CooperBench) · [AsynCodeBench](https://github.com/KaituoZhang/AsynCodeBench)

## Baseline 配置与就绪程度

统一模型候选为 DeepSeek Flash 非思考，直连官方服务，团队总预算目标为每题 500 万输入加输出 token。Chat Completions 侧显式设置 `thinking.type=disabled`；Duo 的 Responses 配置使用 `reasoning_effort=none`。模型搜索工具未纳入配置。正式比较还须逐方法核对发出的实际请求、任务容器出网和统一总账，尤其是摘要、候选生成、复核和搜索分支。外部方法按各基准官方评分；ProWorkSim 内部另记合法交付。[实验配置与方法矩阵](../../config/coding-comparison/panel.json) · [DeepSeek 思考模式参数](https://api-docs.deepseek.com/guides/thinking_mode/)

| 方法 | 已配置、已验证 | 正式评测前的边界 |
| --- | --- | --- |
| OpenHands 单 Agent | 复用项目已验证的非思考原生 REF；FeatureBench 已配置 OpenHands 入口。内部 S1 单列 | 新基准的真实任务镜像与原生推理入口尚需联合验证；历史结束的批次不重启 |
| mini-SWE-agent | 官方模型对象成功加载 Flash 配置和 500 道公开题；在真实 Astropy 禁网镜像中，用两步脚本动作生成并通过官方 Agent 接口提交补丁，已清理容器 | 此次是补丁导出控制，未测模型修复能力；已生成 Pro V2 官方锁定 mini 配置 |
| Agentless | 定位、修复 CLI 能加载；增加 Flash 模型白名单、直连非思考参数与公开题单入口。用替身截获实际 SDK 调用验证参数 | 逐题需准备仓库结构、定位候选并跑通公开验证和重排；多候选共用团队预算 |
| HyperAgent | 规划、导航、编辑、执行四个角色及辅助摘要、审查客户端已配置；可导入真实类；Zoekt 两个二进制和 ctags 已装在私有目录 | 实例化完整环境还需要任务内索引、Jupyter、隔离镜像与上游代码检索用嵌入模型。未下载本地模型权重 |
| OpenCollab-Duo | 运行时与独立 Eval 仓库均固定版本，官方 `oc-eval duo --dry-run` 已解析 Flash、本地执行、直连和关闭无界模式 | 上游 Duo 流程含 Pro-Lite 评分约定；与 Pro V2 任务镜像、官方 fresh verifier 的对接尚未端到端验证 |
| MAGIS | 官方 CLI、隔离目录和 SQLite 路径已验证；提供直连 Flash 适配，可禁用共享 Redis | 定位候选文件须由公开仓库产生。上游截断的 token 近似值和供应商实际账单应分别保留 |
| BOAD | 作者分支的 SWE-agent 批处理入口和组织发现代码已安装，已渲染独立开发集配置模板 | 当前提交中的示例生成目录内两份策略文件为空。正式测试需要另行冻结开发题并取得非空组织策略；此次未启动付费发现或训练 |
| CAID | 原版单／多成员入口、管理者与子成员的同模型配置、Commit0 任务加载均已验证；关闭共享 Docker 的全局遗留容器清理 | 优先在原版 Commit0 上跑正式对照。AsynCodeBench 的 `caid_manager` 属于基准自身的受控协议，两者分列 |
| SWE-agent、SWE-Search | 分别建立隔离环境，官方批处理／搜索入口可解析。SWE-agent 有同模型配置覆盖 | SWE-Search 的价值评估、检索后端和搜索分支成本需要单列；尚未声称所有子调用已对齐 |

内部五组保留 Single、Independent Sampling、固定组织、固定人数 OSA、动态人数 OSA。Independent Sampling 当前登记为两个隔离样本，各 250 万 token，用同一套公开检查选取唯一候选，同分按预定样本顺序。它仍需完整调度验收。既有组织组通过 K／O-FIXED／O-DYNAMIC 表达，保留没有增减员的任务。此批没有启用 C/N。[OSA 较早一轮的执行口径](v248-9-p22-online.md)

## 复查与复用

在 ProWorkSim 根目录可执行下列命令。第一条重建本地公开任务索引并复核数据，第二条重新渲染配置，第三条只运行离线检查。

```bash
R="$PWD/runs/benchmark-intake-20261130"
"$R/venvs/bootstrap/bin/python" tools/coding_comparison/prepare.py inventory
"$R/venvs/mini/bin/python" tools/coding_comparison/render.py
python3 tools/coding_comparison/check.py
```

- 新机器恢复源码用 `prepare.py sources`；恢复三个主任务表用 `prepare.py tables`；CAID 环境内执行 `prepare.py commit0` 可准备补充数据。校验使用固定提交、LFS SHA-256 及官方任务清单。主要数据使用国内源，国内缺失的小文件按本次授权走官方源，下载进程关闭环境代理。第三方源码、依赖与数据仅保存在项目运行目录。
- 依赖按方法隔离。服务器已有缓存里的 Python 3.12.16 和 uv；从项目根目录运行 `python3 tools/coding_comparison/install_envs.py mini agentless` 可按逐包版本清单重建指定环境。SWE-Search 构建依赖项目目录中的 Graphviz 头文件；HyperAgent 的 Zoekt 模块版本见验收回执。生成研究结果之前，固定任务清单及每种方法实际使用的环境。[逐环境依赖锁](../../config/coding-comparison/locks) · [上游适配和配置](../../config/coding-comparison)
- Verified 的既有镜像通过内容 ID 复用；重新匹配可运行 `python3 tools/coding_comparison/cache_verified.py` 后再生成公开清单。新基准尚未批量下载 Docker 层，Harbor/FeatureBench/CooperBench 的 CLI 检查与 AsynCodeBench 的 dry-run 均不等于镜像已驻留。Model API 密钥在真实运行时由环境注入，提交的配置和回执不含密钥。[真实容器控制程序](../../tools/coding_comparison/mini_container_control.py)

后续优先级是先对 Pro V2 Python、FeatureBench 和两个协作专项各做原环境的最小运行与官方评分控制，再开展付费对照。Live、DeepSWE、SWE-EVO 及调研中的可选方法留在后续候选池。
