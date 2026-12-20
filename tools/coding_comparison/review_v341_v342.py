"""Reconcile post-v340 runs and extract actual model-facing instructions without outputs."""

import json
from pathlib import Path
from collections import Counter, defaultdict
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
OUT = ART / "local-v341-v342-review"
DOC = ROOT / "docs/experiments/v341-v342-consolidated-review.md"
APPENDIX = "## 附录　实际送入模型的提示词"
ROUNDS = [
    ("v341 决策", "v341", None, None),
    ("v341 首对", "v341p", "v341/paired-final", None),
    ("v341.1", "v341r1", "v341r1/audit", "repeat"),
    ("v341.2", "v341r2", "v341r2/audit", "after"),
    ("v341.3", "v341r3a", "v341r3/online-audit", None),
    ("v342", "v342r1", "v342/online-audit", None),
]


def load(p):
    return json.loads(p.read_bytes())


def flat(value):
    return (
        value
        if isinstance(value, str)
        else "".join(i["text"] for i in value if i.get("type") == "text")
    )


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def main():
    OUT.mkdir(exist_ok=True)
    stats = {}
    templates = defaultdict(lambda: defaultdict(Counter))

    def keep(field, raw, label):
        templates[field][raw][label] += 1

    ids = set()
    snapshots = defaultdict(list)
    examples = {}
    schemas = {}
    for label, run, source, subset in ROUNDS:
        base = ROOT / "runs" / ("local-" + run) / "generation"
        data = (
            load(ART / ("local-" + source + ".json"))
            if source
            else load(ART / "local-v341/decision-audit.json")["arms"]
        )
        if subset:
            data = data[subset]
        stats[label] = {}
        for condition, v in sorted(data.items()):
            totals = Counter()
            files = sorted((base / condition).glob("*/calls/*/*/response.json"))
            for f in files:
                r = load(f)
                assert r["id"] not in ids
                ids.add(r["id"])
                q = load(f.with_name("request.json"))
                m = f.parents[1].name
                msgs = q["messages"]
                u = r["usage"]
                assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
                assert (
                    q["chat_template_kwargs"]["enable_thinking"] and q["model"] == "Qwen/Qwen3.5-9B"
                )
                role = m if q.get("tools") else "summary"
                totals["calls"] += 1
                totals["input"] += u["prompt_tokens"]
                totals["output"] += u["completion_tokens"]
                totals["tokens"] += u["total_tokens"]
                totals[role + "_calls"] += 1
                totals[role + "_tokens"] += u["total_tokens"]
                system = flat(msgs[0]["content"])
                if role == "summary":
                    prefix, _, tail = system.partition("<EVENT>")
                    assert tail
                    keep(
                        "摘要任务",
                        prefix.rstrip()
                        + "\n\n{{EVENTS}}\n\n"
                        + tail.rsplit("</EVENT>", 1)[1].strip(),
                        label,
                    )
                    continue
                if role == "OSA":
                    state = json.loads(msgs[1]["content"])
                    if run == "v342r1":
                        snapshots[condition].append(
                            dict(
                                request=r["id"],
                                candidate=state["trees"]["A"],
                                actions=list(state["operations"]),
                                checks_by_member={
                                    a: [x["status"] for x in rows]
                                    for a, rows in state["candidate_checks"].items()
                                },
                                peer_report_ids=[
                                    f
                                    for f, x in state["messages"].items()
                                    if x["author"] == "B" and x.get("execution")
                                ],
                            )
                        )
                    keep("OSA 系统指令", system, label)
                    keep("OSA 字段定义", state["meaning"], label)
                    if (run == "v341" and f.parents[3].name == "B8") or (
                        run == "v342r1" and condition == "D"
                    ):
                        examples["B8 公开题面"] = dict(
                            issue=state["issue"], requirements=state["requirements"]
                        )
                        key = label + " " + condition + " OSA"
                        if key not in examples or len(state["operations"]) > len(
                            examples[key]["operations"]
                        ):
                            examples[key] = dict(
                                request=r["id"],
                                fields=list(state),
                                operations=state["operations"],
                                history_fields=list(state["history"])
                                if isinstance(state["history"], dict)
                                else "event list",
                            )
                            schemas[key] = q["tools"]
                    continue
                keep("OpenHands 共同系统指令", system, label)
                ctx = flat(msgs[-1]["content"])
                header, common, raw, guide = ctx.split("\n", 3)
                assert header == "CURRENT ORGANIZATION"
                state = json.loads(raw)
                assert state["you"] == role
                keep("成员共同规则", common, label)
                keep("成员 " + role + " 职责", guide, label)
                coord = state["coordination"]
                for field in ("convention", "interpretation", "reporting"):
                    if field in coord:
                        keep("协作字段 " + field, coord[field], label)
                if coord.get("review"):
                    keep("复核交付内容", coord["review"]["product"], label)
                if coord.get("priority"):
                    keep("即时反馈提示", coord["priority"]["action"], label)
                local = flat(msgs[-2]["content"])
                if local.startswith("LOCAL WORKSPACE\n"):
                    material = json.loads(local.split("\n", 1)[1])
                    for field in ("patch_note", "verification_guide"):
                        if field in material:
                            keep("工作区说明 " + field, material[field], label)
                for msg in msgs:
                    if msg["role"] == "user":
                        line = flat(msg["content"])
                        if line.startswith(
                            (
                                "A finish was requested.",
                                "Review outstanding handoffs",
                                "Your prior finish coincided",
                            )
                        ):
                            keep("收尾通知", line.split("[Finding ")[0].rstrip(), label)
                for t in q["tools"]:
                    if t["function"]["name"] in {"terminal", "public_test", "share"}:
                        keep("工具 " + t["function"]["name"], t["function"]["description"], label)
                if (
                    run == "v342r1"
                    and condition == "D"
                    and role == "B"
                    and coord.get("review")
                    and coord["review"]["applicable"]
                ):
                    key = "v342 D 验证者"
                    if key not in examples or coord.get("priority"):
                        examples[key] = dict(
                            request=r["id"],
                            state={
                                k: state[k]
                                for k in (
                                    "you",
                                    "organization_version",
                                    "package",
                                    "expected_output",
                                    "next_action",
                                    "current_tree",
                                )
                            },
                            review=coord["review"],
                            public_tests=material["public_tests"],
                            suggested_public_targets=material["suggested_public_targets"],
                        )
                        schemas[key] = q["tools"]
                if (
                    run == "v342r1"
                    and condition == "B"
                    and role == "A"
                    and coord.get("automatic_peer_checks")
                ):
                    examples["v342 B 集成人"] = dict(
                        request=r["id"],
                        candidate=coord["candidate"],
                        automatic_peer_checks=coord["automatic_peer_checks"],
                    )
            if source:
                assert (
                    totals["tokens"] == v["usage"]["tokens"]
                    and totals["calls"] == v["usage"]["calls"]
                )
                assert v["official"] is False and v["infra_failure"] is False
                stats[label][condition] = dict(
                    totals,
                    termination=v["terminal"]["termination"],
                    explicit_finish=v["terminal"]["explicit_finish"],
                    digest=v["terminal"]["digest"],
                    official=v["official"],
                    checks={k: [s["passed"], len(s["failed"])] for k, s in v["checks"].items()},
                    feedback_windows=[v["feedback_both"], v["feedback_n"]],
                    received=v["to_integrator"],
                )
            else:
                assert totals["tokens"] == v["total"]["total_tokens"]
                stats[label][condition] = dict(totals)
    for arm, records in snapshots.items():
        events = load(
            ROOT / "runs/local-v342r1/generation" / arm / "django__django-11400/timeline.json"
        )
        index = {e["request"]: e for e in events if e["event_type"] == "assessment"}
        for x in records:
            e = index[x["request"]]
            x.update(event=e["event_id"], decision=e["decision"], shared=e["shared_checks"])
        records.sort(key=lambda x: x["event"])
    (OUT / "osa-visibility.json").write_text(dump(snapshots) + "\n")
    by_round = {
        k: sum(
            (
                Counter(
                    {
                        f: v.get(f, 0)
                        for f in (
                            "calls",
                            "input",
                            "output",
                            "tokens",
                            "OSA_tokens",
                            "A_tokens",
                            "B_tokens",
                            "summary_tokens",
                            "summary_calls",
                        )
                    }
                )
                for v in group.values()
            ),
            Counter(),
        )
        for k, group in stats.items()
    }
    total = sum(by_round.values(), Counter())
    assert total["calls"] == len(ids)
    (OUT / "totals.json").write_text(
        dump(dict(total=total, rounds=by_round, by_condition=stats)) + "\n"
    )
    (OUT / "wire-examples.json").write_text(
        dump(dict(examples=examples, tool_schemas=schemas)) + "\n"
    )
    entries = {
        field: [
            dict(rounds=labels, sha256=sha256(s.encode()).hexdigest(), text=s)
            for s, labels in values.items()
        ]
        for field, values in templates.items()
    }
    (OUT / "prompts.json").write_text(dump(entries) + "\n")
    print(dump(by_round), total)
    print({k: len(v) for k, v in templates.items()})
    if DOC.exists():
        update(entries, examples, schemas)


def update(entries, examples, schemas):
    result = [
        DOC.read_text().split(APPENDIX)[0].rstrip(),
        "",
        APPENDIX,
        "",
        "以下内容从 484 份真实请求提取。48 份属于 OSA，406 份是带工具的成员请求，30 份用于压缩历史。相同指令合并展示，原文保留英文。代码框内文字均为实验材料，不是本报告的行动建议。",
        "",
        "为便于复核，另附[指令原文、各轮出现次数及摘要值](../../artifacts/local-v341-v342-review/prompts.json)和[真实动态字段、决策菜单与工具参数示例](../../artifacts/local-v341-v342-review/wire-examples.json)。示例来自指明的单次请求，成员编号、补丁、事件历史、工具反馈与剩余额度随时点变化。没有复制成员私有推理、模型回答或评分端材料。",
        "",
    ]

    def block(text, fmt="text"):
        result.extend(["````" + fmt, text, "````", ""])

    def variants(key):
        for item in entries[key]:
            result.extend(["**" + key + "**　" + "、".join(item["rounds"]), ""])
            block(item["text"])

    result.extend(
        [
            "### 附一　OSA 如何判断要不要改变组织",
            "",
            "v341 三种输入共用一份系统指令和字段定义，只切换 history。v341 的四轮成员续跑沿用既有决定。v342 只有 C、D 组调用 OSA，使用工作依赖视图 T2，并补充阻塞、回归和重复分工说明。没有新的开局建图请求。",
            "",
        ]
    )
    result.extend(
        [
            "**共同题面与结构化摘录**　以下为同一任务在 OSA 现场输入中的原始公开描述和两个引用，成员也收到了完整题面。",
            "",
        ]
    )
    block(
        "\n".join(line.rstrip() for line in examples["B8 公开题面"]["issue"].strip().splitlines())
    )
    block(dump(examples["B8 公开题面"]["requirements"]), "json")
    result.extend(
        [
            "**中文要点**　根据团队尚未完成的工作、版本依据和接收者的行动机会，判断剩余时间够不够完成一次反馈。只选择允许的组织操作，保持、调整和暂缓三选一。测试未运行、证据不足和行为失败应分别判断。",
            "",
        ]
    )
    variants("OSA 系统指令")
    variants("OSA 字段定义")
    result.extend(
        [
            "**实际决策输入的构成**　下列展示 v341 的工作依赖视图与 v342 的现场菜单。T0 的 history 是公开事件列表，T1 是关键事件列和对应记录，三种结构均保存在同附录的请求示例文件。工具参数和允许值以对应请求为准。",
            "",
        ]
    )
    block(
        dump(
            {
                name: v
                for name, v in examples.items()
                if name.endswith("OSA") and "T1" not in name and "T0" not in name
            }
        ),
        "json",
    )
    result.extend(
        [
            "### 附二　集成人与验证者",
            "",
            "两名成员使用相同的 OpenHands 系统指令。下列文字随最后一条 CURRENT ORGANIZATION 进入请求，依次为共同规则、动态状态和角色要求。成员 A 负责修改、验证和结束，成员 B 负责独立复核与回报。v341.2 中 A 有一次没有可用的直连伙伴，因此职责段较短。",
            "",
        ]
    )
    for key in [
        "成员共同规则",
        "成员 A 职责",
        "成员 B 职责",
        "协作字段 convention",
        "复核交付内容",
        "即时反馈提示",
        "收尾通知",
        "工作区说明 patch_note",
        "工作区说明 verification_guide",
        "协作字段 interpretation",
        "协作字段 reporting",
    ]:
        variants(key)
    result.extend(
        [
            "**v342 真实请求摘录**　第一例是固定分工、自动反馈组的集成人。第二例是动态分工、自动反馈组的验证者。两例来自不同组，不是一次发送与接收的配对。",
            "",
        ]
    )
    block(
        dump({k: v for k, v in examples.items() if k in ("v342 D 验证者", "v342 B 集成人")}), "json"
    )
    result.extend(
        [
            "### 附三　验证和通信工具",
            "",
            "下列为新版候选验证与发消息工具的真实定义。此处收件人和可回复编号仅适用于当次请求。早期版本的工具说明及 SDK 其他工具见附录开头的文件。",
            "",
        ]
    )
    for tool in schemas["v342 D 验证者"]:
        if tool["function"]["name"] in ("public_test", "share"):
            block(dump(tool["function"]), "json")
    result.extend(
        [
            "### 附四　历史摘要与基础系统指令",
            "",
            "摘要请求没有单独的系统消息。保留其统一的任务说明、示例与末句，用 {{EVENTS}} 替换每次不同的事件正文。原始提示中的示例不代表本轮实验结果。",
            "",
        ]
    )
    variants("摘要任务")
    result.extend(
        ["<details>", "<summary>展开 406 次成员行动请求共用的 OpenHands 系统指令全文</summary>", ""]
    )
    variants("OpenHands 共同系统指令")
    result.append("</details>")
    DOC.write_text("\n".join(result).rstrip() + "\n")


if __name__ == "__main__":
    main()
