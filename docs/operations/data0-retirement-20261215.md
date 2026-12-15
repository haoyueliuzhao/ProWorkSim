# 2026-12-15 data0 历史实验清理

普通用户仅处理 data0 上本人单硬链接普通文件。两批合计 5,197 个文件，按删除前分配块计算 394.32 GiB。共享盘使用率从本次操作前的 89% 到 83%，结束时约 1.2 TiB 可用。其他用户写入及文件延迟释放也会影响全盘读数。

* runs/coding-baselines-25-20261130/generation 中筛选 osa v250 至 v301，实际涉及 33 个目录。要求 result.json 和 actor/cleanup.json 均超过 72 小时且记录 owned_actor_removed 为真。删除超过 72 小时且大于 1 MiB 的 actor/baseline.tar、initial-tree.json、prepared/world/control 下的 scenario.json 和 versions 对象的 member 数字编号 JSON，共 4,651 个，351.33 GiB。保留结果、账本、日志和候选交付。旧场景与成员版本快照已删除，无法仅凭现有结果完整回放这些环境。
* v054 formal-queue-r1/slots、v055 queue-r1/workers、v056 episodes、v066 v064-continuation-r3 中，仅清理 actor/rootfs 内的 miniconda.sh 和 opt/miniconda3/pkgs/cache 下八位十六进制命名的 JSON 与 solv 索引，要求 mtime 和 ctime 均超过七天。共 546 个，42.99 GiB。保留已安装包，后续包管理可能需要重新获取索引。

本地逐项清单在 runs/retirement-20261215/deleted.jsonl 和 cache.jsonl。未操作其他盘、服务或共享配置。

## 追加清理

继续限定 data0，筛选 generation 下 osa v250 至 v309 目录。沿用前述 72 小时、本人单链接、大于 1 MiB、已有结果且环境已移除的条件，另要求 closure/lock.json 存在且超过 72 小时。清理 actor 及 baseline-comparisons 中的基线归档与初始树、prepared/world 中的状态与场景、成员版本、工作区基线和成员快照。逐项记录在 runs/retirement-20261215/second.jsonl。

本批删除 3,019 个文件，删除前分配 214.48 GiB，删除错误 0。与前两批合计 8,216 个文件、608.80 GiB。共享盘使用率从 83% 降到 80%，约 1.5 TiB 可用。检查点、最终候选、账本和日志未删除，但依赖已删除工作区或基线的历史对比和回放可能无法复现。

## 早期检查点清理

按用户追加授权，筛选 runs 下 software-benchmark v100 至 v249 及 coding-baselines-25-20261130/generation 下 osa-coverage-v1、OSA v250 至 v309。仅处理含 manifest.json 和 state.json 的 checkpoint，排除近期 72 小时修改的检查点，限定 data0 本人单链接普通文件。近期 v310 及以上未纳入。未发现 v310 至 v329 相关脚本对抽查的几个早期目录名的直接引用，不能排除动态引用。

删除 93 个检查点中的 846 个状态、场景、版本和工作区快照文件，删除前分配 51,161,096,192 字节（47.65 GiB），删除错误 0。保留清单、会话记录、日志与实验结果。清单只供历史查阅，已清理的检查点不能直接恢复，需要从上游重新生成。逐项记录在 runs/retirement-20261215/checkpoints.jsonl。结束时共享盘使用率 79%，可用约 1.5 TiB。

## 早期任务环境与已结束工作区

用户同意继续处理 v053 至 v066 的早期残留及 v309 以前（含 v309）的已结束工作区。本批在 data0 下以普通用户删除 62,293 个文件，按删除前分配块合计 300,839,587,840 字节（280.18 GiB）。共享盘使用率 79% 变为 75%，可用约 1.8 TiB。共享盘读数受其他任务影响。

- 早期环境 81.98 GiB。v053 只删除具有成功导入回执且镜像身份匹配的 ready-original-images.docker.tar，历史回执不能证明镜像今天仍在。v054 正式槽位、v055 队列 worker、v056 episodes 仅处理有 rootfs-manifest.json 的任务 rootfs 中 opt 和 usr 下超过 64 KiB 的本人单链接普通文件，文件修改与状态变更距今均超过七天。未操作 Docker、共享镜像源和 v066 基线库。残余 rootfs 不可直接运行，重用需要重新展开或下载。
- 已结束工作区 198.20 GiB。覆盖 coding-baselines 早期批次及截至 v309 的 OSA、旧软件基准任务。要求 result.json 状态为 closed 或 no_qualifying_state 且 actor/cleanup.json 确认 owned_actor_removed。无需交付锁，未形成合格状态的结束任务也在范围内。删除超过 72 小时且大于 64 KiB 的初始树、基线归档及比较副本、prepared/world 场景、状态和版本快照。保留最终交付、评分、会话轨迹和账本。历史工作区无法按原路径完整恢复。
- 本地清单及执行脚本位于 runs/retirement-20261215 下的 legacy.jsonl、finished.jsonl、legacy.py 和 finished.py。仅核对可见进程、挂载和本地记录，未以特权排查宿主机全部进程。统计不含前几批清理。

## 超过 30 天的历史数据

按修改时间重新盘点 runs 同盘可读普通文件，硬链接去重，超过 30 天约 657.75 GiB。扫描有 151 条错误，未提权。原 740.39 GiB 为此前统计，范围及时间不同。约 80.86 GiB 属于多链接、其他 UID 或近期状态变更文件的并集。

本批要求本人单链接普通文件，mtime 和 ctime 均早于 30 天，仅在 data0 删除 16,776 个文件，删除前分配 52,407,754,752 字节（48.81 GiB）。共享盘使用率从 75% 变为 74%，可用约 1.8 TiB。

- v053 两批有成功导入和镜像身份回执的已校验分片 16,263,532,544 字节。回执不保证当前镜像仍存在。
- v054 控制实验 pip 缓存响应体 13,367,783,424 字节，runner-control-r1/r2 的 actor/rootfs 内超过 64 KiB 的 usr、opt 文件及安装脚本 13,365,669,888 字节。另清理同时有失败及缓存驱逐记录的 matplotlib 任务 rootfs.tar 6,928,998,400 字节。
- v105/v111 诊断的初始快照与中断工作树归档 2,481,770,496 字节。旧环境复用可能需要重新下载或展开，已删除中断工作树无法直接恢复。

保留模型交互、校准调用、清单、账本、评分和未确认可移除的共享依赖。本地清单与脚本为 runs/retirement-20261215/age30.jsonl 和 age30.py。

## v200 之前的历史实验

用户同意将清理评估范围扩大至 v200 之前。本批仅处理 data0 的 runs 中本人单链接普通文件，修改和状态变更均超过 30 天。删除 116,762 个文件，按删除前分配块合计 158,550,323,200 字节（147.66 GiB），脚本未记录删除错误。共享盘使用率从 74% 到 72%，结束时约 2.0 TiB 可用，未将 df 差值作为本批释放量。

| 内容 | GiB |
|---|---:|
| 早期训练及试验的大型经验、运行时状态、团队轨迹及采集原始 JSON（大于 1 MiB） | 68.80 |
| v054 已驱逐缓存及 v054 至 v056 有结果和控制器结果的任务环境清单 | 61.80 |
| v054 dynamic-pool-r4 与 kernel-optimization-r1 校准调用原文 | 16.39 |
| v061、v062、v105、v125、v126 已确认环境退出的控制器事件、响应投影及 RPC 轨迹 | 0.68 |

清理后这些实验的逐步回放、旧环境校验及原始训练样本重建可能无法完成。保留报告、评分、最终交付和账本，包括 v062 控制器 ref-ledger 约 21.10 GiB。后续实现有对早期计划、环境绑定、资格和运行资源的直接引用，跳过 v064、v066 等有关目录及多链接文件。版本按目录识别，未覆盖所有旧文件，也未对宿主机执行特权检查。未修改 v200 及以后实验。逐项清单和脚本为 runs/retirement-20261215/pre200.jsonl.gz 与 pre200.py。
