# 2026-12-15 data0 历史实验清理

普通用户仅处理 data0 上本人单硬链接普通文件。两批合计 5,197 个文件，按删除前分配块计算 394.32 GiB。共享盘使用率从本次操作前的 89% 到 83%，结束时约 1.2 TiB 可用。其他用户写入及文件延迟释放也会影响全盘读数。

* runs/coding-baselines-25-20261130/generation 中筛选 osa v250 至 v301，实际涉及 33 个目录。要求 result.json 和 actor/cleanup.json 均超过 72 小时且记录 owned_actor_removed 为真。删除超过 72 小时且大于 1 MiB 的 actor/baseline.tar、initial-tree.json、prepared/world/control 下的 scenario.json 和 versions 对象的 member 数字编号 JSON，共 4,651 个，351.33 GiB。保留结果、账本、日志和候选交付。旧场景与成员版本快照已删除，无法仅凭现有结果完整回放这些环境。
* v054 formal-queue-r1/slots、v055 queue-r1/workers、v056 episodes、v066 v064-continuation-r3 中，仅清理 actor/rootfs 内的 miniconda.sh 和 opt/miniconda3/pkgs/cache 下八位十六进制命名的 JSON 与 solv 索引，要求 mtime 和 ctime 均超过七天。共 546 个，42.99 GiB。保留已安装包，后续包管理可能需要重新获取索引。

本地逐项清单在 runs/retirement-20261215/deleted.jsonl 和 cache.jsonl。未操作其他盘、服务或共享配置。
