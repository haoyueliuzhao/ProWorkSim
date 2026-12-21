"""Build a prompt appendix from recorded public instructions, without conversation histories."""

from collections import Counter, defaultdict
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v351"
OUT = ROOT / "artifacts/local-v351-review"
DOC = ROOT / "docs/experiments/v349-v351-consolidated-review.md"
MARKER = "<!-- v351-prompt-appendix -->"


def read(path):
    return json.loads(path.read_bytes())


def flat(value):
    if isinstance(value, str):
        return value
    return "\n".join(x["text"] for x in value if x.get("type") == "text")


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def collect():
    catalog = defaultdict(dict)
    examples = {}
    counts = Counter()
    roles = defaultdict(Counter)
    mismatches = Counter()
    exposure = defaultdict(Counter)
    multi = Counter()
    seen = set()
    files = sorted(
        list(RUN.glob("opening/*/*/calls/*/*/response.json"))
        + list(RUN.glob("generation/*/*/calls/*/*/response.json"))
    )
    for file in files:
        section, group, task, _, member, _, _ = file.relative_to(RUN).parts
        if section == "opening":
            group = "opening-" + group
        q = read(file.with_name("request.json"))
        rid = read(file)["id"]
        assert rid not in seen
        seen.add(rid)
        ref = dict(task=task, group=group, actor=member, request_id=rid)
        messages = q["messages"]
        system = flat(messages[0]["content"])

        def add(k, s):
            row = catalog[k].setdefault(s, dict(example=ref, counts=Counter()))
            row["counts"][group] += 1

        def sample(k, value):
            examples.setdefault(k, dict(example=ref, value=value))

        if member == "OSA":
            state = json.loads(messages[1]["content"])
            stage = "opening" if section == "opening" else "update"
            counts[stage] += 1
            add("osa", system)
            sample("osa_fields_" + stage, list(state))
            sample("osa_tools_" + stage, q["tools"])
            sample("angles", dict(angles=state["angles"], outputs=state["outputs"]))
            if "correction" in state:
                add("correction", state["correction"]["error"])
                sample("correction_" + stage, state["correction"])
            continue
        if not q.get("tools"):
            counts["summary"] += 1
            head, sep, tail = system.partition("<EVENT>")
            assert sep and "</EVENT>" in tail
            add("summary", head + "{{EVENTS}}" + tail.rsplit("</EVENT>", 1)[1])
            continue
        counts["worker"] += 1
        add("worker", system)
        header, common, body, guide = flat(messages[-1]["content"]).split("\n", 3)
        assert header == "CURRENT ORGANIZATION"
        state = json.loads(body)
        assert state["you"] == member
        add("common", common)
        role = state["package"]["role"] + (
            " / lead" if state["integrator"] == member else " / peer"
        )
        add("guide/" + role, guide)
        ctx = state["coordination"]
        phase = ctx["phase"]
        roles[role][phase] += 1
        c = exposure[group]
        tools = {v["function"]["name"]: v["function"] for v in q["tools"]}
        c["workers"] += 1
        if "exports that checkout immediately" in common:
            c["immediate_finish"] += 1
        if "Use reply_to" in str(state["next_action"]):
            c["mentions_reply"] += 1
            if "share" not in tools:
                c["no_share"] += 1
            elif "reply_to" not in tools["share"]["parameters"]["properties"]:
                c["no_reply_id"] += 1
            else:
                c["can_reply"] += 1
        if phase == "independent":
            c["private"] += 1
            c["private_with_finding"] += int(
                any("[Finding F" in flat(m["content"]) for m in messages if m["role"] == "user")
            )
        if (
            state["you"] == state["integrator"]
            and ctx.get("remaining_team_tokens", 5000000) < 250000
        ):
            c["late_lead"] += 1
            if "finish" in tools:
                c["late_finish_available"] += 1
        sample("fields_" + phase, dict(state=list(state), coordination=list(ctx)))
        for key in ["convention", "interpretation", "reporting"]:
            if ctx.get(key):
                add(key, ctx[key])
        if isinstance(state["next_action"], str):
            add("next", state["next_action"])
        contract = state.get("independent_question")
        if contract:
            add("question", contract["question"])
            if len(state["output_contract"]["report_to"]) > 1:
                mismatches[group] += 1
                multi[group + "/" + task + "/" + member] += 1
            if (
                task.endswith("-7889")
                and group == "D2"
                and member == "C"
                and contract["consumer"] == "B"
                and "A" in state["output_contract"]["report_to"]
            ):
                sample(
                    "sphinx",
                    dict(
                        independent_question=contract,
                        output_contract=state["output_contract"],
                        direct=state["direct"],
                    ),
                )
        text = flat(messages[-2]["content"])
        if text.startswith("LOCAL WORKSPACE\n"):
            local = json.loads(text.split("\n", 1)[1])
            for key in ("patch_note", "verification_guide"):
                if key in local:
                    add(key, local[key])
        for msg in messages:
            if msg["role"] != "user":
                continue
            txt = flat(msg["content"])
            if txt.startswith(
                (
                    "A finish was requested.",
                    "Review outstanding handoffs",
                    "Your prior finish coincided",
                )
            ):
                add("notice", txt.split("[Finding ")[0].splitlines()[0])
        for t in q["tools"]:
            fn = t["function"]
            name = fn["name"]
            add("tool/" + name, fn["description"])
            if name != "share" or "reply_to" in fn["parameters"]["properties"]:
                sample("tool/" + name, fn)
    assert len(seen) == read(OUT / "audit.json")["physical"]["requests"]
    return dict(
        counts=counts,
        roles=roles,
        multi_recipient_requests=mismatches,
        multi_recipient_by_member=multi,
        exposure=exposure,
        examples=examples,
        prompts={k: [dict(text=s, **v) for s, v in rows.items()] for k, rows in catalog.items()},
    )


def appendix(data):
    parts = []
    add = parts.append

    def literal(v):
        fence = chr(96) * 4
        text = v if isinstance(v, str) else dump(v)
        add(
            fence
            + ("text" if isinstance(v, str) else "json")
            + "\n"
            + "\n".join(s.rstrip() for s in text.splitlines())
            + "\n"
            + fence
        )

    def sample(k):
        literal(data["examples"][k]["value"])

    def show(*names):
        groups = defaultdict(list)
        for name in names:
            for v in data["prompts"][name]:
                groups[v["text"]].append((name, v))
        for text, items in groups.items():
            labels = " · ".join(
                k.split("/", 1)[-1] + " × " + str(sum(v["counts"].values())) for k, v in items
            )
            add("**" + labels + "**")
            literal(text)

    def details(title):
        add("<details>\n<summary>" + title + "</summary>")

    def end():
        add("</details>")

    add("## 附录　实际发给各 Agent 的提示词")
    add(
        "从 9,605 次实际请求提取。英文保留原文并合并相同段落，排版去掉行尾空白。每段后缀为该文本在对应位置的出现次数。动态 Issue、成员历史、工具输出和私有推理不复制。字段清单和参数采用具体请求样例，编号和枚举会随现场变化。完整段落、分组计数与示例请求 ID 见[提示词索引](../../artifacts/local-v351-review/prompts.json)。"
    )
    add("### A　OSA 开局及中途决策")
    add(
        "开局 31 次请求，中途 297 次。两阶段共享系统指令。开局只开放 BUILD，中途开放 KEEP、CHANGE、ABSTAIN。实际发送给 OSA 的第二条消息是项目状态 JSON。"
    )
    show("osa")
    add("**可选分析视角与预期成果**")
    sample("angles")
    for k, title in [("opening", "开局建图"), ("update", "中途评估")]:
        add("**" + title + "的状态字段样例**")
        sample("osa_fields_" + k)
        details(title + "的完整工具参数样例")
        sample("osa_tools_" + k)
        end()
    details("校验失败后返回的纠错内容")
    add(
        "下一次请求中的 correction 对象含具体错误、当前成员及可选事件。下方为两阶段各一个实例，以及所有不同的错误文本。个别编号只适用于其原始现场。"
    )
    sample("correction_opening")
    sample("correction_update")
    literal(
        "\n".join(
            str(sum(v["counts"].values())) + " × " + v["text"]
            for v in data["prompts"]["correction"]
        )
    )
    end()
    add("### B　成员共同的 OpenHands 系统提示")
    details("展开 9,044 次成员操作请求共用的系统指令")
    show("worker")
    end()
    add("### C　当前组织、分工和独立问题")
    add(
        "每次操作请求的末尾先给 LOCAL WORKSPACE，再给 CURRENT ORGANIZATION。后者依次包含通用说明、成员状态 JSON 和本轮角色指导。lead 指交付人，peer 指其他成员。A、B、C、D 是身份编号，同一身份可能换角色。"
    )
    show("common")
    add("**实际出现的七类问题**")
    show("question")
    add("**不同阶段的下一步提示**")
    show("next")
    details("独立阶段、协作阶段和单人状态的字段")
    for key in ("independent", "collaboration", "solo"):
        sample("fields_" + key)
    end()
    add("**Sphinx-7889 第二种子，成员 C 的实际接收人说明节选**")
    sample("sphinx")
    add("### D　各成员角色指导")
    add(
        "仅列真实请求中出现的组合。相同文字只展示一次，出现次数按角色和是否交付人分别统计。独自承担整题时，共用的单人提示也可能出现在多人组最后一位成员的请求中。"
    )
    show(*sorted(k for k in data["prompts"] if k.startswith("guide/")))
    add("### E　证据、验证、交接和结束提醒")
    show("convention", "reporting", "interpretation", "patch_note", "verification_guide")
    add("下列通知只保留首行。会话历史可能再次呈现同一通知，因此出现次数不能当成收尾次数。")
    show("notice")
    add("### F　工具说明和参数")
    for k in sorted(k for k in data["prompts"] if k.startswith("tool/")):
        details(k[5:] + " 的实际说明与参数样例")
        show(k)
        literal(data["examples"][k]["value"]["parameters"])
        end()
    add("### G　历史摘要模型")
    add("233 次摘要请求使用下列模板。{{EVENTS}} 代表该次请求中待压缩的事件段。")
    show("summary")
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    data = collect()
    (OUT / "prompts.json").write_text(dump(data) + "\n")
    print(data["counts"], data["roles"], data["multi_recipient_requests"])
    print({k: len(v) for k, v in data["prompts"].items()})
    tail = appendix(data)
    if DOC.exists() and MARKER in DOC.read_text():
        DOC.write_text(DOC.read_text().split(MARKER)[0] + MARKER + "\n\n" + tail)
