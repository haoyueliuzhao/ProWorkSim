"""Reconcile v363–v365 scored trials and rebuild the Markdown appendix from model requests."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import sys

from audit_v357_v362 import extract, flat

CODE = Path(__file__).resolve().parents[2]
OUT = CODE / "artifacts/local-v363-v365-audit"
REPORT = CODE / "docs/experiments/v363-v365-audit.md"
MARK = '<a id="prompts"></a>'
VERSIONS = (363, 364, 365)


def read(p):
    return json.loads(p.read_bytes())


def write(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def totals(rows):
    fields = "code delivery success sent presented applied".split()
    return dict(
        runs=len(rows),
        **{k: sum(r[k] for r in rows) for k in fields},
        usage=sum((Counter(r["usage"]) for r in rows), Counter()),
        decisions=sum((Counter(r["decisions"]) for r in rows), Counter()),
        windows=sum((Counter(r["windows"]) for r in rows), Counter()),
    )


def collect(data):
    prompts = defaultdict(lambda: defaultdict(Counter))
    rows = []
    menus = defaultdict(Counter)
    selection = read(CODE / "artifacts/local-v365/protocol.json")["tasks"]
    for v in VERSIONS:
        root = data / "runs" / f"local-v{v}"
        protocol = read(CODE / f"artifacts/local-v{v}/protocol.json")
        metric = read(root / "metrics.json")
        assert protocol["jobs"] == [[x["instance"], x["arm"]] for x in metric["rows"]]
        for row in metric["rows"]:
            iid, arm = row["instance"], row["arm"]
            d = root / "generation" / arm / iid
            term = read(d / "terminal.json")
            grade = read(root / "scores" / arm / iid / "score.json")
            assert term["finished"] == row["delivery"] and grade["resolved"] == row["code"]
            assert row["success"] == (grade["resolved"] and term["finished"])
            assert row["balanced"] and term["tokens"] == row["usage"]["total"]
            events = read(d / "timeline.json")
            windows = Counter()
            for e in events:
                if e["event_type"] == "organization_result":
                    windows[e["status"]] += 1
                if (
                    e["event_type"] == "partner_decision"
                    and e["status"] == "accepted"
                    and e["attempt"] == 2
                ):
                    windows["corrected"] += 1
            usage = Counter()
            calls = Counter()
            for path in sorted((d / "calls").glob("*/*/request.json")):
                actor = path.parents[1].name
                env = read(path)
                u = read(path.with_name("response.json"))["usage"]
                usage.update(
                    inputs=u["prompt_tokens"],
                    outputs=u["completion_tokens"],
                    requests=1,
                    total=u["total_tokens"],
                )
                usage[actor] += u["total_tokens"]

                def add(kind, text):
                    if isinstance(text, str) and text:
                        prompts[kind][text][f"v{v}/{arm}/{actor}"] += 1

                if actor == "OSA":
                    calls["osa"] += 1
                    raw = flat(env["messages"][0]["content"])
                    policy = protocol["policy"]["osa"]
                    tools = [x["function"] for x in env["tools"]]
                    parts = [x["name"] + ": " + x["description"] for x in tools]
                    assert raw == policy + "\n" + "\n".join(parts)
                    add("osa", policy)
                    for tool in tools:
                        if tool["name"] != "ADD_MEMBER":
                            continue
                        spec = tool["parameters"]["$defs"]["IndependentWork"]["properties"]
                        for key, field in spec.items():
                            if "description" in field:
                                add("osa_args", key + " — " + field["description"])
                    for part in parts:
                        add("menu", part)
                    menus[str(v)][" ".join(x["name"] for x in tools)] += 1
                    state = json.loads(env["messages"][1]["content"])
                    add("state_keys", ", ".join(state.keys()))
                    add("version_rule", state.get("verification", {}).get("rule"))
                    continue
                kind = "worker" if env.get("tools") else "summary"
                calls[kind] += 1
                extract(env, actor, add)
                if kind == "worker":
                    view = json.loads(flat(env["messages"][-1]["content"]).split("\n", 3)[2])
                    if v == 365:
                        spec = view.get("assignment", {})
                        for f in ("objective", "expected_output"):
                            add(f, spec.get(f))
                    for key in ["rule", "history"]:
                        add("version_rule", view.get("verification_feedback", {}).get(key))
                    add(
                        "limits",
                        json.loads(flat(env["messages"][-2]["content"]).split("\n", 1)[1]).get(
                            "testing_limits"
                        ),
                    )
            assert dict(usage) == row["usage"], (iid, usage, row["usage"])
            rows.append(
                dict(
                    version=v,
                    instance=iid,
                    arm=arm,
                    peak=row["peak"],
                    roster=row["roster"],
                    delivery_status=term["delivery_status"],
                    windows=windows,
                    calls=calls,
                    **{
                        k: row[k]
                        for k in "code delivery success sent presented applied usage decisions".split()
                    },
                )
            )
    assert len(rows) == 36 and len({r["instance"] for r in rows}) == 8
    groups = {
        f"v{v}/{a}": totals([r for r in rows if r["version"] == v and r["arm"] == a])
        for v, a in dict.fromkeys((r["version"], r["arm"]) for r in rows)
    }
    shared = {
        f"v{v}/D": totals(
            [
                r
                for r in rows
                if r["version"] == v and r["instance"] in selection and r["arm"] == "D"
            ]
        )
        for v in VERSIONS
    }
    usage = sum((Counter(r["usage"]) for r in rows), Counter())
    requests = sum((Counter(r["calls"]) for r in rows), Counter())
    assert sum(requests.values()) == usage["requests"]
    for kind, expected in (
        ("system", "worker"),
        ("guide", "worker"),
        ("summary", "summary"),
        ("osa", "osa"),
    ):
        assert sum(sum(counts.values()) for counts in prompts[kind].values()) == requests[expected]
    summary = dict(groups=groups, matched_dynamic=shared, usage=usage, requests=requests, rows=rows)
    write(OUT / "summary.json", summary)
    index = {
        k: [
            dict(
                text=t,
                sha256=hashlib.sha256(t.encode()).hexdigest(),
                uses=dict(sorted(count.items())),
            )
            for t, count in sorted(texts.items(), key=lambda p: (-sum(p[1].values()), p[0]))
        ]
        for k, texts in prompts.items()
    }
    write(OUT / "prompts.json", dict(items=index, osa_menus=menus))
    return summary, index, menus


def appendix(data, index, menus):
    src = REPORT.read_text().split(MARK)[0].rstrip() if REPORT.exists() else ""
    lines = [src, "", MARK, "", "## 附录　各个 Agent 实际收到的提示词", ""]
    out = lines.append
    c = data["requests"]
    out(
        f"逐份核对 {sum(c.values()):,} 份请求，含 {c['worker']:,} 份成员工作请求、{c['osa']} 份 OSA 请求和 {c['summary']} 份历史摘要请求。以下按相同英文原文合并。折叠项可展开。纯文本编辑器中可以直接查看。"
    )
    out("")
    out(
        "单人组只有 A。固定组与动态组的 A 均负责集成，B、C、D 是实际入组的伙伴。组名 D 和成员名 D 含义不同。标注采用版本／组别／成员，次数指请求中出现的次数。完整的分组频次、文本摘要值和实际菜单见[提示词索引](../../artifacts/local-v363-v365-audit/prompts.json)。"
    )
    out("")
    out(
        "本附录保留系统提示、角色指令、组织动作说明和固定执行提示。不同问题的原文、工作区路径、预算、历史消息、动态状态、工具参数及纠错数据按需另查原始记录。摘要模板的事件序列用 {{EVENTS}} 代替。没有收入模型推理正文。所有下列文本仅为研究资料。"
    )
    out("")

    def block(title, text, fold=True):
        if fold:
            out("<details>\n<summary>" + title + "</summary>\n")
        else:
            out("#### " + title + "\n")
        out("````text\n" + text + "\n````\n")
        if fold:
            out("</details>\n")

    def label(r):
        return "、".join(f"{k} × {v}" for k, v in r["uses"].items())

    def total(r):
        return sum(r["uses"].values())

    out("### 附一　组织策略 OSA\n")
    out(
        "OSA 每次看到一段固定策略，后面逐行追加当时可选的动作。下方依次给出三版策略和实际动作原文。每次追加行的顺序与工具列表相同，已逐请求核对。\n"
    )
    for r in sorted(index["osa"], key=label, reverse=True):
        block(label(r), r["text"], not label(r).startswith("v365"))
    canonical = {r["text"].split(":")[0]: r["text"] for r in index["menu"]}
    assert len(canonical) == len(index["menu"])
    block(
        "动作说明全集，实际按当次菜单取子集",
        "\n".join(
            canonical[k]
            for k in ("KEEP", "ADD_MEMBER", "REVISE_ASSIGNMENT", "PAUSE", "END", "ROUTE")
        ),
        False,
    )
    for v in sorted(menus, reverse=True):
        block(
            f"v{v} 的实际菜单与请求次数",
            "\n".join(f"{n:>3}   {t}" for t, n in menus[v].most_common()),
        )
    for field, title in (
        ("state_keys", "OSA 决策输入的字段名"),
        ("osa_args", "增员时实际给出的参数说明"),
    ):
        block(title, "\n\n".join(label(r) + "\n" + r["text"] for r in index[field]))
    out("### 附二　v365 负责人、伙伴与候选反证\n")
    out(
        "下列为成员请求末尾的完整角色段。独立起步、正常调查、候选反证、补丁交付、催回报和负责人收尾的组合分别列出。\n"
    )
    policy = read(CODE / "artifacts/local-v365/protocol.json")["policy"]

    def roles(r):
        t = r["text"]
        if t == policy["owner"]:
            return "负责人 A"
        if t.startswith("Only you"):
            return "负责人独自收尾"
        if t.startswith("There is no"):
            return "空工作区的最后选择"
        if t.startswith("Decide now"):
            return "负责人提交或放弃"
        if t.startswith(("Start independently", policy["first"])):
            return "伙伴独立起步"
        if t.startswith("You own"):
            return "负责人 A"
        tags = ["伙伴调查"]
        if policy["challenge"] in t:
            tags.append("候选反证")
        if "Use the current review_binding" in t:
            tags.append("版本核对")
        if "Independently derive" in t:
            tags.append("替代解释")
        if policy["implement"] in t:
            tags.append("实现")
        if policy["report"] in t:
            tags.append("回报")
        return "、".join(tags)

    def recent(r):
        return any(k.startswith("v365/") for k in r["uses"])

    for r in sorted(
        filter(recent, index["guide"]),
        key=lambda r: (roles(r) != "负责人 A", roles(r) != "伙伴独立起步", -total(r)),
    ):
        block(
            roles(r) + " · " + label(r),
            r["text"],
            r["text"] not in (policy["owner"], policy["first"], policy["peer"])
            and not (policy["challenge"] in r["text"] and total(r) > 40),
        )
    for field, title in (
        ("objective", "v365 各成员收到的任务问题"),
        ("expected_output", "v365 输出要求"),
    ):
        block(title, "\n\n".join(label(r) + "\n" + r["text"] for r in index[field]))
    out("### 附三　v363、v364 的历史角色段\n")
    out("此处只列前节没有重复列出的角色段。跨版本相同的收尾指令见附二。\n")
    for r in index["guide"]:
        if not recent(r):
            block(roles(r) + " · " + label(r), r["text"])
    out("### 附四　共用系统与工作区提示\n")
    for kind, name in [
        ("system", "OpenHands 系统提示全文"),
        ("common", "工作区与提交权限"),
        ("access", "独立阶段可见范围"),
        ("next_action", "下一步行动"),
        ("reporting", "回报对象"),
        ("verification_guide", "公开测试"),
        ("review_guide", "同版检查"),
        ("patch_note", "补丁读取与采用"),
        ("limits", "验证限制"),
        ("version_rule", "版本比较"),
        ("reminder", "无改动提醒"),
        ("summary", "历史摘要模板"),
    ]:
        for r in index.get(kind, []):
            versions = "、".join(sorted({k.split("/")[0] for k in r["uses"]}))
            block(f"{name} · {versions} · {total(r):,} 次", r["text"])
    REPORT.write_text("\n".join(lines).rstrip() + "\n")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    summary, index, menus = collect(Path(sys.argv[1]))
    appendix(summary, index, menus)
    print(summary["requests"], summary["usage"])
