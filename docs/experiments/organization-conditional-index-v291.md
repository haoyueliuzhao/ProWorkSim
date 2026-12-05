# v291 审计报告：组织经验应当在什么情况下交给 OSA？

**结案结果：v291 工程准入通过；FeatureBench 12/12 个选定仓库完成零费用环境验收，含 6/6 个单卡仓库。模型调用及正式任务评分均为 0。**

2026 年 12 月 5 日。完成 80 个原案例的重构、40 个旧现场的开发回放和原生 SDK 验收。按新审计编号，v291 是经验索引工程，v292 才是独立检索确认。实际模型调用、付费、组织干预、官方代码评分均为零。[工程验收与版本摘要](../../artifacts/osa-conditional-index-v291/qualification.json)

## 一、审计提出的问题怎样修订

| 审计问题 | 本轮具体改动 | 核验结果或边界 |
| --- | --- | --- |
| 先要知道该改哪一维，才能找到经验 | 将问题索引和变换索引分开。问题索引查项目阶段、工作包、交接与责任；变换索引查当前菜单能执行的有序操作。合并候选后判断是否适用。 | 即使现场没有对应的需要标签，有合法操作的历史案例仍可作为“待核实”返回。 |
| 不知道一项操作是否真的改变组织 | 把“执行了哪些操作”与“图上哪些值改变”分别记录。每一维列出前值、后值、操作位置和状态。 | 80/80 个案例定位到原始决策和状态文件，68 个中途案例逐一对应当时的合法菜单，12 个开局案例有实际前后图。 |
| 多次见过被误当作有效 | 统计不同任务数、不同仓库数和有配对结果的任务数。模式保留前提、排除条件、预期产物、观察结果和来源；明确未产出的案例影响排序。 | 41 个分组中，16 个具有跨仓库重复记录，25 个仅有单任务依据；没有独立验证的策略规则。 |
| 成员行动被当作新增贡献 | 分列行动、产物形成、送达、采用、验证和最终交付；记录决定前原负责人可核查的活动。 | 45/80 项有完整的预期产物、生产者和接收人。34 项可定位原负责人此前的成功操作，能证明原负责人此前确实不知道某项内容的案例仍缺证。 |
| 同一操作可任意拼接 | 同时保存原次序、增员先于该成员操作的依赖、退出继任人、失败后重新读取现场的路径。未经证实可并行的步骤保留未知。 | 检索结果必须重新绑定到当前完整合法菜单，激活时再走原生权限和预算检查。在已实现的原生 SDK 上验证两种新版的选择；本轮没有执行成员改组。 |
| 将“尚未完成”当成异常 | 观察对象改为具体义务的履行障碍。按工作包和请求身份关联责任、通道、依赖、版本。当前缺少最终测试，须有固定候选或其他版本矛盾才提示验证问题。 | 仅生成被动候选并保留正常替代解释。发生时间缺失时保留未知；截点时间和事件发生时间分开记录。 |

本轮从历史原生事务日志找回 **48** 份可与状态、操作和结果摘要核对的记录。结合开局记录、显式维持及其他同摘要保存点，共 **64/80** 个案例取得完整后图。640 个维度值中，104 项确认发生变化、405 项确认未变、6 项因固定人数合同不适用、125 项仍未知。最后这类保留已执行的操作及结果摘要，不能据此填造后值。八维的历史操作样本数依次是 **1、30、4、50、1、15、2、52**，同一案例可进入多个维度。成员组成和依赖调整仍各只有一条，合成控制无法补足实际效果证据。[逐案例前后值与原件](../../artifacts/osa-conditional-index-v291/experience_cases.jsonl) · [结果证据与原负责人观察](../../artifacts/osa-conditional-index-v291/experience_evidence.json) · [组合与反例](../../artifacts/osa-conditional-index-v291/pattern_relations.json)

## 二、40 个已知现场怎样比较，结果如何

所有组复用相同的现场和历史共识；抽取经验前移除目标仓库的全部案例，并重新计算模式支持。R0 返回空，R1 直接复用上轮冻结的单案例结果。新版 R2 合并两类索引，按现场相似性、变换兼容性、前提和结果证据排序。新版 R3 在 R2 上加入跨仓库重复与反例的有限加减分，证据稀少时可退回单案例。明确不适用的历史方案排除，证据暂缺的方案保留其疑点。每个条件最多两张卡、最多 180 个额外输入 token。新版在取前两名时去除重复的组织方式；因此与历史 R1 的差异也包括候选去重，R2 与 R3 的差异才更直接反映模式加分。

| 检索条件 | 找回两位审阅者共同认可的 38 项 | 召回率 | 可判定的推荐中适用 | 明确误报 | 推荐中未定 | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R0 无经验 | 0/38 | 0% | 无推荐 | 0 | 0 | 0 |
| R1 历史单案例 | 30/38 | 78.9% | 30/38（78.9%） | 8 | 35 | 0.789 |
| R2 新双索引 | 31/38 | 81.6% | 31/40（77.5%） | 9 | 40 | 0.795 |
| R3 双索引加条件化模式 | 24/38 | 63.2% | 24/29（82.8%） | 5 | 51 | 0.716 |

**旧 R3 的 1/38 恢复到 24/38，仍少于 R2 的 31/38。** 在 R2 的 80 条建议中，有 34 条诊断、16 条交接；R3 则给了 34 条维持、22 条诊断、16 条交接。维持建议中只有 5 条被检索器标为当前有直接依据，其余 29 条均提示证据待核实。它们仍占用前两名的位置。结果支持把 R1 保留为基线、把 R2 带入独立检验，现阶段不给 L2 模式自动决定分工的权限。新版 R2／R3 的卡片平均增加 94.2／113.2 个输入 token，均无卡片因上限被删；这是拟发请求估算，没有产生 API 扣费。[逐题选择、卡片与结果](../../artifacts/osa-conditional-index-v291/historical_replay.json)

逐项配对后，新 R2 比 R1 多找回 6 项、也漏掉 R1 能找到的 5 项，净增 1 项。10 个仓库中有 3 个净增加、2 个净减少、5 个持平。R3 相对 R2 多找回 5 项、又漏掉 12 项，净少 7 项。因此，旧面板不足以证明 R2 稳定优于直接检索。状态签名中的探索、实现、集成阶段根据当前公开补丁及作者记录判定，属于可复核的阶段代理，后续要与实际交付现场对照。

本表的正例单位是一道任务中的一种组织方式。旧的 216 个判断中，双方认可 38 项，共同否定 58 项，均未知 3 项、意见不同 117 项，三分类 κ 为 0.127。特别核对了原始标注，这批 40 个现场中双方共同认可的维持项为 **0**，不支持用“16/16”评价本批的维持能力。也没有一个现场的全部可选方式均获双方否定，正确返回空的比例无分母。不可据这张开发表推断新仓库迁移率或任务通过率。[原始双审结果](../../artifacts/osa-pattern-index-v287/v288/results.json)

## 三、关系失配的回放

例如，成员发出了诊断结论，负责人尚未收到，工作包仍被该请求阻塞。新版用同一个请求编号核对发送人、接收人、存活状态、任务归属和未消除的阻塞。若截点没有保留发送瞬间的显式未送达回执，仍可单列“请求待授权且工作包被同一请求阻塞”；已送达、工作包已闭合或编号不同不能借用为证。每条候选保留受影响的工作、原始关系证据、涉及维度、相容的组织选项和可能的正常解释。

40 个旧现场中，16 个产生了 20 条通道候选。共同确认组织失配的 **3/3** 个现场被检出，共同认定正常的 **6** 个现场中提示 **0** 个；其他被提示的现场缺少足以据此判正或判错的一致参照。上轮的原观察器对全部 40 个现场提示缺少测试，按正确类别识别组织阻塞 **0/3**，事后要求显式未送达回执的版本为 **2/3**。本轮 3/3 仍是已知问题的排错结果。六项 CPU 回归检验覆盖待授权、已送达、错误关联、依赖状态、版本与可执行组合；本批没有新的未知异常得到跨仓库复现。[观察与逐现场证据](../../artifacts/osa-conditional-index-v291/historical_replay.json)

## 四、独立确认怎样避免重复使用这 40 题

环境阶段使用 FeatureBench 的原始公开任务表和固定仓库版本。筛选时同时移出经验库与开发面板涉及的仓库。SWE-bench Verified 中仍有未用题，但其余可选题都在已经参与开发的 10 个仓库；Flask、Seaborn 的已有题均用过。新确认不能用 Verified 的其他题冒充未见仓库。

FeatureBench 原表 200 题；移出上述仓库后有 **142 题、16 个仓库**，其中 117 道 Level 1 在现有仓库上补回功能，25 道 Level 2 从初始说明建立实现。两种任务的开局信息与人员工作量不同，应按难度层分别报告。官方加载器解析了 142 题，题号、题面摘要、仓库、代码版本和镜像名与公开清单逐项相符。官方运行配置在 77 题上要求 GPU，65 题可用 CPU；CPU 题只覆盖 9 个仓库。未来若坚持至少 12 个仓库，纯 CPU 面板无法满足。[国内镜像摘要及公开题单](../../artifacts/osa-conditional-index-v291/featurebench-environment.json) · [逐题官方环境要求](../../artifacts/osa-conditional-index-v291/featurebench-static-admission.json)

v292 计划在 48 个新现场比较四种检索，早期／中期／集成目标为 12／20／16。先让审阅者只看当时公开三图，标记具体未覆盖的组织需要、正常替代路径或无法判断。锁定需要判断后，再展示匿名候选、当前菜单和权限，独立判定该变换是否适用。两层分别报告共同认可、否定、未知、分歧、原始一致率和 κ；事实争议回查原始回执，策略分歧保留。没有真实需求不能等同于菜单非法，合法也不能当作有增量。确认集保持按仓库隔离，首次组织机会、现场不足、预算及技术未知均保留。只有 R3 在已冻结的跨仓库参照上较 R2 增加召回，且误报及正常现场维持质量可接受、参照一致性足够时才进入付费策略比较。

v293 的 60 个被动窗口按仓库和任务分为发现、修订、留出各 20 个。v294 的同现场三臂干预等待 G2 和 G3 共同通过，再独立核算真实新增成果、接收、采用和同版本验证。v295 的完整任务确认还需 v294 取得新增价值证据。本次只执行零费用环境准入，尚未采集这 48 个新现场或 60 个新窗口。[双索引与状态字典](../../artifacts/osa-conditional-index-v291/retrieval_schema.json)

### FeatureBench 环境准入实测

16 个未见仓库对应 16 个官方镜像清单，均通过国内源锁定了 digest；初次比对项目缓存，完整匹配为 0。所有层按摘要去重约 91.85 GiB。满足 12 个仓库且至少 48 个 Level 1 任务的最小清单组合约 63.02 GiB，实际传输还取决于缓存。先使用最小的 packaging 镜像，压缩层共 9.48 GiB。没有按这些镜像大小推算模型费用。[逐镜像摘要及大小](../../artifacts/osa-conditional-index-v291/featurebench-environment.json)

在完整镜像导入期间，先用同一清单中经 SHA-256 验证的 1,647,187 字节仓库层复核任务初始化。原始遮蔽补丁能应用，1 个隐藏目标测试文件已从工作树排除，公开的 `tests/test_version.py` 保留。将该源码分别送入两个同配置、无网络、无 GPU 的临时 CPU 容器验证。第一次收集测试时发现容器缺少项目声明的 `pretend`，补入从国内源取得的 3.8 kB 测试依赖后，版本测试的 **18,060 个参数化用例全部通过**。这是一道任务的公开入口对照；它不产生 18,060 道任务成绩，也不构成 FeatureBench 原镜像运行证明。[源码与遮蔽验证](../../artifacts/osa-conditional-index-v291/featurebench-source-smoke.json) · [首次环境差异](../../artifacts/osa-conditional-index-v291/featurebench-public-entry-first.json) · [隔离公开测试结果](../../artifacts/osa-conditional-index-v291/featurebench-public-entry-control.json)

两阶段盲审入口已在 40 个历史状态生成第一阶段包，仅用公开三图、预算和有来源的回执。两名审阅者各自锁定需要判断后，第二阶段才展示当前合法候选；审阅者只看到自己的原判断。缺任一份原判断、替换判断或更换现场均无法通过绑定。冻结需要与变换适用性的分母分开计算。本次完成包构造与流程控制，新增真实票数为 0。[双阶段回放](../../artifacts/osa-conditional-index-v291/two-stage-reference-replay.json) · [后续阶段设计](../../artifacts/osa-conditional-index-v291/next-stage-design.json)

按用户确认的 12 仓库范围，先限定已有真实代码树的 Level 1 任务，再枚举满足至少 48 个候选任务的 12 仓库组合，以不同层的总压缩字节最少为选择标准。选中的池包含 54 题，去重后 63.02 GiB，6 个仓库要求 GPU。每仓预先指定一道环境控制；这一关只检查可执行初态、测试入口、资源和隐蔽材料隔离。池中 28 题来自 Transformers，若从中取 48 题，该仓库至少占 22 题。环境控制的选仓结果不能直接支持仓库均衡的总体推断。[冻结的 12 仓库与分批顺序](../../artifacts/osa-conditional-index-v291/featurebench-12-plan.json)

宿主 GPU 驱动为 580.178.04，项目引擎既有 CDI 声明引用缺失的 580.173.02 图形库。标准单卡启动在测试程序运行前失败。开发控制改用一个明确选定的设备，将与宿主驱动匹配的两份计算库复制到临时容器；NVML 找到了选定 UUID，CUDA 初始化成功，只枚举到 1 张 GPU。该办法不更改宿主驱动、CDI 或已有服务。它验证设备可见性和驱动初始化，实际库内核和训练吞吐不在此次控制范围。[单卡控制实测](../../artifacts/osa-conditional-index-v291/featurebench-device-control.json)

## 五、12 仓库环境结案

**每仓一题，共 12 个固定的官方 Level 1 工作区。** 12 份原始仓库 HEAD 均与各自题面记录的完整提交一致，镜像配置摘要和 linux/amd64 平台均已实查。每份都运行了官方遮蔽初始化，核对隐藏目标文件已排除，并记录干净工作树的 Git tree ID。12 份均用镜像内解释器和 pytest 跑通独立的测试入口控制；其中 packaging 另跑了仓库的公开版本测试，18,060 个用例全部通过。源码层的临时树只用于提前验证遮蔽，未来实验以官方初始化完成后的实际工作树为准。[最终汇总及逐仓回执](../../artifacts/osa-conditional-index-v291/featurebench-12-summary.json)

| 仓库 | 池内 Level 1 题数 | 本次实测源提交 | 已验环境 | 原始回执 |
| --- | ---: | --- | --- | --- |
| pypa/packaging | 1 | 013f3b03a | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-pypa__packaging.013f3b03.test_metadata.e00b5801.lv1.json) |
| pypa/setuptools | 1 | d198e86f5 | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-pypa__setuptools.d198e86f.test_bdist_wheel.51482fc6.lv1.json) |
| mesonbuild/meson | 1 | f5d81d071 | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-mesonbuild__meson.f5d81d07.cargotests.8e49c2d0.lv1.json) |
| fastapi/fastapi | 1 | 02e108d16 | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-fastapi__fastapi.02e108d1.test_compat.71e8518f.lv1.json) |
| python/mypy | 1 | 8e2ce962d | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-python__mypy.8e2ce962.testconstraints.db380fe7.lv1.json) |
| pypa/hatch | 2 | ff4b4040f | CPU | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-pypa__hatch.ff4b4040.test_config.38d2ef18.lv1.json) |
| linkedin/Liger-Kernel | 6 | c856fbab9 | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-linkedin__Liger-Kernel.c856fbab.test_fused_add_rms_norm.fecadbdf.lv1.json) |
| huggingface/trl | 1 | 02a34777c | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-huggingface__trl.02a34777.test_data_utils.827a9d15.lv1.json) |
| Lightning-AI/pytorch-lightning | 10 | 126fa6f1b | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-Lightning-AI__pytorch-lightning.126fa6f1.test_connector.825ef3b1.lv1.json) |
| optuna/optuna | 1 | e7c6f1dd7 | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-optuna__optuna.e7c6f1dd.test_heartbeat.5ad4d08f.lv1.json) |
| huggingface/accelerate | 1 | a73fd3a19 | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-huggingface__accelerate.a73fd3a1.test_big_modeling.a10a845e.lv1.json) |
| huggingface/transformers | 28 | e2e8dbed1 | CPU＋单卡 | [通过](../../artifacts/osa-conditional-index-v291/featurebench-smoke-huggingface__transformers.e2e8dbed.test_candidate_generator.bc0ea399.lv1.json) |

六个 GPU 仓库分别在自己的固定镜像中通过了项目单卡适配检查，NVML 与 CUDA 均返回成功，且只枚举到指定设备。原生 CDI 的旧库引用仍属于共享环境条件；这里的通过记录采用项目临时容器内的计算库适配。没有运行模型、训练或 GPU 负载测试。最终查询显示，12 个镜像均留在项目缓存，本批临时容器 **0 个**。63.02 GiB 为不同压缩层大小之和；切换下载来源和故障恢复时的实际网络流量没有单独计量。

首批排障分为三类。最小镜像的首个 OCI 归档缺少此 Docker 导入路径所需的 manifest.json；使用项目既有格式复用已验层后导入成功。一次试跑交接遗漏了 Python 路径类的导入，独立恢复后补齐回执。三个旧隔离控制中的遮蔽文件继承了宿主临时文件的属主；传输端将容器内副本设为实际运行身份后复验通过。另有仓库在国内镜像匿名鉴权或传输中断时进入恢复队列，只补缺失内容。原始派发状态与恢复后的最终成绩分开留档，环境结论以逐任务关闭回执为准。[首次派发](../../artifacts/osa-conditional-index-v291/featurebench-12-admission.json) · [保留的首次初始化异常](../../artifacts/osa-conditional-index-v291/featurebench-smoke-history)

**下一阶段边界。** 本次取得的是 12 个仓库环境的可运行证据，54 道候选题中实际初始化了 12 道。独立的 48 个组织决策现场、60 个被动观察窗口和正式解题分数均未产生。预算和后续指令明确后，才可将这些环境用于付费确认。
