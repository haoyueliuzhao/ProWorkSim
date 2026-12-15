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
