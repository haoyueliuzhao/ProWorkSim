"""Extract v353 request instructions and phase counts. Never export conversation bodies."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

from export_v351_prompts import flat, dump, read

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.runtime_contract import check_surface  # noqa: E402

OUT = ROOT / "artifacts/local-v353-review"
DOC = ROOT / "docs/experiments/v352r-v353-consolidated-review.md"
MARKER = "<!-- v353-prompt-appendix -->"
DIAGNOSTICS = {
    "v353r1-opening-check": "diag-first",
    "v353r1-routing-check": "diag-routes",
    "v353r1-no-draft-check": "diag-example",
    "v353r1-no-draft-fields": "diag-fields",
}


def sources():
    for run in ("local-v353", "local-v353r1", "local-v353r2"):
        root = ROOT / "runs" / run
        for opening in sorted(root.glob("opening/*/*")):
            if not opening.is_dir() or opening.is_symlink():
                continue
            yield "open-old" if run == "local-v353" else "open-new", opening
        for branch in sorted(root.glob("generation/*/*")):
            if not branch.is_dir():
                continue
            tag = branch.parent.name[:3]
            if (branch / "interruption.json").exists():
                tag += "-interrupted"
            elif run == "local-v353r2":
                tag += "-recovered"
            yield tag, branch
    for run, tag in DIAGNOSTICS.items():
        for d in sorted((ROOT / "runs" / run).iterdir()):
            if d.is_dir():
                yield tag, d


def collect():
    catalog = defaultdict(dict)
    samples = {}
    counts = defaultdict(Counter)
    roles = defaultdict(Counter)
    seen = set()
    for group, branch in sources():
        for p in sorted(branch.glob("calls/*/*/response.json")):
            resp = read(p)
            rid = resp["id"]
            assert rid not in seen, rid
            seen.add(rid)
            q = read(p.with_name("request.json"))
            member = p.parents[1].name
            source = dict(
                group=group,
                task=branch.name,
                path=str(p.parent.relative_to(ROOT)),
                member=member,
                request=rid,
            )

            def add(key, txt):
                item = catalog[key].setdefault(txt, dict(example=source, counts=Counter()))
                item["counts"][group] += 1

            def example(key, value):
                samples.setdefault(key, dict(example=source, value=value))

            messages = q["messages"]
            system = flat(messages[0]["content"])
            c = counts[group]
            c.update(total=1, tokens=resp["usage"]["total_tokens"])
            if member == "OSA":
                stage = "open" if not group.startswith("G") else group[:3]
                c["osa"] += 1
                add("osa/" + stage, system)
                state = json.loads(messages[1]["content"])
                example("osa_fields/" + stage, list(state))
                example("osa_tools/" + ("open-old" if group == "open-old" else stage), q["tools"])
                if stage == "open":
                    example("angles", dict(angles=state["angles"], outputs=state["outputs"]))
                if "correction" in state:
                    c["correction"] += 1
                    fix = state["correction"]
                    if "instruction" in fix:
                        add("retry", fix["instruction"])
                    if (
                        group in ("diag-example", "diag-fields")
                        or group == "open-old"
                        and "contacts" in str(fix.get("error"))
                    ):
                        example("fix/" + group, fix)
                    if "previous_build" in fix and group == "diag-routes":
                        example("fix/roster", fix)
                    if stage == "G10" and "Additional properties" in fix.get("error", ""):
                        example("fix/G10", fix)
                continue
            if not q.get("tools"):
                c["summary"] += 1
                head, sep, tail = system.partition("<EVENT>")
                assert sep and "</EVENT>" in tail
                add("summary", head + "{{EVENTS}}" + tail.rsplit("</EVENT>", 1)[1])
                continue
            state = check_surface(q)
            c["worker"] += 1
            add("worker", system)
            header, common, _, guide = flat(messages[-1]["content"]).split("\n", 3)
            assert header == "CURRENT ORGANIZATION" and state["you"] == member
            owner = member == state["integrator"]
            role = state["package"]["role"] + (" / owner" if owner else " / peer")
            ctx = state["coordination"]
            phase = ctx["phase"]
            roles[role][phase] += 1
            add("guide/" + role, guide)
            add("common", common)
            add("next", state["next_action"])
            for k in ("convention", "interpretation", "reporting"):
                if ctx.get(k):
                    add(k, ctx[k])
            if state.get("independent_question"):
                add("question", state["independent_question"]["question"])
            example("fields/" + phase, dict(state=list(state), coordination=list(ctx)))
            caps = state["capabilities"]
            c[phase] += 1
            c["finish_available"] += int(caps["finish"])
            c["share_available"] += int(caps["share"])
            c["reply_available"] += bool(caps["replies"])
            c["apply_available"] += bool(caps["apply_artifact"])
            c["old_immediate"] += int("exports that checkout immediately" in common)
            c["owner_window"] += bool(ctx.get("owner_window"))
            c["owner_finish"] += bool(ctx.get("owner_window") and caps["finish"])
            c["independent_finding"] += int(
                phase == "independent"
                and any("[Finding F" in flat(m["content"]) for m in messages if m["role"] == "user")
            )
            workspace = flat(messages[-2]["content"])
            if workspace.startswith("LOCAL WORKSPACE\n"):
                local = json.loads(workspace.split("\n", 1)[1])
                for k in ("patch_note", "verification_guide", "runner_note"):
                    if local.get(k):
                        add(k, local[k])
                example("workspace_fields", list(local))
            for m in messages:
                if m["role"] != "user":
                    continue
                text = flat(m["content"])
                if text.startswith(
                    (
                        "A finish was requested.",
                        "Review outstanding handoffs",
                        "Your prior finish coincided",
                    )
                ):
                    add("notice", text.split("[Finding ")[0].splitlines()[0])
            for tool in q["tools"]:
                fn = tool["function"]
                name = fn["name"]
                add("tool/" + name, fn["description"])
                if name == "share" and not caps["replies"]:
                    example("params/share-no-reply", fn["parameters"])
                else:
                    example("params/" + name, fn["parameters"])
    evidence = read(OUT / "final-evidence.json")
    assert (
        sum(c["tokens"] for k, c in counts.items() if not k.startswith("diag"))
        == evidence["physical_tokens"]
    )
    assert sum(c["tokens"] for k, c in counts.items() if k.startswith("diag")) == 43876
    return dict(
        counts=counts,
        roles=roles,
        samples=samples,
        prompts={k: [dict(text=t, **x) for t, x in a.items()] for k, a in catalog.items()},
    )


def appendix(data):
    parts = []
    add = parts.append
    prompts = data["prompts"]
    samples = data["samples"]
    totals = sum((Counter(v) for v in data["counts"].values()), Counter())

    def code(text):
        fence = chr(96) * 4
        s = text if isinstance(text, str) else dump(text)
        add(
            fence
            + ("text" if isinstance(text, str) else "json")
            + "\n"
            + "\n".join(t.rstrip() for t in s.splitlines())
            + "\n"
            + fence
        )

    def show(*keys):
        for key in keys:
            for v in prompts[key]:
                add("**" + key + " · " + str(sum(v["counts"].values())) + " 次**")
                code(v["text"])

    def sample(k):
        code(samples[k]["value"])

    def fold(title):
        add("<details>\n<summary>" + title + "</summary>")

    def end():
        add("</details>")

    add('<a id="prompts"></a>')
    add("## 附录　实际送给模型的提示词")
    add(
        f"共核对 {totals['total']:,} 个不同响应编号对应的请求。其中 OSA {totals['osa']:,} 次，成员 {totals['worker']:,} 次，历史摘要 {totals['summary']:,} 次。附录覆盖中断、恢复和单列诊断，次数会高于只计有效回合的表格。保留英文原文并合并重复段落，排版去掉行末空格。折叠区可展开。完整实例索引、请求编号、各组频数及原文见[提示词索引](../../artifacts/local-v353-review/prompts.json)。"
    )
    add(
        "这里展示固定提示、角色指导、实际出现的动态提示变体和工具参数样例。题面正文、代码内容、成员私人会话、模型推理和每轮变化的事实值不逐条复制。字段清单说明运行时还会附上哪些信息。脚本控制没有真实模型生成，不计入请求数。"
    )
    add("### A　OSA 如何决定开局")
    for group, title in [
        ("open-old", "最初的 4 个正式开局"),
        ("diag-first", "仅用于第一次诊断的版本"),
        ("open-new", "后续 20 个正式开局采用的版本"),
    ]:
        (row,) = [x for x in prompts["osa/open"] if group in x["counts"]]
        add("**" + title + "**　" + "、".join(k + " × " + str(n) for k, n in row["counts"].items()))
        code(row["text"])
    add("**首轮用户消息的状态字段**")
    sample("osa_fields/open")
    add("**可选分析角度与角色产物**")
    sample("angles")
    for typ, label in [("open-old", "原始 BUILD"), ("open", "新版 BUILD")]:
        fold(label + " 的实际工具定义")
        sample("osa_tools/" + typ)
        end()
    add("### B　建图失败后如何请求纠错")
    add(
        "下列为实际发出的 correction 字段。成员编号只对该次请求有效。最后一个版本用于没有完整原稿的分支。"
    )
    for name, label in [
        ("open-old", "旧版只反馈错误和当前状态"),
        ("roster", "带原方案纠错，示例来自四题复验"),
        ("diag-example", "无原稿时给出固定例子，单独试验后弃用"),
        ("diag-fields", "无原稿时说明字段，正式采用"),
    ]:
        fold(label)
        sample("fix/" + name)
        end()
    add("### C　OSA 中途决策的三版系统提示")
    add(
        "G00 开局后不再请求 OSA。其他三组共用项目状态信息，权限随组别变化。这里将 G10 最值得核对的维持操作与其纠错回执直接列出。"
    )
    for a, desc in [("G01", "仅调度"), ("G10", "仅结构"), ("G11", "联合调整")]:
        add("#### " + a + "　" + desc)
        show("osa/" + a)
        if a == "G10":
            add("**KEEP 的实际工具定义**")
            code(
                next(
                    t for t in samples["osa_tools/G10"]["value"] if t["function"]["name"] == "KEEP"
                )
            )
            add("**一次被拒绝后送回的纠错信息**")
            sample("fix/G10")
        fold(a + " 的状态字段和完整工具菜单示例")
        sample("osa_fields/" + a)
        sample("osa_tools/" + a)
        end()
    add("### D　成员共用的 OpenHands 系统提示")
    add("四组实际使用同一份英文系统提示。具体职责、可用工具和本次允许的参数由后续消息提供。")
    fold("展开完整系统提示")
    show("worker")
    end()
    add("### E　当前组织、成员角色与上下文")
    add(
        "成员请求尾部依次附加 LOCAL WORKSPACE 和 CURRENT ORGANIZATION。前者说明当前版本、可读补丁和测试入口，后者包含共同要求、组织状态及个人职责。"
    )
    fold("工作区、独立期、协作期与单人阶段的实际字段")
    for k in ["workspace_fields", "fields/independent", "fields/collaboration", "fields/solo"]:
        add("**" + k + "**")
        sample(k)
    end()
    add("**成员共同要求，按交付责任和可用通信能力变化**")
    show("common")
    add("**七类独立分析问题**")
    show("question")
    fold("下一步行动指导的全部变体")
    show("next")
    end()
    add(
        "**角色指导**　owner 为本轮持有最终导出权的人，peer 为其他成员。编号 A、B、C、D 可以换角色，角色名 integrate 也不自动授予交付权。每份请求按当时角色统计，包含中断和恢复。"
    )
    for role, cn in [
        ("implement", "实现"),
        ("diagnose", "诊断"),
        ("analyst", "替代解释与反例"),
        ("verify", "验证"),
        ("integrate", "整合"),
    ]:
        for which, text in [("owner", "兼交付人"), ("peer", "非交付人")]:
            k = role + " / " + which
            if k not in data["roles"]:
                continue
            c = data["roles"][k]
            fold(
                f"{cn} · {text}　独立 {c.get('independent', 0)} 次、协作 {c.get('collaboration', 0)} 次、单人阶段 {c.get('solo', 0)} 次"
            )
            show("guide/" + k)
            end()
    add("### F　证据、测试、消息和交付提示")
    show("convention", "interpretation", "reporting", "verification_guide", "patch_note")
    add("**收尾通知**　只取首行。相同通知可能出现在多次请求的历史中，次数不代表独立触发次数。")
    show("notice")
    add("### G　成员工具说明和参数")
    add(
        "说明列出实际出现的变体。参数展示一个现场的取值范围，成员和附件编号会随请求改变。share 另列可回复和无可回复编号两种情况。"
    )
    for k in sorted(key for key in prompts if key.startswith("tool/")):
        name = k[5:]
        fold(name + " 的提示和参数样例")
        show(k)
        if name == "share":
            add("**不能引用既有消息时**")
            sample("params/share-no-reply")
            add("**有合法回复对象时**")
        sample("params/" + name)
        end()
    add("### H　历史摘要模型的提示")
    add("用 {{EVENTS}} 代替每次待摘要的历史事件，保留模板中原有的示例。")
    show("summary")
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    data = read(OUT / "prompts.json") if "--from-index" in sys.argv else collect()
    (OUT / "prompts.json").write_text(dump(data) + "\n")
    body = DOC.read_text().split(MARKER)[0].rstrip()
    DOC.write_text(body + "\n\n" + MARKER + "\n\n" + appendix(data))
