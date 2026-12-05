# 2026-12-05 data0 历史实验数据清理

## 授权与实际结果

按用户“清理无用历史数据特别是data0下”指令，沿用此前明确的旧实验原始数据可删除、保留报告汇总的范围，以及root只读引用核对授权。

普通用户UID1021删除 46,986 个清单文件，删除前分配块合计 700,259,405,824 字节（652.167 GiB）。全部位于/data0，无错误、无身份变化跳过。逐文件unlink后确认不存在；不把共享盘df差值当作本任务独占收益。操作后df显示/data0约734GiB可用、使用率90%，清理前约97GiB、99%。未统计其他用户写入和文件系统延迟释放的影响。

## 范围

候选为337个旧实验任务/episodes/workers/controller-output及归档目录，按明确路径逐文件执行。v211—v246的历史任务是此次新增载荷的主要来源，旧批次已删除文件未重复计入。完整候选与每项stat身份清单见同名artifacts目录。

近期coding-baselines-25-20261130、v248及之后目录保留；v053/v054/v064/v066共享资源未纳入。项目源码、docs、原有artifacts、用户未提交改动全部保留。候选内部report/summary目录与文件名含summary/report/result/metric/score/usage/ledger/budget/receipt/manifest/quiescence/finalization的文件、Markdown/CSV/TSV/SQLite/DB及1MiB以下JSON保留。rootfs/sysroot、运行环境、.git、node_modules/site-packages、符号链接和跨设备子树跳过；非本人文件、多硬链接、特殊文件、最近24小时更新文件排除。

因此本次不是把所有旧目录清空；保留的1,088,554个文件可能含小型原始记录，2451个跳过子树可能含旧运行环境。删除的原始载荷不能从报告中恢复，旧manifest/引用仅代表历史记录，不证明载荷仍在。

## 必要核验

root仅只读检查/proc cmdline/maps/cwd/exe/root/fd及mountinfo，337候选无进程引用、无内部挂载、无读取错误。该检查是执行前快照，不是未来消费者保证。删除不使用root、不停止服务、不改权限/挂载/共享配置。

复用11月15日的逐文件程序：固定清单SHA256核对、UID1021与单硬链接要求、device/inode/size/mtime一致、逐级O_NOFOLLOW打开父目录再dir_fd unlink；nice19与idle I/O顺序执行。没有重新运行实验或测试。清单与删除事件为路径和元数据，不含原始数据备份。

## 记录

`artifacts/historical-data-retirement-20261205/`内保存候选目录、只读检查回执、盘点、原计划、实际脚本、压缩逐文件清单及删除事件、最终deletion-summary。plan-summary保持执行前planned状态，实际结果以deletion-summary为准。本次不合并此前清理量。
