"""Technical match revision from public specifications only. Never load scores or solutions."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os, sys, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from targets_v375 import ART, gate, r, SOURCE
from curate_v372 import fixed

# Map to one independently qualified source in EACH generator. Retain the
# public anchors, distinct contract and the strength decided before sampling.
MATCH = {
    172: (
        "cli",
        "--enable-features",
        "CLI 重组必须保留原用户选项",
        "启动参数重建不能漏掉原选项",
        "合并重复开关时仍要保留所有用户值",
        "合并开关，不涉及数据库或模块解析",
    ),
    148: (
        "cli",
        "FnToCLI",
        "CLI 和目标函数间传参必须保留原输入结构",
        "包装层不能改变调用对象和参数所表示的输入",
        "下游解析器必须实际收到多值参数及其类型",
        "参数解析方向相反，列表与路径类型为额外约束",
    ),
    38: (
        "cli",
        "_get_shebang",
        "启动行必须保留原解释器及附带参数",
        "脚本启动不能把明确的解释器替换为通用入口",
        "选项必须位于解释器后并保留顺序",
        "涉及 shebang 而非进程参数数组",
    ),
    76: (
        "adjacent",
        "finder",
        "模块解析时参数不兼容导致入口失败",
        "模块查找及其委托目标受调用参数影响",
        "向下游传了接口不接受的参数",
        "不是 CLI 启动流程，单列为相邻问题",
    ),
}


def select():
    source = r.read(SOURCE)
    design = r.read(ART / "targets.json")
    selected = []
    for tag, key in [("E0", "T15"), ("E1", "T29")]:
        book = r.read(ART.parent / (tag + "-reviewed.json"))
        (card,) = [x for x in book["revisions"] if x["packet"] == key]
        issue = r.base.public_task(
            ART.parent.parent / "local-v371/panel.json", Path(source[key]["run"]).name
        )["issue"]
        selected.append(dict(arm=tag, source=key, lesson=card["id"], issue=issue.splitlines()[0]))
    table = gate.DATA / "public/pro-v2-python/test.jsonl"
    assert r.digest(table) == design["sha256"]
    new = json.loads(table.read_text().splitlines()[38])
    iid = new["instance_id"]
    assert iid not in r.read(ART.parent.parent / "local-v374/protocol.json")["pro"] and iid not in {
        x["target"] for x in design["rows"]
    }
    design["rows"] = [x for x in design["rows"] if x["public_row"] != 31] + [
        dict(
            target=iid,
            repo=new["repo"],
            public_row=38,
            task_digest=r.digest(gate.TASKS / iid / "instruction.md"),
        )
    ]
    assert len(design["rows"]) == 30
    ordered = []
    for n, (level, anchor, behavior, a, b, c) in MATCH.items():
        (row,) = [x for x in design["rows"] if x["public_row"] == n]
        path = gate.TASKS / row["target"] / "instruction.md"
        assert r.digest(path) == row["task_digest"] and anchor in path.read_text()
        ordered.append(
            dict(
                target=row["target"],
                repo=row["repo"],
                public_row=n,
                level=level,
                task_digest=row["task_digest"],
                anchor=anchor,
                behavior=behavior,
                E0_link=a,
                E1_link=b,
                difference=c,
            )
        )
    fixed(
        ART / "pilot.json",
        dict(
            initial=r.digest(ART / "targets.json"),
            sources=selected,
            rows=ordered,
            retained=[x["target"] for x in design["rows"] if x["public_row"] not in MATCH],
            amendment="Public-only reassessment before generation. Replaces 90 and 57 with 148 and 38. 38 takes the place of draft reserve 31 in the 30-task pool. CLI primary, adjacent reported separately.",
        ),
    )


def controls():
    gate.ART = ART / "additional"
    gate.ART.mkdir(exist_ok=True)
    extra = [x for x in r.read(ART / "pilot.json")["rows"] if x["public_row"] in (148, 38)]
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(gate.gate, x["repo"], [x["target"]], 1, "v375-matched") for x in extra]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    os.umask(0o077)
    dict(select=select, controls=controls)[sys.argv[1]]()
