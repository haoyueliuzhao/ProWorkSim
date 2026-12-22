"""Reproduce the incremental post-cut report from closed local runs. No online evaluation."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from report_v3562_snapshot import ROOT, code, fold, dump, short, flat
from measure_v351 import load

OUT = ROOT / "artifacts/local-v3566-review"
DOC = ROOT / "docs/experiments/v3562-close-v3566-audit.md"
OLD = ROOT / "artifacts/local-v3562-snapshot/ledger.csv"
GROUPS = ("A0", "A1", "A2", "A3", "B0", "B1", "B2")
ROLES = {
    "implement": "实现",
    "diagnose": "诊断",
    "integrate": "集成",
    "verify": "验证",
    "analyst": "分析",
}


def table(name, data):
    with (OUT / (name + ".csv")).open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def extract():
    OUT.mkdir(exist_ok=True)
    with OLD.open() as f:
        old = {(r["task"], r["arm"]) for r in csv.DictReader(f) if r["status"] == "scored"}
    catalog = defaultdict(dict)
    samples = {}
    ledger = []
    plans = []
    decisions = []
    for version in ("2", "5"):
        run = Path("runs") / ("local-v356r" + version)
        metrics = load(run / "metrics.json")
        assert not metrics.get("issues") and not metrics.get("errors")
        for r in metrics["rows"]:
            task, key = r["task"], r["arm"]
            if (task, key) in old:
                continue
            g = r["group"]
            d = run / "generation" / key / task
            ev = load(d / "timeline.json")
            op = next(e for e in ev if e["event_type"] == "opening")
            graph = op["graph"]
            lead = graph["integrator"]
            calls = Counter()
            seq = []
            if g in ("A2", "A3"):
                plans.append(dict(task=task, arm=key, graph=graph, opening=op["status"]))
                for e in ev:
                    if e["event_type"] == "graph_commit":
                        seq += e["order"][:1]
                    if e["event_type"] == "assessment":
                        dec = e.get("decision", {})
                        decisions.append(
                            dict(
                                task=task,
                                arm=key,
                                event=e["event_id"],
                                request=e["request"],
                                stage=e["snapshot"]["stage"],
                                attempt=e["attempt"],
                                status=e["status"],
                                decision=dec.get("action"),
                                order=dec.get("order"),
                                reason=e.get("reason"),
                            )
                        )
                assert len(seq) == r["counts"].get("priority", 0)
            for f in sorted(d.glob("calls/*/*/response.json")):
                actor = f.parents[1].name
                q = load(f.with_name("request.json"))
                response = load(f)
                u = response["usage"]
                calls.update(inputs=u["prompt_tokens"], outputs=u["completion_tokens"])
                ref = f"{run.name}/generation/{key}/{task}/calls/{actor}/{f.parent.name}"

                def add(k, v):
                    if not v:
                        return
                    section = catalog[k].setdefault(v, dict(example=ref, groups=Counter()))
                    section["groups"][g] += 1

                def sample(k, v):
                    samples.setdefault(k, dict(example=ref, value=v))

                msgs = q["messages"]
                sy = flat(msgs[0]["content"])
                tools = q.get("tools", [])
                if actor == "OSA":
                    calls["osa"] += 1
                    stage = tools[0]["function"]["name"] if len(tools) == 1 else "schedule"
                    body = json.loads(msgs[1]["content"])
                    add("osa/" + stage, sy)
                    sample("menu/" + stage, dict(input_fields=list(body), tools=tools))
                    if "correction" in body:
                        add("correction", body["correction"]["instruction"])
                        error = body["correction"]["error"]
                        if error.startswith("Keep all") or error.startswith("output limit"):
                            add("correction", error)
                    continue
                if not tools:
                    calls["summary"] += 1
                    left, sep, right = sy.partition("<EVENT>")
                    assert sep and "</EVENT>" in right
                    add("summary", left + "{{EVENTS}}" + right.rsplit("</EVENT>", 1)[-1])
                    continue
                calls["owner" if actor == lead else "peer"] += 1
                add("system", sy)
                label, common, raw, guide = flat(msgs[-1]["content"]).split("\n", 3)
                assert label == "CURRENT ORGANIZATION"
                s = json.loads(raw)
                ctx = s["coordination"]
                role = g + ("/owner" if actor == lead else "/peer")
                if "package" in s:
                    role += "/" + s["package"]["role"]
                add("guide/" + role, guide)
                add("common", common)
                for k in (
                    "access",
                    "comparison",
                    "overlap_warning",
                    "original_goal",
                    "next_action",
                ):
                    add(k, s.get(k))
                for k in ("reporting", "convention", "interpretation"):
                    add(k, ctx.get(k))
                add("note", ctx.get("export_state", {}).get("note"))
                add("question", s.get("independent_question", {}).get("question"))
                if len(msgs) == 4 and msgs[1]["role"] == "user":
                    sample(
                        "role/" + role,
                        {
                            k: s[k]
                            for k in (
                                "you",
                                "integrator",
                                "assignment",
                                "package",
                                "independent_question",
                                "output_contract",
                                "capabilities",
                            )
                            if k in s
                        },
                    )
                if "pending_comparison" in s and s["pending_comparison"]:
                    sample(
                        "pending",
                        dict(
                            fields=list(s),
                            pending_comparison=s["pending_comparison"],
                            own_recent_sources=s.get("own_recent_sources"),
                            guide=guide,
                        ),
                    )
                wk = flat(msgs[-2].get("content") or [])
                if wk.startswith("LOCAL WORKSPACE\n"):
                    area = json.loads(wk.split("\n", 1)[1])
                    for k in ("verification_guide", "review_guide", "patch_note", "runner_note"):
                        add(k, area.get(k))
                for t in tools:
                    fun = t["function"]
                    name = fun["name"]
                    props = fun["parameters"].get("properties", {})
                    add("description/" + name, fun["description"])
                    if name == "record_evidence":
                        name += "/" + ("reconcile" if "finding" in props else g)
                    if name == "share" and "reply_to" in props:
                        name += "/reply"
                    if name == "public_test" and "finding" in props:
                        name += "/candidate"
                    sample("tool/" + name, t)
                for msg in msgs:
                    if msg["role"] == "user":
                        txt = flat(msg.get("content") or [])
                        if txt.startswith(
                            (
                                "Your last response did not include",
                                "Your text did not submit.",
                                "A finish was requested.",
                                "Your prior finish coincided",
                                "Review outstanding handoffs",
                            )
                        ):
                            add("reminder", txt.split("[Finding ")[0].splitlines()[0])
                    if msg["role"] == "tool" and msg.get("name") == "record_evidence":
                        txt = flat(msg.get("content") or [])
                        if txt.startswith(
                            (
                                "Not recorded.",
                                "Private checkpoint saved.",
                                "Use a presented finding",
                                "Before peer access",
                                "Provide expected behavior",
                            )
                        ):
                            add("receipt", txt.splitlines()[0])
            assert calls["inputs"] + calls["outputs"] == r["tokens"]
            assert (
                sum(calls[k] for k in ("owner", "peer", "osa", "summary")) == r["usage"]["requests"]
            )
            ledger.append(
                dict(
                    task=task,
                    arm=key,
                    group=g,
                    seed=r["seed"],
                    owner=lead,
                    size=len(graph["team"]),
                    code=r["code"],
                    submitted=r["delivery"],
                    delivered=r["success"],
                    stop=r["termination"] or "interrupted",
                    tokens=r["tokens"],
                    seconds=round(r["seconds"], 2),
                    input_tokens=calls["inputs"],
                    output_tokens=calls["outputs"],
                    owner_calls=calls["owner"],
                    peer_calls=calls["peer"],
                    osa_calls=calls["osa"],
                    summary_calls=calls["summary"],
                    priority=" ".join(seq),
                    source=str(d),
                )
            )
    assert len(old) == 57 and len(ledger) == len({(x["task"], x["arm"]) for x in ledger}) == 111
    assert sum(x["osa_calls"] for x in ledger) == len(decisions)
    table("new", ledger)
    table("decisions", decisions)
    (OUT / "plans.json").write_text(dump(plans) + "\n")
    data = {k: [dict(text=t, **v) for t, v in bank.items()] for k, bank in sorted(catalog.items())}
    (OUT / "prompts.json").write_text(dump(dict(catalog=data, samples=samples)) + "\n")
    print("positions", len(ledger), "tokens", sum(x["tokens"] for x in ledger))
    print({k: len(v) for k, v in data.items()})
    print([k for k in samples if not k.startswith("role/")])


def appendix(rows, plans):
    data = load(OUT / "prompts.json")
    cat, samples = data["catalog"], data["samples"]

    def parts(*keys):
        texts = defaultdict(set)
        for k in keys:
            for record in cat.get(k, []):
                texts[record["text"]].update(record["groups"])
        return "\n".join("、".join(sorted(gs)) + "\n" + code(t) for t, gs in texts.items())

    def example(k):
        s = samples[k]
        return "请求位置 `" + s["example"] + "`\n" + code(dump(s["value"]), "json")

    lines = [
        '<a id="prompts"></a>',
        "## 附录　各 Agent 实际收到的提示词",
        "从新增 111 个回合的请求抽取。英文指令逐段去重，段前列出出现过的组。任务原文、动态历史和工具结果随现场变化，按角色列出实际输入示例和关键回执。摘要中的 {{EVENTS}} 代替原始事件。以下不含模型私有推理，也不把脚本探针作为线上提示词。此前 57 个回合见[前报附录](v3562-consolidated-review.md#prompts)。[逐段原文、请求位置与出现次数](../../artifacts/local-v3566-review/prompts.json)可定位到原始请求，重复进入历史的回执不代表重复执行。",
        "|组别|单人或交付人请求|其他成员请求|OSA 请求，含纠错|历史摘要请求|合计|\n|---|---:|---:|---:|---:|---:|",
    ]
    for g in GROUPS:
        ns = [
            sum(int(r[k + "_calls"]) for r in rows if r["group"] == g)
            for k in ("owner", "peer", "osa", "summary")
        ]
        lines[-1] += "\n|" + g + "|" + "|".join(map(str, ns + [sum(ns)])) + "|"
    lines.extend(
        [
            "### 附一　原生 OpenHands 与团队成员",
            "A0 用单人 Agent。其他组在相同的基础系统提示上增加当前分工、接收条件和可用工具。标记为 owner 的是交付人，peer 为伙伴。编号 A、B、C、D 是身份，与组名中的字母分开理解。",
            fold("共用系统提示全文", parts("system")),
            fold("CURRENT ORGANIZATION 下的环境与交付说明", parts("common")),
        ]
    )
    guides = defaultdict(list)
    for k in cat:
        if k.startswith("guide/"):
            for item in cat[k]:
                guides[item["text"]].append(k[6:])
    lines.append(
        fold(
            "各角色的实际行动指令，合并完全相同的文本",
            "\n".join("、".join(labels) + "\n" + code(t) for t, labels in guides.items()),
        )
    )
    lines.append(
        fold(
            "各组首轮的分工、独立问题和产出要求示例",
            "\n".join(
                "**" + k[5:] + "**\n\n" + example(k)
                for k in sorted(samples)
                if k.startswith("role/")
            ),
        )
    )
    lines.extend(
        [
            "### 附二　独立工作、交换证据与交付",
            "重点核查 B2 所要求的首次记录和交流后比较。提示中的判断要求、工具实际允许的字段以及失败返回分别列出。",
            parts("access", "comparison", "original_goal", "overlap_warning"),
            fold("七类独立检查问题和接下来的操作提示", parts("question", "next_action")),
            fold(
                "分享、附件、版本核查与公开测试说明",
                parts(
                    "reporting",
                    "convention",
                    "interpretation",
                    "note",
                    "verification_guide",
                    "review_guide",
                    "runner_note",
                    "patch_note",
                ),
            ),
            fold("已开放交流时，待比较对象与本人可用来源示例", example("pending")),
            "记录工具的关键回执与结束提醒。只取固定提示首行，省略其后具体消息。",
            parts("receipt", "reminder"),
            "### 附三　OSA 规划和中途调度",
            "以下来自 A2、A3。B 组没有 OSA。v356.4 的新调度约束仅做了离线检查，不能替换这里实际运行的指令。",
        ]
    )
    for k, title in [
        ("SELECT_TEAM", "A2 第一次选择成员与角色"),
        ("CONNECT_TEAM", "A2 第二次设置关系与依赖"),
        ("PLAN_WORK", "A3 一次规划成员、目标与成果"),
        ("schedule", "中途维持、暂缓或指定下一位行动人"),
    ]:
        lines.extend(
            [
                "#### " + title,
                parts("osa/" + k),
                fold("输入字段及实际可选操作示例", example("menu/" + k)),
            ]
        )
    lines.extend(
        [
            "#### 纠错要求与 A3 生成的成员目标",
            parts("correction"),
            fold(
                "新增八个 A3 开局分派的目标与预期成果",
                code(
                    dump(
                        {
                            short(p["task"]): p["graph"].get("work")
                            for p in plans
                            if p["arm"].startswith("A3")
                        }
                    ),
                    "json",
                ),
            ),
            "### 附四　成员工具与参数",
            "按工具用途各取一个实际参数示例。对象编号、可选成员等会随现场改变。下方另列所有出现过的工具说明文本。",
        ]
    )
    for k in sorted(samples):
        if k.startswith("tool/"):
            lines.append(fold(k[5:], example(k)))
    lines.extend(
        [
            fold(
                "各工具向模型展示的说明原文",
                "\n".join(
                    "**" + k[12:] + "**\n" + parts(k)
                    for k in sorted(cat)
                    if k.startswith("description/")
                ),
            ),
            "### 附五　历史摘要调用",
            parts("summary"),
        ]
    )
    return lines


def render():
    with (OUT / "new.csv").open() as f:
        rows = list(csv.DictReader(f))
    plans = load(OUT / "plans.json")
    with OLD.open() as f:
        prior = [r for r in csv.DictReader(f) if r["status"] == "scored"]
    byid = {(r["task"], r["arm"]): r for r in prior + rows}
    assert len(byid) == 168

    def status(r):
        if not r["code"]:
            return "评分超时" if r["submitted"] else "中断"
        if r["delivered"] in ("1", "True"):
            return "正确交付"
        if r["code"] in ("1", "True"):
            return "仅代码"
        return "错交" if r["submitted"] in ("1", "True") else "错且未交"

    def grid(groups):
        table = ["|任务|" + "|".join(groups) + "|", "|---|" + "---|" * len(groups)]
        for task in sorted({r["task"] for r in rows}):
            cells = [
                " / ".join(status(byid[task, g + "_" + seed]) for seed in ("356", "357"))
                for g in groups
            ]
            table.append("|" + short(task) + "|" + "|".join(cells) + "|")
        return "\n".join(table)

    lines = [
        "## 逐题核查",
        "每格按种子 356 / 357 排列。“仅代码”表示官方评分通过但没有正式提交，“错交”表示提交了错误代码。两次采样都保留。A 表为方便核对包含前报已列结果。[本次新增回合](../../artifacts/local-v3566-review/new.csv)单独列出，含终止原因、输入输出和本地轨迹目录。",
        "### 两次采样中的单人、固定双人与 OSA",
        grid(GROUPS[:4]),
        "### 补齐的 19 个 OSA 开局及实际调度",
        "均为种子 357。优先顺序按生效时间记录，重复字母代表同一人多次获得优先权。无调度可能因为只选一人、没有触发、维持分工或决策无效。详见[完整开局](../../artifacts/local-v3566-review/plans.json)及[逐次决策](../../artifacts/local-v3566-review/decisions.csv)。",
        "|题目|组|开局|实际分工|优先行动顺序|结果|\n|---|---|---|---|---|---|",
    ]
    for p in sorted(plans, key=lambda x: (x["arm"], x["task"])):
        t = p["task"]
        a = p["arm"]
        r = byid[t, a]
        team = "、".join(
            m["member"] + ROLES[m["role"]] + ("兼交付" if m["member"] == r["owner"] else "")
            for m in p["graph"]["team"]
        )
        lines[-1] += (
            f"\n|{short(t)}|{a[:2]}|{'自主生成' if p['opening'] == 'built' else '回退'}|{team}|{r['priority'] or '无'}|{status(r)}|"
        )
    lines.extend(
        [
            "### 固定双人的三种信息交换方式",
            grid(GROUPS[4:]),
            "## v356.5–v356.6 轨迹与缺陷审计",
            "为便于一次审阅，以下并入[内部逐轨迹分析](v3565-final-audit.md)的结果和修订建议。判断方向由 AI 在已知结果后编码，尚未进行独立人工盲审。[逐回合](../../artifacts/local-v3565-audit/positions.csv) · [工具调用](../../artifacts/local-v3565-audit/tool_calls.csv) · [验证回执](../../artifacts/local-v3565-audit/reviews.csv) · [源码来源](../../artifacts/local-v3565-audit/products.csv)",
        ]
    )
    full = DOC.with_name("v3565-final-audit.md").read_text()
    detail = full[full.index("## 一　结果") : full.index("本次只做离线审计")]
    detail = detail.replace(
        "上轮所说的 A 执行 42 次还包含", "若按执行器统计，A 的 42 次执行还包含"
    ).replace("用户看不到具体哪一项出错", "成员看不到具体哪一项出错")
    lines.append(
        "\n".join(
            "#" + line if line.startswith("##") else line for line in detail.splitlines()
        ).strip()
    )
    lines.extend(
        [
            "## 复核路径",
            "在保存原始运行记录的主项目目录运行 `python3 ../ProWorkSim-v3564/tools/coding_comparison/report_v3566.py`。[汇总脚本](../../tools/coding_comparison/report_v3566.py)用[上次的评分清单](../../artifacts/local-v3562-snapshot/ledger.csv)排除已报的 57 个回合，并按请求核对用量。[工具与产物分析](../../tools/coding_comparison/audit_v3565_final.py)按工具调用编号合并重复回执。原始轨迹保留在本地，本报告不启动新实验。",
        ]
    )
    lines.extend(appendix(rows, plans))
    marker = "<!-- generated -->"
    intro = DOC.read_text().split(marker)[0].rstrip()
    content = intro + "\n\n" + marker + "\n\n" + "\n\n".join(line.strip() for line in lines)
    DOC.write_text("\n".join(s.rstrip() for s in content.splitlines()) + "\n")


if __name__ == "__main__":
    extract()
    render()
