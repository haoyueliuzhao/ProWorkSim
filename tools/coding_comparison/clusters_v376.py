"""Blind public specification matching. All row numbers refer to the frozen Pro V2 table."""

from pathlib import Path
import sys, random, collections, math, hashlib, json, re

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from intake_v376 import ART, RAW, read, fixed, sha, TASKS

# Mechanism, independently checkable contract, five distinct task indices.
# No hidden tests or solution paths drive cluster membership, order or difficulty.
MATCH = [
    ("文本过滤与编码", "区分保留、转义与转换的边界，核对输出", 67, 93, 119, 451, 597),
    ("结构化输入解析", "验证缺项或歧义分隔符时解析与错误处理", 70, 105, 380, 397, 603),
    ("无效输入与诊断", "区分错误类别和输入来源，避免静默失败", 42, 96, 118, 579, 611),
    ("标识符有效性", "区分非法标识和可接受别名，查验下游识别", 48, 116, 408, 440, 49),
    ("平台探测与选择", "分清探测来源、缺失值、平台分支及回退", 50, 71, 86, 97, 582),
    ("异步状态与资源收尾", "协调异步完成、重复与释放，检查副作用", 54, 65, 87, 615, 625),
    ("配置透传与兼容", "从用户选项追踪至实际消费者，保留默认行为", 56, 80, 410, 581, 622),
    ("导入字段保真", "追踪外部记录中缺失的字段到规范化结果", 382, 389, 395, 407, 448),
    ("实体匹配与误合并", "以相似但不等价的记录区分同一实体和误匹配", 386, 387, 400, 402, 404),
    ("元数据归一化", "规范化原始数据后保留可区分的字段或标签", 381, 419, 423, 426, 427),
    ("查询构造与索引", "从查询输入追踪至索引、分词或结果输出", 393, 415, 418, 421, 430),
    ("模型与服务边界重构", "抽离公共职责并验证既有调用者不退化", 90, 388, 391, 456, 601),
    ("版本与日期条件", "版本阈值、时间点或兼容分支的边界判定", 112, 438, 443, 567, 632),
    ("外部资源选择", "按路径、来源或格式识别有效资源，验证缺失行为", 57, 392, 583, 602, 570),
    ("表示与用户输出", "输出内容与原始状态一致，保留既有消费者语义", 44, 92, 406, 568, 591),
    ("嵌套对象与属性读取", "对象类型或层级不同，仍需正确查找及保留属性", 53, 63, 416, 444, 450),
    ("配置读取与默认值", "配置声明、环境覆盖和有效运行值保持一致", 179, 187, 196, 197, 200),
    ("配置合法性与报错", "验证类型、引用及错误定位，区分配置错误类型", 191, 203, 225, 229, 239),
    ("导入导出往返", "序列化后保留标识和版本，兼容旧值", 173, 177, 218, 228, 242),
    ("运行时观测字段", "上游状态经事件结构传给下游并保留具体上下文", 178, 181, 184, 206, 241),
    ("缓存与失效", "缓存位置、有效期与刷新行为不能破坏原有读取", 176, 237, 467, 468, 473),
    ("后台任务生命周期", "初始化、异常、取消及结束后不再继续工作", 201, 205, 217, 223, 236),
    ("后端交互与适配层", "支持另一种后端或注入方式，旧调用入口仍需可用", 208, 233, 238, 470, 482),
    ("多值与缺省媒体字段", "追踪扫描、存储和读取时的兼容性与回退", 458, 461, 479, 492, 506),
    ("行为策略与可配置选项", "使写死的行为能按配置切换，并验证默认路径", 220, 249, 465, 486, 496),
    ("客户端状态同步", "对照切换前后状态，确认控件与底层对象同步", 120, 128, 139, 158, 151),
    ("消息内容与展示", "从消息对象或编辑状态到可见内容，查找特殊输入", 123, 133, 146, 154, 165),
    ("资源生命周期与重复操作", "创建、迁移或清理后检查重复项和残留引用", 6, 7, 19, 21, 31),
    ("集合查询与批处理", "保证批量操作、筛选或返回结构与单项语义一致", 9, 14, 15, 29, 33),
    ("交互控件与界面复用", "组件重构或新增时保留现有交互与呈现", 121, 125, 148, 153, 157),
]


def audit():
    xs = read(ART / "catalog.json")["rows"]
    positions = [i for _, _, *g in MATCH for i in g]
    assert len(positions) == len(set(positions)) == 150
    assert not [i for i in positions if xs[i]["previous"]]
    assert all(len({xs[i]["lang"] for i in g}) == 1 for _, _, *g in MATCH)

    # Black-box identity screen only. Never export patch contents.
    def signature(i):
        raw = (TASKS / xs[i]["iid"] / "solution/gold_patch.diff").read_bytes()
        return sha(
            b"\n".join(line for line in raw.splitlines() if not line.startswith((b"index ", b"@@")))
        )

    for tag, fn in [("statement", lambda i: xs[i]["issue"]), ("normalized_patch", signature)]:
        seen = {fn(i) for i, x in enumerate(xs) if x["previous"]}
        for i in positions:
            assert fn(i) not in seen, (i, tag)
            seen.add(fn(i))
    print(
        collections.Counter(xs[i]["lang"] for i in positions),
        collections.Counter(xs[i]["repo"] for i in positions),
        sum(xs[i]["hard"] for i in positions),
    )
    return xs


def plan():
    catalog = audit()
    groups = ["G1", "G2", "G3", "G4", "G5"]
    rng = random.Random(376)
    lengths = sorted(x["public_size"] for x in catalog)

    def f(i):
        x = catalog[i]
        return (
            x["repo"],
            "hard" if x["hard"] else "regular",
            "length_" + str(sum(x["public_size"] > lengths[j] for j in [214, 428])),
        )

    target = collections.Counter(k for _, _, *g in MATCH for i in g for k in f(i))

    def cost(c):
        return sum((c[k] - v / 5) ** 2 * (30 if k == "hard" else 1) for k, v in target.items())

    best = None
    for repeat in range(12):
        pos = [rng.sample(g, 5) for _, _, *g in MATCH]
        counts = [collections.Counter(k for row in pos for k in f(row[j])) for j in range(5)]
        scores = list(map(cost, counts))
        for n in range(3400):
            row = rng.choice(pos)
            a, b = rng.sample(range(5), 2)
            ca, cb = counts[a].copy(), counts[b].copy()
            ca.subtract(f(row[a]))
            ca.update(f(row[b]))
            cb.subtract(f(row[b]))
            cb.update(f(row[a]))
            u, v = cost(ca), cost(cb)
            delta = u + v - scores[a] - scores[b]
            if delta <= 0 or rng.random() < math.exp(-delta / (0.01 + 5 * (1 - n / 3400) ** 2)):
                counts[a], counts[b] = ca, cb
                scores[a], scores[b] = u, v
                row[a], row[b] = row[b], row[a]
        if best is None or sum(scores) < best[0]:
            best = (sum(scores), pos, counts)
    _, pos, counts = best
    assert all(x["hard"] == 2 for x in counts)
    clusters = [
        dict(
            cluster=f"C{j + 1:02d}", mechanism=x[0], contract=x[1], stages=dict(zip(groups, pos[j]))
        )
        for j, x in enumerate(MATCH)
    ]
    fixed(
        ART / "allocation.json",
        dict(
            catalog=sha((ART / "catalog.json").read_bytes()),
            clusters=clusters,
            balance=dict(zip(groups, counts)),
            protocol="Public grouping by mechanism, 2 HARD-51 per stage plus public instruction length terciles and repository balancing. Provisional until language calibration, controls and freeze.",
        ),
    )
    print("G1", [(i, catalog[i]["repo"].split("/")[1]) for i in [x[0] for x in pos]])


if __name__ == "__main__":
    plan()
