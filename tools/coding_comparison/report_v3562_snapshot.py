"""Read-only extraction from the v356.2 run. Export only instructions and public metadata."""

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from audit_v3562_paired import LOCAL, ROOT, audit
from export_v351_prompts import flat, dump
from measure_v351 import load

OUT = ROOT / "artifacts/local-v3562-snapshot"
DOC = ROOT / "docs/experiments/v3562-consolidated-review.md"
PLAN = load(ROOT / "artifacts/local-v356r2/protocol.json")
ROLES = dict(implement="实现", integrate="集成", verify="验证", diagnose="诊断", analyst="分析")
ARMS = ("A0", "A1", "A2", "A3")


def short(iid):
    repo = iid.split("__")[0].split("-")[0]
    return ("SymPy" if repo == "sympy" else repo.capitalize()) + "-" + iid.rsplit("-", 1)[1]


def table(name, rows):
    with (OUT / (name + ".csv")).open("w") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)


def frame():
    stamp = OUT / "cut.json"
    if not stamp.exists():
        lines = (LOCAL / "progress.jsonl").read_text().splitlines()
        cut = dict(
            at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
            log_rows=len(lines) - int(not lines[-1].endswith("}")),
        )
        stamp.write_text(dump(cut) + "\n")
    cut = load(stamp)
    rows = defaultdict(dict)
    for line in (LOCAL / "progress.jsonl").read_text().splitlines()[: cut["log_rows"]]:
        v = json.loads(line)
        if "arm" in v and "task" in v:
            rows[v["task"], v["arm"]][v["event"]] = v
    ledger = []
    done = []
    for iid, arm in PLAN["jobs"]:
        info = rows[iid, arm]
        state = "queued"
        if "score_end" in info:
            state = "scored" if not info["score_end"]["rc"] else "error"
        elif "generate_end" in info:
            state = "awaiting_score" if not info["generate_end"]["rc"] else "error"
        elif "generate" in info:
            state = "running"
        if state == "scored":
            item = audit(iid, arm, PLAN)
            done.append(item)
            ledger.append(
                dict(
                    task=iid,
                    arm=arm,
                    status=state,
                    **{k: v for k, v in item.items() if k not in ("task", "arm")},
                )
            )
        else:
            ledger.append(dict(task=iid, arm=arm, status=state))
    assert len(ledger) == 96 and sum(x["arm"].endswith("_356") for x in done) == 48
    table("ledger", ledger)
    return cut, ledger, done


def extract(done):
    book = defaultdict(dict)
    examples = {}
    plans = []
    choices = []
    request_counts = defaultdict(Counter)
    for row in done:
        arm, iid = row["arm"], row["task"]
        d = LOCAL / "generation" / arm / iid
        events = load(d / "timeline.json")
        graph = next(e["graph"] for e in events if e["event_type"] == "opening")
        group = arm[:2]
        owner = graph["integrator"]
        plans.append(dict(task=iid, arm=arm, opening=graph, fallback=row["fallback"]))
        for e in events:
            if e["event_type"] != "assessment":
                continue
            dec = e.get("decision", {})
            choices.append(
                dict(
                    task=iid,
                    arm=arm,
                    event=e["event_id"],
                    stage=e["snapshot"]["stage"],
                    attempt=e["attempt"],
                    status=e["status"],
                    decision=dec.get("action"),
                    priority=",".join(dec.get("order", [])),
                    focus=dec.get("focus_events", []),
                    missing=dec.get("missing"),
                    reason=e.get("reason"),
                    tokens=e["tokens"],
                    request=e["request"],
                )
            )
        tokens = 0
        for f in sorted(d.glob("calls/*/*/response.json")):
            v = load(f)
            q = load(f.with_name("request.json"))
            msgs = q["messages"]
            tools = q.get("tools") or []
            member = f.parents[1].name
            who = f"{arm}/{iid}/{member}/{f.parent.name}"
            system = flat(msgs[0]["content"])
            tokens += v["usage"]["total_tokens"]

            def add(key, text):
                if text:
                    entry = book[key].setdefault(text, dict(example=who, counts=Counter()))
                    entry["counts"][group] += 1

            def sample(key, value):
                examples.setdefault(key, dict(example=who, value=value))

            if member == "OSA":
                stage = tools[0]["function"]["name"] if len(tools) == 1 else "update"
                request_counts[group]["OSA"] += 1
                add("osa/" + stage, system)
                body = json.loads(msgs[1]["content"])
                if "correction" in body:
                    add("correction", body["correction"]["instruction"])
                    add(
                        "keep_feedback",
                        body["correction"]["error"]
                        if body["correction"]["error"].startswith("Keep all")
                        else None,
                    )
                sample("fields/" + stage, list(body))
                sample("menu/" + stage, tools)
                continue
            if not tools:
                request_counts[group]["summary"] += 1
                h, sep, rest = system.partition("<EVENT>")
                assert sep and "</EVENT>" in rest
                add("summary", h + "{{EVENTS}}" + rest.rsplit("</EVENT>", 1)[-1])
                continue
            request_counts[group]["worker"] += 1
            add("system", system)
            header, common, body, guide = flat(msgs[-1]["content"]).split("\n", 3)
            assert header == "CURRENT ORGANIZATION"
            state = json.loads(body)
            ctx = state["coordination"]
            role = state.get("package", {}).get("role", "")
            pos = "owner" if member == owner else "peer"
            label = group + "/" + pos + ("/" + role if role else "")
            add("common", common)
            add("guide/" + label, guide)
            add("next", state["next_action"])
            add("question", state.get("independent_question", {}).get("question"))
            for k in ("reporting", "convention", "interpretation"):
                add(k, ctx.get(k))
            add("note", ctx.get("export_state", {}).get("note"))
            if len(msgs) == 4 and msgs[1]["role"] == "user":
                sample(
                    "role/" + label,
                    {
                        k: state[k]
                        for k in (
                            "you",
                            "integrator",
                            "package",
                            "independent_question",
                            "assignment",
                            "output_contract",
                            "capabilities",
                        )
                        if k in state
                    },
                )
            wk = flat(msgs[-2].get("content") or [])
            if wk.startswith("LOCAL WORKSPACE\n"):
                area = json.loads(wk.split("\n", 1)[1])
                for k in ("verification_guide", "runner_note", "patch_note"):
                    add(k, area.get(k))
            for tool in tools:
                fn = tool["function"]
                add("description/" + fn["name"], fn["description"])
                name = fn["name"]
                if name == "share" and "reply_to" in fn["parameters"]["properties"]:
                    name += "-reply"
                sample("tool/" + name, tool)
            for msg in msgs:
                if msg["role"] == "user":
                    text = flat(msg.get("content") or [])
                    if text.startswith(
                        (
                            "A finish was requested.",
                            "Review outstanding handoffs",
                            "Your prior finish coincided",
                            "Your text did not submit.",
                            "Your last response did not include",
                        )
                    ):
                        add("reminder", text.split("[Finding ")[0].splitlines()[0])
        assert tokens == row["tokens"]
    table("decisions", choices)
    (OUT / "openings.json").write_text(dump(plans) + "\n")
    catalog = {
        k: [dict(text=s, **meta) for s, meta in records.items()]
        for k, records in sorted(book.items())
    }
    (OUT / "prompts.json").write_text(
        dump(dict(requests=request_counts, catalog=catalog, samples=examples)) + "\n"
    )
    return plans, choices, catalog, examples, request_counts


def code(text, language="text"):
    return f"\n````{language}\n{text.rstrip()}\n````\n"


def fold(title, body):
    return f"\n<details><summary>{title}</summary>\n\n{body}\n\n</details>\n"


def prompts(data, plans):
    samples = data["samples"]
    catalog = data["catalog"]
    counts = data["requests"]
    total = sum(sum(v.values()) for v in counts.values())
    lines = [
        f"按本次已评分位置的 {total:,} 次实际请求提取。固定英文指令按原文去重。成员 A、B、C、D 是本回合的身份，职责与交付权由开局决定。每段指令对应的请求目录和出现次数见[提示词索引](../../artifacts/local-v3562-snapshot/prompts.json)。统计单位为请求，纠错也计入。摘要服务不算新增成员。",
        "| 组别 | 成员执行 | OSA 决策 | 历史摘要 |\n|---|---:|---:|---:|\n"
        + "\n".join(
            f"| {g} | {counts[g]['worker']} | {counts[g].get('OSA', 0)} | {counts[g]['summary']} |"
            for g in ARMS
        ),
        "每条成员请求还含原题及随任务变化的历史观察、工作区和组织状态。下列实例展示职责、证据和操作范围。没有复制私有对话、模型思考内容或评分答案。格式化 JSON 仅调整显示缩进，临时事件编号和成员名来自对应请求。",
    ]

    def parts(*keys):
        return "\n".join(
            code(x) for x in dict.fromkeys(r["text"] for k in keys for r in catalog.get(k, []))
        )

    def example(key):
        r = samples[key]
        return "样例 `" + r["example"] + "`\n" + code(dump(r["value"]), "json")

    lines += [
        "### A　OpenHands 共用系统提示",
        fold("展开单人和各团队成员共用的系统提示全文", parts("system")),
        "### B　OSA 的开局、调度和纠错",
    ]
    for stage, title in [
        ("SELECT_TEAM", "八维第一步，选择成员、角色与观察角度"),
        ("CONNECT_TEAM", "八维第二步，指定范围、联系、验证和交付关系"),
        ("PLAN_WORK", "三维开局，声明人员、工作目标与产物"),
        ("update", "中途决策，两种 OSA 共用"),
    ]:
        lines.extend(
            [
                "**" + title + "**",
                parts("osa/" + stage),
                fold(
                    "展开请求字段与工具定义",
                    example("fields/" + stage) + "\n" + example("menu/" + stage),
                ),
            ]
        )
    lines += [
        "**纠错指令和维持操作的参数反馈**",
        parts("correction", "keep_feedback"),
        "### C　各成员的开局职责",
        "下列内容摘自首次工作请求。每个样例保留角色、职责、交付人和可执行操作中实际出现的字段。A2 回退时改用固定双人的目标。",
    ]
    for group, title in zip(ARMS, ("单人", "固定双人", "八维团队及回退", "三维团队")):
        entries = []
        for k in sorted(samples):
            if not k.startswith("role/" + group + "/"):
                continue
            pos, *role = k.split("/")[2:]
            label = "交付人" if pos == "owner" else "伙伴"
            if role:
                label += " · " + ROLES.get(role[0], role[0])
            elif group == "A2":
                label += " · 回退"
            entries.append("**" + label + "**\n\n" + example(k))
        lines.append(fold(group + " " + title, "\n".join(entries)))
    assignments = {
        r["task"] + " / " + r["arm"]: r["opening"].get("work")
        for r in plans
        if r["arm"].startswith("A3")
    }
    lines += [
        fold("三维组逐题工作目标和预期产物，含重复种子", code(dump(assignments), "json")),
        "**成员收到的独立分析问题**",
        parts("question"),
        "### D　工作环境、协作与交付",
        "组织状态以 CURRENT ORGANIZATION 开头。公共说明之后是每次更新的状态，再接该身份当前可见的行动提示。",
        fold("共用说明、单独工作和交付权差异", parts("common")),
        fold("工具可见性及各阶段下一步", parts("next")),
        fold(
            "证据解释、测试、交接和收尾规则",
            parts(
                "convention",
                "reporting",
                "interpretation",
                "verification_guide",
                "runner_note",
                "patch_note",
                "note",
                "reminder",
            ),
        ),
    ]
    labels = defaultdict(list)
    for k, records in catalog.items():
        if k.startswith("guide/"):
            for rec in records:
                labels[rec["text"]].append(k[6:])
    lines.append(
        fold(
            "成员指令逐字去重，含最终预算提醒",
            "\n".join(
                "适用身份　" + "、".join(names) + "\n" + code(text)
                for text, names in labels.items()
            ),
        )
    )
    lines.append("### E　工具说明与参数")
    lines.append(
        "同一工具根据是否存在接收者、可回复的消息及可取用的附件改变参数。这里给出实际见到的说明和代表性参数，编号不固定。"
    )
    for key in sorted(samples):
        if not key.startswith("tool/"):
            continue
        name = key[5:]
        desc = catalog["description/" + name.removesuffix("-reply")]
        other = [
            r["text"] for r in desc if r["text"] != samples[key]["value"]["function"]["description"]
        ]
        extra = (
            ("\n其他说明变体\n" + "".join(code(v) for v in other))
            if other and not name.endswith("-reply")
            else ""
        )
        lines.append(fold(name, example(key) + extra))
    lines += [
        "### F　历史摘要提示",
        "保留实际模板，以 `{{EVENTS}}` 代替本轮传入的历史事件。",
        parts("summary"),
    ]
    return "\n\n".join(lines)


def render():
    def rows(name):
        with (OUT / (name + ".csv")).open() as f:
            return list(csv.DictReader(f))

    ledger = rows("ledger")
    plans = load(OUT / "openings.json")
    decisions = rows("decisions")
    data = load(OUT / "prompts.json")
    doc = DOC.read_text()

    def fill(name, body):
        nonlocal doc
        tag = f"<!-- {name} -->"
        end = f"<!-- /{name} -->"
        pre, rest = doc.split(tag, 1)
        if end in rest:
            rest = rest.split(end, 1)[1]
        doc = pre + tag + "\n\n" + body.strip() + "\n\n" + end + rest

    earlier = DOC.with_name("v3562-first-seed-audit.md").read_text()
    fill("first-seed", "## 1　同题比较" + earlier.split("## 1　同题比较", 1)[1])
    by_arm = {(r["task"], r["arm"]): r for r in ledger}

    def status(r):
        if r["status"] != "scored":
            return "待"
        result = "通过" if int(r["delivered"]) else "仅代码" if int(r["code"]) else "失败"
        return f"{result} {int(r['tokens']) / 10000:.1f}"

    partial = ["| 任务 | A0 | A1 | A2 | A3 |", "|---|---:|---:|---:|---:|"]
    for iid in PLAN["tasks"]:
        k = [status(by_arm[iid, g + "_357"]) for g in ARMS]
        if set(k) != {"待"}:
            partial.append("| " + short(iid) + " | " + " | ".join(k) + " |")
    fill("second-seed", "\n".join(partial))
    teams = [
        "A0 每题固定为 A 单人，A1 固定为 A 实现和交付、B 独立诊断验证。以下列出已经评分的 OSA 位置。★ 表示交付人。调度按真实生效顺序列出，连续相同字母表示同一成员多次获得优先机会。未改动时不标作主动维持。",
        "",
    ]
    for arm in ("A2", "A3"):
        teams += [
            "### " + arm + ("　八维开局" if arm == "A2" else "　三维开局"),
            "",
            "| 任务 / 种子 | 成员与职责 | 优先成员顺序 | 有效中途决定 / 机会 | 结果及万 token |",
            "|---|---|---|---:|---|",
        ]
        for entry in plans:
            key, task, g = entry["arm"], entry["task"], entry["opening"]
            if not key.startswith(arm):
                continue
            row = by_arm[task, key]

            def person(p):
                m = p["member"]
                title = (
                    ROLES[p["role"]]
                    if arm == "A2"
                    else ("实施交付" if m == g["integrator"] else "独立产物")
                )
                return ("★" if m == g["integrator"] else "") + m + title

            people = "、".join(person(m) for m in g["team"])
            if entry["fallback"]:
                people = "回退，" + people
            choices = [
                x
                for x in decisions
                if x["arm"] == key and x["task"] == task and x["stage"] == "update"
            ]
            order = [x["priority"] for x in choices if x["priority"]]
            assert len(order) == int(row["priority"]) and not int(row["missed_priority"])
            denom = row["update_windows"]
            result = row["update_ok"] + "/" + denom if int(denom) else "未触发"
            teams.append(
                f"| {short(task)} / {key[-3:]} | {people} | {' → '.join(order) or '—'} | {result} | {status(row)} |"
            )
        teams.append("")
    teams += [
        "三维组的“独立产物”表示该成员收到明确的成果目标，不保证成果确实产生。各题实际英文目标见附录 C，开局的接收对象、依赖和检查类型见配置原件。"
    ]
    for e in plans:
        if e["arm"].startswith("A2"):
            item = e["opening"]
            roster = [
                {
                    k: p[k]
                    for k in (
                        "member",
                        "role",
                        "angle",
                        "contacts",
                        "needs",
                        "scope",
                        "check",
                        "deliver_to",
                    )
                    if k in p
                }
                for p in item["team"]
            ]
            teams.append(
                fold(
                    short(e["task"]) + " / " + e["arm"] + " 的完整开局关系",
                    code(dump(dict(owner=item["integrator"], team=roster)), "json"),
                )
            )
    fill("teams", "\n".join(teams))
    fill("prompts", prompts(data, plans))
    DOC.write_text(doc)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    extract(frame()[2])
    render()
