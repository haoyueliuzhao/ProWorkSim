"""Read only frozen v368–370 panels. Reconcile by logical run, never by queue start."""

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from audit_v357_v362 import extract, flat
from compare_v369 import trace
from observe_v369 import inspect
from outcomes_v370 import outcomes

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v368-v370-audit"
DOC = ROOT / "docs/experiments/v368-v370-audit.md"
VERSIONS = ("v368", "v369", "v370")
ARMS = ("S", "F3", "D0", "D2")
MARK = '<a id="prompts"></a>'


def read(path):
    return json.loads(path.read_bytes())


def dump(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def table(name, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def audit(runs):
    OUT.mkdir(exist_ok=True)
    index = defaultdict(dict)
    totals = {}
    details = []
    offers = []
    repairs = []
    checks = {}
    phases = defaultdict(Counter)
    panel = None
    for version in VERSIONS:
        root = runs / f"local-{version}"
        plan = read(ROOT / "artifacts" / root.name / "protocol.json")
        if panel is None:
            panel = plan["jobs"]
        assert panel == plan["jobs"] and len(set(map(tuple, panel))) == 48
        totals[version] = {g: Counter() for g in ARMS}
        metrics = {
            (row["instance"], row["arm"]): row for row in read(root / "metrics.json")["rows"]
        }
        assert set(metrics) == set(map(tuple, panel))
        for task, label in panel:
            g, seed = label.split("-")
            d = root / "generation" / label / task
            term = read(d / "terminal.json")
            grade = root / "scores" / label / task
            code = read(grade / "score.json")["resolved"]
            m = metrics[task, label]
            assert code is m["code"] and type(code) is bool and m["balanced"]
            sent = term["finished"]
            assert sent == m["delivery"] and (sent and code) == m["success"]
            logs = list(grade.rglob("report.json"))
            failures = {}
            if logs:
                assert len(logs) == 1
                report = read(logs[0])[task]
                failures = {k: len(v["failure"]) for k, v in report.get("tests_status", {}).items()}
            stats = Counter()
            events = read(d / "timeline.json")
            ids = {}
            for e in events:
                if e["event_type"] == "action":
                    for uid in e["requests"]:
                        ids[uid] = e
            for f in sorted(d.glob("calls/*/*/response.json")):
                res = read(f)
                req = read(f.with_name("request.json"))
                meta = read(f.with_name("prompt.json"))
                u = res["usage"]
                who = f.parents[1].name
                role = "osa" if who == "OSA" else "worker" if req.get("tools") else "summary"
                assert u["prompt_tokens"] + u["completion_tokens"] == u["total_tokens"]
                assert req["seed"] == int(seed)
                stats.update(
                    {
                        "requests": 1,
                        role + "_requests": 1,
                        role + "_tokens": u["total_tokens"],
                        "tokens": u["total_tokens"],
                        "input": u["prompt_tokens"],
                        "output": u["completion_tokens"],
                        who: u["total_tokens"],
                    }
                )
                tag = "/".join((version, g, who, meta.get("phase") or role))

                def add(kind, text):
                    if not isinstance(text, str) or not text:
                        return
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    row = index[kind].setdefault(
                        digest,
                        dict(
                            text=text,
                            uses=Counter(),
                            example="/".join((version, label, task, who, res["id"])),
                        ),
                    )
                    row["uses"][tag] += 1

                ms = req["messages"]
                if role == "osa":
                    policy = plan["policy"]["osa"]
                    system = flat(ms[0]["content"])
                    assert system.startswith(policy + "\n")
                    add("osa", policy)
                    add("menu", system[len(policy) + 1 :])
                    fields = json.loads(ms[1]["content"])
                    add("osa_fields", ", ".join(fields))
                    add("correction", fields.get("correction"))
                    continue
                extract(req, who, add)
                if role == "summary":
                    continue
                _, _, body, guide = flat(ms[-1]["content"]).split("\n", 3)
                state = json.loads(body)
                for field in ("test_recovery", "owner_priority", "division_of_work"):
                    add(field, state.get(field))
                for field in ("objective", "expected_output"):
                    add(field, state["assignment"].get(field))
                local = flat(ms[-2]["content"])
                if local.startswith("LOCAL WORKSPACE\n"):
                    add("limits", json.loads(local.split("\n", 1)[1]).get("testing_limits"))
                if g == "D2":
                    phases[version][meta["phase"]] += 1
                if version == "v370" and meta["phase"] == "repair" and who == "A" and g == "D2":
                    board = state["evidence_board"]
                    repairs.append(
                        dict(
                            task=task,
                            arm=label,
                            request=res["id"],
                            through=meta["graph_snapshot"]["through"],
                            failures="|".join(str(x["event"]) for x in board["open_failures"]),
                            reassess=int(bool(board.get("reassess_expectation"))),
                            tokens=u["total_tokens"],
                        )
                    )
                if version == "v370" and meta["phase"] == "return":
                    assert "share" in [z["function"]["name"] for z in req["tools"]]
                    assert "A" in state["capabilities"]["recipients"]
                    e = ids[res["id"]]
                    after = [
                        z
                        for z in events
                        if z["actor"] == who
                        and z["work_package"] == e["work_package"]
                        and z["event_id"] > e["event_id"]
                    ]
                    reports = [
                        z
                        for z in after
                        if z["event_type"] == "send"
                        and z["target"] == "A"
                        and z["mode"] in ("explicit", "automatic_finish")
                    ]
                    end = next((z for z in after if z["event_type"] == "assignment_result"), {})
                    nxt = [z for z in after if z["event_type"] == "action"]
                    first = reports[0] if reports else {}
                    shown = next(
                        (
                            z["event_id"]
                            for z in events
                            if z["event_type"] == "presented"
                            and z["actor"] == "A"
                            and z["target"] == first.get("finding")
                        ),
                        None,
                    )
                    offers.append(
                        dict(
                            task=task,
                            arm=label,
                            member=who,
                            work=e["work_package"],
                            event=e["event_id"],
                            action="|".join(map(str, e["tools"])),
                            subsequent_actions=len(nxt),
                            report=first.get("event_id"),
                            presentation=shown,
                            mode=first.get("mode"),
                            status=end.get("status"),
                            reason=end.get("reason"),
                        )
                    )
            assert stats["tokens"] == term["tokens"] == m["usage"]["total"] <= plan["team_tokens"]
            assert stats["tokens"] == sum(stats[k] for k in ("A", "B", "C", "D", "OSA"))
            row = dict(
                version=version,
                task=task,
                arm=g,
                seed=seed,
                code=int(code),
                submitted=int(sent),
                correct=int(code and sent),
                termination=term["termination"],
                delivery_status=term.get("delivery_status"),
                peak=m["peak"],
                target_failures=failures.get("FAIL_TO_PASS"),
                regressions=failures.get("PASS_TO_PASS"),
                **{
                    k: stats[k]
                    for k in [
                        "tokens",
                        "input",
                        "output",
                        "requests",
                        "A",
                        "B",
                        "C",
                        "D",
                        "OSA",
                        "summary_tokens",
                    ]
                },
            )
            details.append(row)
            stats.update(
                correct=row["correct"],
                code=row["code"],
                submitted=row["submitted"],
                near_cap=int(term["tokens"] >= 4500000),
                failed_cost=term["tokens"] * int(not row["correct"]),
            )
            stats.update(trace(d))
            stats.update({"op_" + k: n for k, n in m["decisions"].items()})
            for e in events:
                if e["event_type"] == "assignment_result":
                    stats["end_" + e["status"]] += 1
            if version != "v368":
                counts = inspect(root, label, task)
                stats.update({"audit_" + k: n for k, n in counts.items()})
            if version == "v370" and g != "S":
                c, items = outcomes(d)
                checks[label + "/" + task] = dict(counts=c, items=items)
            totals[version][g].update(stats)
    table("runs.csv", details)
    table("return.csv", sorted(offers, key=lambda r: (r["task"], r["arm"], r["event"])))
    table("repair.csv", sorted(repairs, key=lambda r: (r["task"], r["arm"], r["through"])))
    dump("summary.json", dict(groups=totals, phases=phases, opportunities=checks))
    dump("prompts.json", index)


def appendix():
    lib = read(OUT / "prompts.json")
    doc = DOC.read_text().split(MARK)[0].rstrip()
    lines = [
        doc,
        "",
        MARK,
        "",
        "## 附录　各 Agent 实际收到的提示词",
        "",
        "以下英文按运行原文保留。三轮共 19,535 个有用量记录的请求，成员工具请求 17,952 个，OSA 决策请求 1,144 个，历史摘要请求 439 个。摘要属于辅助调用。表中计数按请求，工具调用和组织调整次数另计。",
        "",
        "同一角色会因当前工作、版本和收尾状态收到不同指令。下列折叠段保留三版 OSA 全文、真实动作菜单样例、成员角色和阶段样例、收尾要求、共用系统提示及摘要模板。相同段落合并。题面、工作状态 JSON、历史对话、工具参数定义和模型推理不展开。摘要中的 {{EVENTS}} 代替历史事件。",
        "",
        "[完整提示词索引](../../artifacts/local-v368-v370-audit/prompts.json)按文本 SHA-256 收录 100 种非空成员指导段和 316 种菜单等内容。uses 按版本、组、成员和阶段计数，example 给出首次抽取位置。相同文字可在多个角色或阶段复用。单人常规请求的指导段可为空，仍收到共用系统指令、工作区说明和任务。",
        "",
    ]

    def block(label, body, opened=False):
        lines.extend(
            [
                "<details open>" if opened else "<details>",
                f"<summary>{label}</summary>",
                "",
                "`" * 5 + "text",
                body,
                "`" * 5,
                "",
                "</details>",
                "",
            ]
        )

    def choices(k, prefix):
        return [r for r in lib[k].values() if any(t.startswith(prefix) for t in r["uses"])]

    def all_text(k):
        return "\n\n".join(x["text"] for x in lib[k].values())

    def common(k, prefix):
        return max(
            choices(k, prefix),
            key=lambda v: sum(c for t, c in v["uses"].items() if t.startswith(prefix)),
        )["text"]

    lines.extend(["### A　OSA 的组织决策指令", ""])
    for v in VERSIONS:
        block(v + "　系统指令", common("osa", v), v == "v370")
        m = max(choices("menu", v), key=lambda r: len(r["text"]))
        block(v + "　一次实际动作菜单 · " + m["example"], m["text"])
    block("正常决策和纠错时送入的字段", all_text("osa_fields"))
    block("纠错提示样例", "\n\n".join(x["text"] for x in choices("correction", "v370")[:3]))
    lines.extend(
        [
            "### B　单人负责人、固定三人和动态普通组",
            "",
            "S 的 A 独立交付。F3 的 A、B、C 分别负责集成、定位和替代方向。D0 与 D2 的 B、C、D 是可调配的成员编号，并不永久代表某个工种。具体职责还由当前工作问题和预期产物决定。",
            "",
        ]
    )
    for i, r in enumerate(lib["common"].values(), 1):
        block("工作区说明 " + str(i) + " · " + r["example"], r["text"])
    blocks = defaultdict(list)
    for v in VERSIONS:
        for role in ["S/A", "F3/A", "F3/B", "F3/C", "D0/A", "D0/B", "D0/C", "D0/D"]:
            tag = v + "/" + role + "/"
            if choices("guide", tag):
                blocks[common("guide", tag)].append(v + "/" + role)
    for text, roles in blocks.items():
        block("、".join(roles) + " 的常见非空角色段", text)
    block("工作问题原文", all_text("objective"))
    block("预期产物原文", all_text("expected_output"))
    lines.extend(
        [
            "### C　D2 的当前工作目标",
            "",
            "按版本、成员和阶段分别选取出现最多的完整指导段，再合并相同文字。分工由当时的组织状态决定，样例中的成员与对象不能泛化到全部回合。",
            "",
        ]
    )
    stages = {
        "explore": "独立起步",
        "distinguish": "区分解释",
        "implement": "实施修复",
        "challenge": "反证候选",
        "return": "优先交回",
        "repair": "返修",
        "integrate": "集成与收尾",
    }
    blocks = defaultdict(list)
    for phase, name in stages.items():
        for v in VERSIONS:
            for role in "ABCD":
                tag = f"{v}/D2/{role}/{phase}"
                if choices("guide", tag):
                    blocks[common("guide", tag)].append(v + " " + role + " " + name)
    for text, roles in blocks.items():
        block("、".join(roles), text, "优先交回" in roles[0])
    lines.extend(["### D　辅助指令与共用系统提示", ""])
    for k, title in [
        ("next_priority", "工作优先顺序"),
        ("owner_priority", "负责人重点"),
        ("division_of_work", "伙伴承担实现时的分工"),
        ("test_recovery", "测试受阻"),
        ("reporting", "报告"),
        ("verification_guide", "公开测试"),
        ("limits", "检查限制"),
        ("review_guide", "版本检查"),
        ("patch_note", "应用补丁"),
        ("reminder", "提交和卡住后的提示"),
        ("summary", "历史摘要模板"),
        ("system", "OpenHands 共用系统提示全文"),
    ]:
        block(title, all_text(k))
    DOC.write_text("\n".join(lines))


if __name__ == "__main__":
    if sys.argv[1] != "--appendix":
        audit(Path(sys.argv[1]))
    if DOC.exists():
        appendix()
