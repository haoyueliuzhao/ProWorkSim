"""Read local request archives for v356.11 and v356.12, omitting model reasoning and replies."""

import csv
from collections import Counter, defaultdict
import json
from pathlib import Path

from export_v351_prompts import flat, dump
from report_v3562_snapshot import code, fold

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT.parent / "ProWorkSim/runs"
OUT = ROOT / "artifacts/local-v35612-review"
DOC = ROOT / "docs/experiments/v35611-v35612-audit.md"
MARK = "<!-- measured-prompts -->"


def read(p):
    return json.loads(p.read_bytes())


def csvout(file, rows):
    with (OUT / file).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def collect():
    OUT.mkdir(exist_ok=True)
    catalog = defaultdict(dict)
    samples = {}
    stats = defaultdict(Counter)
    decisions = []
    cells = []
    old = read(ROOT / "artifacts/local-v35611/review.json")
    new = read(ROOT / "artifacts/local-v35612/online-results.json")
    for version, arm_rows in [
        ("11", old["original"]["rows"]),
        ("12", new["primary"]["scores"]["rows"] + new["live"]),
    ]:
        plan = read(ROOT / f"artifacts/local-v356{version}/protocol.json")
        for row in arm_rows + [None]:
            arm = row["group"] if row else "probe"
            issue = row["task"] if row else "control"
            key = f"v356.{version} {arm}"
            run = RUNS / ("local-v356r" + version + ("c" if arm == "C" else ""))
            recover = version == "11" and arm == "S" and issue == "django__django-11749"
            dirs = [run / "generation" / arm / issue] if row else [run / "probe"]
            if recover:
                dirs.append(RUNS / "local-v356r11c/generation" / arm / issue)
            actual = dirs[-1] if row else dirs[-1] / "D"
            timeline = read(actual / "timeline.json")
            idx = {e["request"]: e for e in timeline if e["event_type"] == "partner_decision"}
            counts = Counter()
            for d in dirs:
                for path in sorted(d.glob("calls/*/*/response.json")):
                    actor = path.parents[1].name
                    src = str(path.parent.relative_to(RUNS))
                    req = read(path.with_name("request.json"))
                    res = read(path)
                    usage = res["usage"]
                    prompt = req["messages"]
                    intro = flat(prompt[0]["content"])
                    tools = req.get("tools", [])
                    role = actor if tools else "summary"
                    counts[role] += 1
                    counts[actor + "_tokens"] += usage["total_tokens"]
                    counts["input"] += usage["prompt_tokens"]
                    counts["output"] += usage["completion_tokens"]

                    def add(tag, txt):
                        if not isinstance(txt, str) or not txt:
                            return
                        obj = catalog[tag].setdefault(txt, dict(example=src, requests=Counter()))
                        obj["requests"][key + " " + actor] += 1

                    def sample(tag, value):
                        samples.setdefault(tag, dict(example=src, value=value))

                    if actor == "OSA":
                        add("osa" + version, intro)
                        assert intro == plan["prompts"]["osa"]
                        e = idx.pop(res["id"])
                        state = json.loads(prompt[1]["content"])
                        if len(prompt) > 2:
                            add("correction", flat(prompt[-1]["content"]))
                        if len(tools) == 3 and state["available_candidate"]:
                            sample("osa-schema", tools)
                        if (
                            arm == "C"
                            and issue.endswith("24562")
                            and state["results"][0]["event"] == 85
                        ):
                            sample(
                                "live-fields",
                                dict(
                                    issue=state["issue"],
                                    requirements=state["requirements"],
                                    remaining_team_tokens=state["remaining_team_tokens"],
                                    available_candidate=state["available_candidate"],
                                    partner_assignment=state["partner_assignment"],
                                    result_fields=list(state["results"][0]),
                                    unresolved_work=state["unresolved_work"],
                                ),
                            )
                        args = e.get("arguments", {})
                        decisions.append(
                            dict(
                                version=version,
                                arm=arm,
                                task=issue,
                                event=e["event_id"],
                                request=res["id"],
                                status=e["status"],
                                decision=e.get("operation"),
                                trigger=",".join(x["kind"] for x in state["results"]),
                                scope=args.get("requirement"),
                                gap=args.get("gap"),
                                budget_before=state["remaining_team_tokens"],
                                tokens=usage["total_tokens"],
                                accounting="proxy" if arm == "C" else "actual",
                            )
                        )
                        continue
                    if not tools:
                        left, sep, right = intro.partition("<EVENT>")
                        assert sep and "</EVENT>" in right
                        add("summary", left + "{{EVENTS}}" + right.rsplit("</EVENT>", 1)[-1])
                        continue
                    add("system", intro)
                    tag, common, raw, guide = flat(prompt[-1]["content"]).split("\n", 3)
                    assert tag == "CURRENT ORGANIZATION"
                    state = json.loads(raw)
                    add("common", common)
                    add("guide", guide)
                    for k in (
                        "access",
                        "next_action",
                        "original_goal",
                        "comparison",
                        "overlap_warning",
                    ):
                        add(k, state.get(k))
                    for k in ("reporting", "convention", "interpretation"):
                        add(k, state["coordination"].get(k))
                    add("note", state["coordination"].get("export_state", {}).get("note"))
                    area = json.loads(flat(prompt[-2]["content"]).split("\n", 1)[1])
                    for k in ("verification_guide", "review_guide", "patch_note", "runner_note"):
                        add(k, area.get(k))
                    if feedback := state.get("last_verification"):
                        add("verification_note", feedback.get("note"))
                        add("verification_note", feedback.get("repeat_hint"))
                    if row and len(prompt) == 4:
                        sample(
                            "opening/" + ("solo" if arm == "S" else actor),
                            {
                                k: state[k]
                                for k in (
                                    "you",
                                    "integrator",
                                    "assignment",
                                    "direct",
                                    "consumer",
                                    "output_contract",
                                    "capabilities",
                                )
                                if k in state
                            },
                        )
                        if issue.endswith("24562"):
                            sample("example-issue", flat(prompt[1]["content"]))
                    # Only retain fixed intervention text. No assistant history or private notes.
                    seen = set()
                    for msg in prompt:
                        if msg["role"] != "user":
                            continue
                        txt = flat(msg.get("content") or [])
                        if txt.startswith(
                            (
                                "Your last response did not include",
                                "Your text did not submit.",
                                "A finish was requested.",
                                "Your prior finish coincided",
                                "Review outstanding handoffs",
                                "A new assignment is active.",
                                "Your checkout has no changes",
                            )
                        ):
                            seen.add(txt.splitlines()[0])
                    for txt in seen:
                        add("reminder", txt)
                    for tool in tools:
                        fn = tool["function"]
                        name = fn["name"]
                        props = fn["parameters"]["properties"]
                        add("tool/" + name, fn.get("description"))
                        if name == "public_test":
                            name += "/" + version + ("/peer" if "finding" in props else "/local")
                        if name == "share":
                            name += "/" + actor
                        sample("tool/" + name, fn)
            assert not idx
            total = counts["input"] + counts["output"]
            stats[key].update(counts)
            if not row:
                assert total == read(run / "probe/result.json")["model_tokens"]
                continue
            term = read(actual / "terminal.json")
            root = actual.parents[2]
            grade = read(root / "scores" / arm / issue / "score.json")
            expected = old["with_continuation"][arm]["cells"][issue] if version == "11" else row
            assert total == term["tokens"] == expected["tokens"] <= plan["team_tokens"]
            assert (
                grade["resolved"] == expected["code"]
                and (grade["resolved"] and term["finished"]) == expected["success"]
            )
            cells.append(
                dict(
                    version=version,
                    arm=arm,
                    task=issue,
                    reconstructed=recover,
                    code=grade["resolved"],
                    submitted=term["finished"],
                    success=expected["success"],
                    termination=term["termination"],
                    status=term["delivery_status"],
                    digest=term["digest"],
                    input=counts["input"],
                    output=counts["output"],
                    total=total,
                    A=counts["A_tokens"],
                    B=counts["B_tokens"],
                    policy=counts["OSA_tokens"],
                    policy_accounting="proxy" if arm == "C" else "actual",
                    requests=sum(counts[r] for r in ("A", "B", "summary", "OSA")),
                    summaries=counts["summary"],
                    decisions=counts["OSA"],
                )
            )
    assert len(cells) == len({(r["version"], r["arm"], r["task"]) for r in cells}) == 56
    csvout("panel.csv", cells)
    csvout(
        "decisions.csv",
        sorted(decisions, key=lambda r: (r["version"], r["arm"], r["task"], r["event"])),
    )
    result = dict(
        stats=stats,
        samples=samples,
        fragments={k: [dict(text=t, **r) for t, r in v.items()] for k, v in catalog.items()},
    )
    (OUT / "prompts.json").write_text(dump(result) + "\n")
    print({k: len(v) for k, v in catalog.items()})
    print(dict(stats))


def render():
    index = read(OUT / "prompts.json")
    samples = index["samples"]
    fragments = index["fragments"]

    def section(*keys):
        body = []
        for key in keys:
            for row in fragments[key]:
                roles = ", ".join(row["requests"])
                body.append(f"**{key}**　{roles}\n" + code(row["text"]))
        return "\n".join(body)

    def example(name):
        value = samples[name]["value"]
        return (
            code(dump(value), "json")
            if not isinstance(value, str)
            else code(value.replace("\r\n", "\n"))
        )

    p = read(ROOT / "artifacts/local-v35612/protocol.json")
    lines = [
        MARK,
        '<a id="prompts"></a>',
        "## 附录　实际提示词与决策接口",
        "以下从两轮已保存的请求抽取。英文指令保留原文，相同文本合并；标题说明版本、条件和角色。probe 代表短验收。任务、回执与版本信息按请求变化，选取原题和结构示例。不导出成员私有思考、完整对话或重复工具输出。可在[提示词索引](../../artifacts/local-v35612-review/prompts.json)核对请求路径和各片段出现次数。",
        "### 附一　请求覆盖",
        "|批次|A 工作请求|B 工作请求|组织决定请求|摘要请求|合计|\n|---|---:|---:|---:|---:|---:|",
    ]
    for label, row in index["stats"].items():
        values = [row.get(k, 0) for k in ("A", "B", "OSA", "summary")]
        lines[-1] += "\n|" + label + "|" + "|".join(map(str, values + [sum(values)])) + "|"
    lines.extend(
        [
            "A、B 工作请求不含历史摘要。C 的 18 次组织决定为会话交接记录，未向 Qwen 发起组织决策推理。v356.11 D 有 18 次请求，17 次有效，另一次没有可解析的工具动作。",
            "### 附二　OSA 与 C 的决策边界",
            "D 的本地模型收到下列系统指令、公开现场和可用工具。C 的执行器沿用 v356.12 的请求结构，当前 Codex 会话通过交接程序读取现场并提交选择，重复题干在部分后续展示中简写。这里列的是实验侧指令，不能视作两种模型拥有完全相同的内部上下文。",
            "#### v356.11",
            section("osa11"),
            "#### v356.12",
            section("osa12"),
            "#### C 组追加要求与实际信息范围",
            "用户追加要求原文"
            + code("此轮实验增加一组对照，由你去替代OSA做决策调整，对照是否有效"),
            "本组只通过同一动作菜单改变伙伴工作。理由不转发给 A 或 B。下例摘自 C 组 SymPy-24562 的公开状态，报告正文用字段名代替。逐次动作与简短审计理由见[追加组记录](../../artifacts/local-v35612/online-results.json)中的 `live_decisions`。",
            fold("公开现场样例", example("live-fields")),
            fold("一次可使用候选版本的动作菜单，需求编号随题变化", example("osa-schema")),
            "#### 改派后 B 收到的问题及应交回的材料",
            "执行器将原题需求编号和对应原文接在具体问题之前。候选检查还绑定材料编号和代码树。以下为五种可选问题及产物原文。",
            code(dump(p["prompts"]["gaps"]), "json"),
            "### 附三　原生单人、双人负责人 A 与伙伴 B",
            fold("OpenHands 共用系统提示词全文", section("system")),
            "#### 初始输入和工作目标",
            fold("任务原文示例，SymPy-24562", example("example-issue")),
            fold(
                "S 开局、团队 A 开局与 B 独立起步的角色字段",
                "\n".join(
                    "**" + label + "**\n" + example("opening/" + role)
                    for label, role in (
                        ("S 原生单人", "solo"),
                        ("双人负责人 A", "A"),
                        ("伙伴 B", "B"),
                    )
                ),
            ),
            "#### 角色、独立起步、候选复核与收尾指令",
            section("guide"),
            fold(
                "工作环境、共享边界和阶段提示",
                section("common", "access", "convention", "reporting", "interpretation", "note"),
            ),
            fold("下一步动作与纠错提醒", section("next_action", "reminder")),
            fold(
                "单次空补丁提醒，工程验收路径",
                "以下来自执行器源码，脚本验收确实触发。正式请求片段未检出该提醒，不能将普通文本退出计作空补丁提醒失败。"
                + code(
                    "Your checkout has no changes from the original. The requested behavior is unconfirmed. Continue if work remains, or explain why no change is needed and call finish again. No approval required."
                ),
            ),
            "### 附四　公开测试和验证反馈",
            section("verification_guide"),
            fold(
                "接收者对候选的检查、补丁提示和实际出现的状态提示",
                section("review_guide", "patch_note", "verification_note"),
            ),
            "### 附五　实际工具参数示例",
            "以下为工具名及参数结构的实发样例。local 表示当时没有可指定的伙伴快照，peer 表示当时有可检查的伙伴快照。实际可用的材料编号和联系人随状态变化。",
        ]
    )
    for key in sorted(samples):
        if key.startswith("tool/"):
            lines.append(fold(key[5:], example(key)))
    lines.extend(
        [
            fold(
                "按工具归并的说明原文",
                "\n".join(section(k) for k in sorted(fragments) if k.startswith("tool/")),
            ),
            "### 附六　历史摘要提示词",
            "以下是实发摘要模板。可变历史事件替换为 `{{EVENTS}}`。",
            section("summary"),
        ]
    )
    DOC.write_text(
        DOC.read_text().split(MARK)[0].rstrip()
        + "\n\n"
        + "\n\n".join(x.strip() for x in lines)
        + "\n"
    )


if __name__ == "__main__":
    collect()
    render()
