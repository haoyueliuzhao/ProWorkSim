"""Public-only matching, fixed before any Pro V2 environment controls or outcomes."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import pro_v374 as gate
from native_v374 import r

ART = r.CODE / "artifacts/local-v375/transfer"
SOURCE = ART.parent / "packets/index.json"
ROWS = [
    (76, 15, "module loading", "自定义模块入口向导入系统转交查找参数，检查路径解析与参数兼容"),
    (90, 14, "object identity", "值对象的相等及集合去重依赖一致的身份语义"),
    (172, 29, "CLI assembly", "合并调用者参数和框架追加参数，避免原参数丢失或失效"),
    (57, 20, "generated imports", "生成代码包时保留必要的导入依赖，避免加载失败"),
    (0, 2, "subtype", "子类代替内建类型时校验与操作的兼容性"),
    (5, 8, "metadata", "包装器转换值时保留附加标记"),
    (17, 25, "performance", "公共行为不变时避免多余读取或查询"),
    (21, 11, "duplicate work", "执行计划中重复动作合并或只计算一次"),
    (24, 26, "default propagation", "跨层调用不能忽略调用范围内的默认值"),
    (31, 17, "missing input", "未设置参数与普通值的处理分开"),
    (62, 8, "metadata", "值转换后标签和包装信息需要传递"),
    (64, 24, "invalid numeric input", "数值范围和非法格式需在解析入口处理"),
    (83, 30, "related records", "关联对象变动后需要更新原对象关联状态"),
    (84, 8, "metadata", "输入记录的附加角色需传递到下游对象"),
    (102, 14, "immutability", "共享默认对象与哈希值都要求稳定性，容器不同"),
    (104, 4, "query construction", "查询编译阶段需区分输入约束和生成语法"),
    (109, 1, "write consistency", "写入冲突和异常时避免部分更新或数据丢失"),
    (128, 13, "escaping", "已转义内容与边界字符的规范化顺序"),
    (134, 5, "calendar boundary", "日期跨度的月份和年度边界"),
    (148, 29, "CLI assembly", "函数参数适配到命令行时保留列表和路径语义"),
    (153, 17, "form input", "表单提交入口应处理缺省或冲突输入，不抛内部错误"),
    (177, 20, "module loading", "导入不可用时的模块解析与错误路径"),
    (183, 2, "subtype", "运行时类型变化导致旧的值判断和转换失效"),
    (199, 10, "representation", "容器值的显示、排序和迭代需要一致"),
    (204, 17, "missing input", "结构异常或缺失时仍需正确处理输入"),
    (212, 24, "invalid input", "无效输入应变为明确错误，避免意外异常"),
    (220, 13, "escaping", "URL 中转义过的文本需保留原语义"),
    (222, 13, "escaping", "URL 生成时区分普通文本、特殊字符和编码"),
    (233, 22, "SQLite version", "同属 SQLite 版本兼容，模式版本与引擎版本不同"),
    (234, 22, "version gate", "按实际运行时版本判断旧兼容分支是否适用"),
]


def select():
    table = gate.DATA / "public/pro-v2-python/test.jsonl"
    raw = list(map(json.loads, table.read_text().splitlines()))
    previous = r.read(gate.ART / "protocol.json")["pro"]
    index = r.read(SOURCE)
    jobs = []
    seen = {x["instance_id"] for x in raw if x["instance_id"] in previous}
    for j, (idx, t, dimension, why) in enumerate(ROWS):
        item = raw[idx]
        iid = item["instance_id"]
        assert iid not in seen
        seen.add(iid)
        source = f"T{t:02d}"
        old = Path(index[source]["run"]).name
        issue = r.base.public_task(gate.ART.parent / "local-v371/panel.json", old)["issue"]
        desc = " ".join(item["problem_statement"].split())
        jobs.append(
            dict(
                target=iid,
                repo=item["repo"],
                public_row=idx,
                source=source,
                source_task=old,
                source_title=issue.splitlines()[0][:200],
                target_title=desc[:185],
                analogy=dimension,
                reason=why,
                task_digest=r.digest(gate.TASKS / iid / "instruction.md"),
                stage="pilot" if j < 4 else "reserved",
            )
        )
    assert (
        len(jobs) == 30
        and len(seen) == 45
        and set(Counter(x["repo"] for x in jobs).values()) == {10}
    )
    ART.mkdir(exist_ok=True, parents=True)
    with (ART / "targets.json").open("x") as f:
        json.dump(
            dict(
                sha256=r.digest(table),
                source_index=r.digest(SOURCE),
                rows=jobs,
                protocol="Public behavior analogy across repositories only. No claim of identical component. Runtime matching uses organizational evidence only. Do not expand before audit.",
                seeds=[37511, 37512],
                conditions=["S", "D0", "E0", "E1"],
            ),
            f,
            indent=2,
            ensure_ascii=False,
        )
        f.write("\n")


def controls():
    targets = r.read(ART / "targets.json")["rows"]
    names = {}
    for x in targets:
        if x["stage"] == "pilot":
            names.setdefault(x["repo"], []).append(x["target"])
    assert sum(map(len, names.values())) == 4
    gate.ART = ART
    with ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(gate.gate, repo, ids, len(ids), "v375-pilot") for repo, ids in names.items()
        ]
        for j in jobs:
            j.result()


if __name__ == "__main__":
    os.umask(0o077)
    dict(select=select, controls=controls)[sys.argv[1]]()
