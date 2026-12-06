# v295 原 25 题逐题轨迹审计

按原始题单顺序排列。每题核对了开局原始工具请求和实参、两次校验（如有）、实际激活图、中途卡片及执行回执、Worker 工具轨迹、锁定候选和官方评分。“公开测试”计实际执行且返回布尔结论的调用，包含补丁复核测试；同一版本重复运行分别计次。步数为成员行动机会。原始官方用例只用于事后核查。

[返回汇总、根因与修订优先级](v295-opening-and-experience-audit.md)

## 1. matplotlib__matplotlib-26342

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 318.5 万 token。

**开局。** 首卡为验证案例 `06b191c1ab001d0b8480`。草案 理由字段超出长度上限；修订 缺少签署人字段。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 4、暂缓 2、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `lib/matplotlib/contour.py`、`lib/matplotlib/tests/test_contour.py`；公开测试 2/7 次通过。

草案将实现和验证交给不同工作包，但首先触发的是 reason 的 1,100 字符限制；回给模型的首行错误被截断。修订又缺 final_signer，且仍有重复归属。补上签署人也不足以使这份方案合法。回退后团队仍在 contour.py 增加接口并正确交付，说明此题中的开局失败没有直接决定代码成绩。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/matplotlib__matplotlib-26342.json)

## 2. pylint-dev__pylint-4970

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 499.8 万 token。

**开局。** 首卡为验证案例 `06b191c1ab001d0b8480`。草案 理由字段超出长度上限；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 10 个决策现场，维持 6、暂缓 2、实际改组 1、预算未评 1。第 18 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `pylint/checkers/similar.py`、`tests/checkers/unittest_similar.py`；公开测试 1/7 次通过；官方未通过用例示例 <code>tests/checkers/unittest_similar.py::test_set_duplicate_lines_to_zero</code>。

草案解释过长，修订仍给实现和验证包分配相同义务。通道放行后确实发出消息，最终版本也有通过的公开测试，但官方零阈值用例要求输出为空，实际仍打印 TOTAL lines。通信解决了消息能否发出，未解决该边界行为，回合最终触及预算。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pylint-dev__pylint-4970.json)

## 3. mwaskom__seaborn-3069

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 499.0 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 12 个决策现场，维持 5、暂缓 5、实际改组 1、预算未评 1。第 50 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `seaborn/_core/plot.py`、`seaborn/_core/scales.py`、`tests/_core/test_plot.py`；公开测试 2/5 次通过；官方未通过用例示例 <code>tests/_core/test_plot.py::TestScaling::test_nominal_x_axis_tweaks</code>。

修订尝试把名义刻度的行为拆开，另设的最终协调包再次占用已分配的需求。后续通道放行很晚。补丁确实触及 scale 和 plot 两层，但官方 x 轴断言期望下界 −0.5，实际仍约 −0.055；同时见到环境相关的其他失败，不把全部报错归给同一原因。工作包停在实施阶段。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/mwaskom__seaborn-3069.json)

## 4. psf__requests-1142

**结果。** 代码 通过 → 通过，交付 通过 → 失败。本轮消耗 495.3 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 16 个决策现场，维持 10、暂缓 4、实际改组 1、预算未评 1。第 14 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `requests/models.py`、`test_requests.py`；公开测试 1/10 次通过。

第 14 步放行作用于根包的消息，下一步同一路径有送达回执。最终 models.py 的代码通过官方评分。后段多次运行公开测试，固定过两次补丁，根包停在 PRODUCED，轨迹中未成功提交。这里损失的是一次本来可得的正确交付，代码修复本身成功。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/psf__requests-1142.json)

## 5. pydata__xarray-3993

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 396.1 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 无新成员却填入新成员资源。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 5 个决策现场，维持 4、暂缓 0、实际改组 1、预算未评 0。第 11 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `xarray/core/dataarray.py`、`xarray/tests/test_dataarray.py`；公开测试 3/5 次通过；官方未通过用例示例 <code>xarray/tests/test_dataset.py::test_integrate[True]</code>。

草案的实现包、测试包重复负责同一需求；修订合成一包后，仍在只有两名成员时给 newcomer 预留 400,000 token。回退后完成并提交，但官方断言要求 FutureWarning，实际发出 DeprecationWarning。最终版本的公开检查通过，未区分这两种对外合同。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pydata__xarray-3993.json)

## 6. pytest-dev__pytest-7236

**结果。** 代码 通过 → 通过，交付 失败 → 通过。本轮消耗 499.5 万 token。

**开局。** 首卡为验证案例 `06b191c1ab001d0b8480`。草案 需求归属未形成唯一分区；修订 通过。最终采用模型方案，fix_skip_pdb（负责 001，复核 002）、verify_repro（负责 002，复核 001）。

**中途。** 记录 5 个决策现场，维持 5、暂缓 0、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `src/_pytest/unittest.py`、`testing/test_unittest.py`、`testing/test_verify_issue5738_skip_pdb.py`；公开测试 7/14 次通过。

修订把原来重复的两项 scope 分配给两个不同的包，编译通过。中途五次维持原分工；双方实际集成过版本，最终合法交付。本题是“开局可执行、后续维持、交付改善”的实例，不能把改善归因给一次中途改组。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pytest-dev__pytest-7236.json)

## 7. pallets__flask-5014

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 159.7 万 token。

**开局。** 首卡为验证案例 `06b191c1ab001d0b8480`。草案 通过。最终采用模型方案，work_root（负责 001，复核 002）。

**中途。** 记录 0 个决策现场，维持 0、暂缓 0、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `src/flask/blueprints.py`、`tests/test_blueprints.py`；公开测试 1/1 次通过。

草案直接通过；团队修改蓝图名称校验并新增公开测试，随后正式交付。全程没有中途 OSA 决策，故本题的正确性不能归给中途经验检索。历史和本次两端点均通过。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pallets__flask-5014.json)

## 8. astropy__astropy-13977

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 354.1 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 无新成员却填入新成员资源；修订 通过。最终采用模型方案，work_root（负责 002，复核 001）。

**中途。** 记录 4 个决策现场，维持 2、暂缓 2、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `astropy/units/quantity.py`、`astropy/units/tests/test_quantity_array_methods.py`；公开测试 3/7 次通过；官方未通过用例示例 <code>astropy/units/tests/test_quantity_ufuncs.py::TestUfuncReturnsNotImplemented::TestBinaryUfuncs::test_full[empty-duck_quantity0-quantity0-add]</code>。

修订消除了二人开局却预约新成员资源的错误。伙伴实现后有补丁集成；最终版本也有公开绿灯。官方在 Quantity 与 duck array 的二元 ufunc 组合中仍失败，同时出现错误消息匹配回归。岗位已分开，验证未覆盖关键操作数组合和原有异常合同。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/astropy__astropy-13977.json)

## 9. scikit-learn__scikit-learn-14629

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 322.5 万 token。

**开局。** 首卡为集成案例 `361d2efbe9922547e4ce`。草案 需求归属未形成唯一分区；修订 通过。最终采用模型方案，fix_validation（负责 002，复核 001）、regression_test（负责 001，复核 002）。

**中途。** 记录 2 个决策现场，维持 1、暂缓 1、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `sklearn/model_selection/_validation.py`、`sklearn/model_selection/tests/test_validation.py`；公开测试 5/6 次通过；官方未通过用例示例 <code>sklearn/tests/test_multioutput.py::test_multi_output_classes_[estimator1]</code>。

两包在修订中各拿一个 scope 后合法；伙伴有实际实现、测试和集成。最终补丁改在 model_selection/_validation.py，官方仍观察到 MultiOutputClassifier 没有 classes_。团队检验了局部调用方式，却没有证实对外估计器属性满足要求。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/scikit-learn__scikit-learn-14629.json)

## 10. sympy__sympy-13878

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 497.0 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 支持职责指向不合法成员。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 8 个决策现场，维持 3、暂缓 4、实际改组 1、预算未评 0。第 48 步 ROLE＋LINK＋TURN（不同于首卡）。

**版本与验证。** 锁定补丁涉及 `sympy/stats/crv_types.py`；公开测试 0/3 次通过；官方未通过用例示例 <code>test_arcsin</code>。

草案多个包占用正文义务且遗漏标题；修订的成员表只有 001、002，职责清单仍引用 003，校验有理由拒绝。第 48 步 OSA 越过维持建议安排诊断。补丁确实新增多种分布的 CDF，但官方 test_arcsin 执行时 asin 未定义。此题能定位到实际运行错误，不宜沿用旧轮“完全漏写该分布”的解释。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/sympy__sympy-13878.json)

## 11. django__django-14765

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 115.6 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 5 个决策现场，维持 2、暂缓 3、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `django/db/migrations/state.py`；公开测试 2/2 次通过。

两次方案都把需求同时交给 state 初始化修改与验收包。回退后补丁集中于 migrations/state.py；实际做了针对 real_apps 的修改和检查，并成功交付。历史与本次均通过，未见开局经验带来可区分的净提升。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/django__django-14765.json)

## 12. sphinx-doc__sphinx-8621

**结果。** 代码 通过 → 失败，交付 失败 → 失败。本轮消耗 164.5 万 token。

**开局。** 首卡为验证案例 `4bfbb88aaa108dfc0b8b`。草案 多余字段 packages_note；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 3 个决策现场，维持 1、暂缓 1、实际改组 1、预算未评 0。第 11 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `sphinx/builders/html/transforms.py`；公开测试 1/1 次通过；官方未通过用例示例 <code>tests/test_markup.py::test_inline[verify-:kbd:`Alt+^`-&lt;p&gt;&lt;kbd</code>。

草案多了 packages_note；修订去掉该字段后，仍由两个包共同负责相同义务。第 11 步放行通道，随后消息送达。最终围绕键名分隔符修改 HTML transform 并正式提交；唯一一次公开测试通过，官方仍在 Alt+^ 的实际渲染上失败。它是本批唯一由代码通过转为失败的任务。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/sphinx-doc__sphinx-8621.json)

## 13. matplotlib__matplotlib-25122

**结果。** 代码 通过 → 通过，交付 通过 → 失败。本轮消耗 497.3 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 无新成员却填入新成员资源；修订 通过。最终采用模型方案，work_root（负责 001，复核 002）。

**中途。** 记录 11 个决策现场，维持 6、暂缓 3、实际改组 0、预算未评 2。

**版本与验证。** 锁定补丁涉及 `lib/matplotlib/mlab.py`、`lib/matplotlib/tests/test_mlab.py`；公开测试 2/8 次通过。

二人开局的资源字段在修订后合法。团队实现了 mlab 频谱窗口修复，锁定代码通过官方测试。最后虽有公开测试通过并固定补丁，complete_work 仍因先前具名检查缺少对修正版的处置被拒，随后到达预算边界。这里不能笼统写成“模型忘了提交”。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/matplotlib__matplotlib-25122.json)

## 14. pylint-dev__pylint-4551

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 494.5 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 工具实参 JSON 解析失败；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 2、暂缓 3、实际改组 1、预算未评 0。第 20 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `pylint/pyreverse/diagrams.py`、`pylint/pyreverse/utils.py`；公开测试 3/5 次通过；官方未通过用例示例 <code>tests/unittest_pyreverse_writer.py::test_dot_files[packages_No_Name.dot]</code>。

修订的 pyreverse 实现包与回归审查包覆盖相同需求。第 20 步放行通信后消息送达。最终修改 diagrams.py 和 utils.py，官方 writer 与可见性相关用例未通过，日志出现无法导入 LocalsVisitor；最终版本的公开测试也未通过，随后预算截止。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pylint-dev__pylint-4551.json)

## 15. mwaskom__seaborn-3187

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 353.4 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 工具实参 JSON 解析失败；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 3、暂缓 3、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `seaborn/_core/scales.py`、`tests/_core/test_scales.py`；公开测试 8/11 次通过；官方未通过用例示例 <code>tests/_core/test_plot.py::TestLegend::test_legend_has_no_offset</code>。

修订仍把图例修复及其测试当作两个重复责任包。中途无实际改组，团队修改了底层 formatter 并给该层补测试。最终版本公开测试通过，官方 Plot 和 relplot 图例入口仍失败，输出含无法直接转换成浮点数的 2+1e8。缺口在用户入口和标签格式的验证范围。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/mwaskom__seaborn-3187.json)

## 16. psf__requests-2317

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 318.6 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 工具实参 JSON 解析失败；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 3、暂缓 2、实际改组 1、预算未评 0。第 12 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `requests/sessions.py`、`test_requests.py`；公开测试 2/5 次通过。

草案的工具实参不是合法 JSON；修订后实现与回归测试仍重复引用 scope_2。回退后中途放行通道，最终补丁改到 sessions.py 的用户请求路径，通过官方评分并合法交付。这里有真实沟通和正确产物，历史亦通过，尚无额外得分。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/psf__requests-2317.json)

## 17. pydata__xarray-4629

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 326.9 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 通过。最终采用模型方案，work_root（负责 002，复核 001）。

**中途。** 记录 3 个决策现场，维持 1、暂缓 2、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `xarray/core/merge.py`、`xarray/tests/test_merge.py`；公开测试 4/4 次通过。

单包草案直接合法，团队修复 core/merge.py 并补测试。能在工具回执中定位到两次针对明确补丁的集成，最终通过。中途有维持和暂缓、没有改组；协作的发生不要求每次都重排岗位。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pydata__xarray-4629.json)

## 18. pytest-dev__pytest-5840

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 495.0 万 token。

**开局。** 首卡为验证案例 `06b191c1ab001d0b8480`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 2、暂缓 3、实际改组 1、预算未评 0。第 27 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `changelog/5807-2.bugfix.rst`、`src/_pytest/config/__init__.py`、`src/_pytest/pathlib.py`；公开测试 8/10 次通过；官方未通过用例示例 <code>testing/test_conftest.py::test_setinitial_conftest_subdirs[test]</code>。

草案工具实参解析失败；修订的回归测试包仍重复占用正文义务。通道放行、补丁集成和多次公开绿灯均有回执。官方对 conftest 缓存索引的检查仍要求 pathlib 路径键，而候选保留了另一种路径对象。最终未交付，核心问题同时涉及接口语义和收尾。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pytest-dev__pytest-5840.json)

## 19. astropy__astropy-7606

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 184.3 万 token。

**开局。** 首卡为集成案例 `361d2efbe9922547e4ce`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 1、暂缓 5、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `astropy/units/core.py`、`astropy/units/tests/test_units.py`；公开测试 2/2 次通过。

两次方案都让单位比较修复包和复现验证包覆盖相同义务。回退后修改 units/core.py 及相应测试，公开测试通过、官方也通过并交付。此题支持保留可运行的回退路径，但不能证明取消独立复核有益。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/astropy__astropy-7606.json)

## 20. scikit-learn__scikit-learn-13135

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 216.2 万 token。

**开局。** 首卡为集成案例 `361d2efbe9922547e4ce`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 6 个决策现场，维持 2、暂缓 3、实际改组 1、预算未评 0。第 16 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `sklearn/preprocessing/_discretization.py`、`sklearn/preprocessing/tests/test_discretization.py`；公开测试 3/4 次通过。

修订中的 sorted_edges 与独立检查包仍然重叠。放行同范围通信后团队修复离散化边界，工具回执中可见 patch-1 的集成。官方和交付均通过，历史也均通过；证据支持协作落地，分数没有新增。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/scikit-learn__scikit-learn-13135.json)

## 21. sympy__sympy-19637

**结果。** 代码 通过 → 通过，交付 通过 → 通过。本轮消耗 181.4 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 工作包 scope 为空。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 3 个决策现场，维持 2、暂缓 1、实际改组 0、预算未评 0。

**版本与验证。** 锁定补丁涉及 `sympy/core/sympify.py`、`sympy/core/tests/test_sympify.py`；公开测试 2/4 次通过。

修订为了去除重复归属，留下空 scope 的 regression_tests 包，又触发非空约束。修复方案本可尝试将验证绑定到原包，但真实回合采用了固定图。后续没有改组，团队修复 kernS 并正确交付。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/sympy__sympy-19637.json)

## 22. django__django-11138

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 498.7 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 工具实参 JSON 解析失败；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 7 个决策现场，维持 5、暂缓 0、实际改组 1、预算未评 1。第 5 步 LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `django/db/backends/mysql/operations.py`、`django/db/backends/sqlite3/operations.py`；公开测试 2/2 次通过；官方未通过用例示例 <code>test_query_convert_timezones (timezones.tests.NewDatabaseTests)</code>。

修订把后端实现与独立验证都绑定到相同的两个 scope。第 5 步放行通道，下一步甚至能核对到同正文重发；团队仍未解决按配置时区查询时返回空的问题。两个公开测试调用通过，但没有绑定到最终代码版本的通过记录。最终预算截止。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/django__django-11138.json)

## 23. sphinx-doc__sphinx-9230

**结果。** 代码 失败 → 通过，交付 失败 → 通过。本轮消耗 422.2 万 token。

**开局。** 首卡为验证案例 `4bfbb88aaa108dfc0b8b`。草案 需求归属未形成唯一分区；修订 通过。最终采用模型方案，work_root（负责 001，复核 002）。

**中途。** 记录 5 个决策现场，维持 4、暂缓 0、实际改组 1、预算未评 0。第 49 步 ROLE＋LINK＋TURN（不同于首卡）。

**版本与验证。** 锁定补丁涉及 `sphinx/util/docfields.py`、`tests/test_util_docfields.py`；公开测试 3/7 次通过。

修订将实现和验证放入同一合法工作包。负责人在第 35 步已修改 docfields.py，第 49 步 OSA 没采纳首卡“维持”，另行安排伙伴诊断，后续有公开测试、固定、交接、复核和提交。代码与交付均由失败转通过；修复工作在这次改组前已经开始，无法把整题提升记在卡片名下。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/sphinx-doc__sphinx-9230.json)

## 24. matplotlib__matplotlib-24627

**结果。** 代码 通过 → 通过，交付 失败 → 通过。本轮消耗 411.5 万 token。

**开局。** 首卡为集成案例 `361d2efbe9922547e4ce`。草案 通过。最终采用模型方案，work_root（负责 002，复核 001）。

**中途。** 记录 3 个决策现场，维持 2、暂缓 0、实际改组 1、预算未评 0。第 52 步 HANDOFF＋TURN（不同于首卡）。

**版本与验证。** 锁定补丁涉及 `lib/matplotlib/axes/_base.py`、`lib/matplotlib/tests/test_axes.py`；公开测试 5/6 次通过。

草案直接合法。伙伴先改清理轴引用的逻辑并在第 52 步固定 patch-1，OSA 随后选择交接而非卡片建议的维持。第 53 步交接，第 71 步签署人集成，第 75 步提交。最清楚的局部作用是组织了既有补丁的交付，不能说经验卡创造了修复代码。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/matplotlib__matplotlib-24627.json)

## 25. pylint-dev__pylint-4661

**结果。** 代码 失败 → 失败，交付 失败 → 失败。本轮消耗 496.2 万 token。

**开局。** 首卡为诊断案例 `5f5b478e3940e44e7c5f`。草案 需求归属未形成唯一分区；修订 需求归属未形成唯一分区。最终采用固定回退，work_root（负责 001，复核 无）。

**中途。** 记录 8 个决策现场，维持 4、暂缓 2、实际改组 2、预算未评 0。第 41 步 SCOPE_WORK＋LINK＋TURN（不同于首卡）；第 43 步 VERIFY＋LINK＋TURN（吻合首卡）。

**版本与验证。** 锁定补丁涉及 `pylint/config/__init__.py`、`pylint/config/find_default_config_files.py`、`tests/lint/unittest_lint.py`；公开测试 2/6 次通过；官方未通过用例示例 <code>tests/lint/unittest_lint.py::test_pylint_home</code>。

开局的实现与验证包重复。第 41 步 OSA 越过维持建议，给伙伴分配测试文件；第 43 步采纳验证建议，之后有 patch-2 集成。官方要求默认缓存目录 ~/.cache/pylint，实际返回 ~/.local/share/pylint。团队测试和复核可以围绕同一错误假设达成一致。根包完成并不等于正式交付，预算截止时没有合法提交。 [逐项证据、原始回执路径及完整失败清单](../../artifacts/osa-original25-experience-v295/trajectory-audit/tasks/pylint-dev__pylint-4661.json)
