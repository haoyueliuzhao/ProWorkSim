# 2026-12-05 更早历史实验清理

用户在上一批清理后明确“更早的历史实验也可以考虑清理”。沿用已确认的旧实验原始数据可删除、报告汇总保留及root只读引用核对授权。本批针对此前因共享依赖而整版排除的v054/v064/v066，细化到历史任务载荷；并未整棵删除这些版本。

## 本批实际结果

普通用户UID1021删除68,703个文件，删除前分配块合计1,072,878,747,648字节（999.196GiB），错误0、身份变化跳过0。每项unlink后确认不存在，单硬链接计量。操作后/data0可用约1.7TiB、使用76%；不把共享盘df差值当作独占释放量。

| 历史目录（相对runs） | 删除文件数 | 删除前分配GiB |
|---|---:|---:|
| software-benchmark-v054/formal-queue-r1/jobs | 4,779 | 0.006 |
| software-benchmark-v054/formal-queue-r1/slots | 39,956 | 460.000 |
| software-benchmark-v064/full-verified-r1/episodes | 1,090 | 9.480 |
| software-benchmark-v066/v064-continuation-r3/episodes | 22,878 | 529.711 |

该量不含上批700,259,405,824字节（约652GiB）；12月5日这两批合计1.613TiB。11月清理不重复计入。

## 保留与边界

保留项目源码、docs及原有artifacts、用户未提交修改、近期实验、v053 Docker数据根、共享镜像/SDK/配置/运行资源。本批仅上述四个候选根。根内report/summary目录、文件名含summary/report/result/metric/score/usage/ledger/budget/receipt/manifest/quiescence/finalization的文件、Markdown/CSV/TSV/SQLite/DB、1MiB以下JSON保留；rootfs/sysroot、环境、.git、node_modules/site-packages、符号链接与跨设备子树跳过。非本人、多硬链接、特殊文件及24小时内更新项不纳入。

保留739,347个文件及18个跳过子树，其中可能仍有小型原始记录和旧环境；不是彻底清空全部历史。被删快照、压缩包、日志和原始载荷不可从汇总中还原。旧manifest引用仅代表历史，不再证明载荷存在。

## 操作及核验

授权root只读核对/proc的cmdline/maps/cwd/exe/root/fd及宿主mountinfo，四目录无进程引用、无内部挂载、无读取错误。这是执行前快照。root未用于删除，未停止服务、修改权限或服务器配置。

复用固定清单删除器：SHA256确认、逐文件device/inode/size/mtime/UID/单链接校验、逐级O_NOFOLLOW打开父目录、dir_fd unlink与存在性检查。nice19和idle I/O执行，无新增实验测试。

`artifacts/early-history-retirement-20261205/`保存候选根、原计划、引用检查、完整盘点、实际脚本、压缩文件清单和删除事件、最终删除摘要。plan-summary保留执行前状态，实际结果以deletion-summary为准；审计清单不是原始载荷备份。
