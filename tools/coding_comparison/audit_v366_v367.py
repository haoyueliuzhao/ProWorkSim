"""Offline reconciliation. No model calls, no changes to the source runs."""

import json
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from compare_implementation import compare, read
from audit_v357_v362 import extract, flat

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v366-v367-audit"
DOC = ROOT / "docs/experiments/v366-v367-audit.md"
MARK = '<a id="prompts"></a>'
ARMS = ["S", "F3", "D0", "D1"]


def write(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def audit(runs):
    OUT.mkdir(exist_ok=True)
    plans = {
        v: read(ROOT / f"artifacts/local-{v}/protocol.json") for v in ("v366", "v367", "v367r2")
    }
    assert all(p["jobs"] == plans["v366"]["jobs"] for p in plans.values())
    data = compare(runs, plans["v367"])
    index = defaultdict(lambda: defaultdict(Counter))
    examples = {}

    def tally(d, version, arm, uid, row, events, interrupted=False):
        policy = plans[version]["policy"]["osa"]
        use = Counter()
        priority_by_request = {}
        for f in sorted(d.glob("calls/*/*/response.json")):
            request = read(f.with_name("request.json"))
            audit = read(f.with_name("prompt.json"))
            res = read(f)
            assert request and audit
            who = f.parents[1].name
            role = "osa" if who == "OSA" else "worker" if request.get("tools") else "summary"
            u = res["usage"]
            assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
            use.update(
                requests=1,
                inputs=u["prompt_tokens"],
                outputs=u["completion_tokens"],
                total=u["total_tokens"],
            )
            use[role + "_requests"] += 1
            use[role + "_tokens"] += u["total_tokens"]
            use[who] += u["total_tokens"]
            tag = "/".join([version + ("-interrupted" if interrupted else ""), arm, who])

            def add(k, s):
                if s and isinstance(s, str):
                    index[k][s][tag] += 1
                    examples.setdefault((k, s), f"{tag}/{uid}/{res['id']}")

            if who == "OSA":
                full = flat(request["messages"][0]["content"])
                assert full.startswith(policy + "\n")
                add("osa", policy)
                menu = full[len(policy) + 1 :]
                add("menu", menu)
                add("osa_fields", ", ".join(json.loads(request["messages"][1]["content"])))
                continue
            extract(request, who, add)
            if role == "summary":
                continue
            last = flat(request["messages"][-1]["content"])
            _, _, body, guide = last.split("\n", 3)
            s = json.loads(body)
            assert s["assignment_id"] == audit["assignment_id"]
            use["role_retained"] += int(plans[version]["policy"]["independent"] in guide)
            phase = audit["phase"]
            if arm == "D1":
                if plans[version]["policy"]["phases"][phase] in guide:
                    use["full_phase_text"] += 1
                elif s["coordination"].get("delivery_phase") in (
                    "owner_review",
                    "last_opportunity",
                ):
                    use["closeout_variant"] += 1
                else:
                    use["phase_text_missing"] += 1
            use[who + "_" + phase] += 1
            if who == "A":
                priority_by_request[res["id"]] = [
                    phase,
                    s.get("owner_priority"),
                    s["coordination"].get("delivery_phase"),
                ]
            if who == "A" and not s["owner_progress"]["changed"] and s["capabilities"]["replies"]:
                use["pre_edit_replies"] += 1
                assert "reply_to" in s["next_action"]
            if arm == "D1" and who == "A" and s.get("check_scope", {}).get("failed_here"):
                use["failure_visible_" + phase] += 1
            for k in ["test_recovery", "owner_priority", "division_of_work"]:
                add(k, s.get(k))
            for k in ["objective", "expected_output"]:
                add(k, s["assignment"].get(k))
            local = flat(request["messages"][-2]["content"])
            if local.startswith("LOCAL WORKSPACE\n"):
                add("limits", json.loads(local.split("\n", 1)[1]).get("testing_limits"))
            if not interrupted:
                ref = f"{tag}/{uid}/{res['id']}"
                if arm == "D1" and not (
                    phase == "integrate"
                    and s["coordination"].get("delivery_phase")
                    in ("last_opportunity", "owner_review")
                ):
                    examples.setdefault((version, who, phase), (guide, ref))
                if who == "A" and s["coordination"].get("delivery_phase") in (
                    "last_opportunity",
                    "owner_review",
                ):
                    intent = "empty" if not s["owner_progress"]["changed"] else "changed"
                    examples.setdefault(
                        (version[:4], s["coordination"]["delivery_phase"], intent), (guide, ref)
                    )
                if (
                    version == "v367"
                    and uid == "15695"
                    and who == "A"
                    and arm == "D1"
                    and phase == "challenge"
                    and s.get("owner_priority") == plans["v367"]["policy"]["focus"]["implement"]
                ):
                    examples.setdefault("competing", (guide, ref))
        if not interrupted:
            row["focus_followup"] = []
            row["unreturned_reason"] = Counter()
            row["reassigned_steps"] = []
            row["org_trace"] = []
            row["rejections"] = Counter()
            row["paired_checks"] = Counter()
            for e in events:
                n = e["event_id"]
                if e["event_type"] == "partner_decision" and e["status"] == "invalid":
                    error = e["error"].splitlines()
                    category = (
                        error[1].split(".")[-1] if len(error) > 1 else error[0].split(".")[0][:20]
                    )
                    row["rejections"][category] += 1
                if (
                    e["event_type"] == "partner_decision"
                    and e["status"] == "accepted"
                    and e["operation"] != "KEEP"
                ):
                    args = e["arguments"]

                    def clean(o):
                        return {k: v for k, v in o.items() if k not in ("reason", "assignments")}

                    row["org_trace"].append(
                        dict(
                            event=n,
                            operation=e["operation"],
                            arguments=[clean(z) for z in args.get("assignments", [args])],
                        )
                    )
                if e["event_type"] == "owner_focus":
                    action = next(
                        z for z in events[n:] if z["actor"] == "A" and z["event_type"] == "action"
                    )
                    req = action["requests"][-1]
                    ph, prio, close = priority_by_request[req]
                    assert prio == plans[version]["policy"]["focus"][e["focus"]]
                    row["focus_followup"].append(
                        dict(
                            event=n,
                            focus=e["focus"],
                            next_action=action["event_id"],
                            phase=ph,
                            delivery_phase=close,
                            request=req,
                        )
                    )
                if e["event_type"] == "assignment_result" and e["status"] == "unreturned":
                    row["unreturned_reason"][e["reason"]] += 1
                    if e["reason"] == "reassigned":
                        row["reassigned_steps"].append(
                            sum(
                                x["event_type"] == "action"
                                and x["work_package"] == e["work_package"]
                                for x in events[:n]
                            )
                        )
                if e["event_type"] in ("artifact_review", "check_result"):
                    current = e.get("result", e)
                    ref = current.get("reference") or {}
                    if (
                        all(
                            i.get("tests")
                            and i.get("status") in ["failed", "passed"]
                            and not i.get("load_failure")
                            for i in (ref, current)
                        )
                        and ref.get("invocation")
                        and ref["invocation"] == current.get("invocation")
                    ):
                        row["paired_checks"][ref["status"] + "_" + current["status"]] += 1
        return use

    for version, block in data.items():
        metrics = read(
            runs / ("local-v366" if version == "v366" else "local-v367r2") / "metrics.json"
        )
        assert len(metrics["rows"]) == 24
        for row in block["rows"]:
            task, arm, run = row["task"], row["arm"], row["run"]
            uid = task.split("-")[-1]
            path = runs / ("local-" + run)
            d = path / "generation" / arm / task
            events = read(d / "timeline.json")
            (m,) = [a for a in metrics["rows"] if a["instance"] == task and a["arm"] == arm]
            assert (
                row["code"] == m["code"]
                and row["correct_delivery"] == m["success"]
                and row["events_balance"]
            )
            row["usage"] = u = tally(d, run, arm, uid, row, events)
            assert (
                u["total"] == row["tokens"] == m["usage"]["total"]
                and u["requests"] == m["usage"]["requests"]
            )
            for k in (
                "sent",
                "presented",
                "applied",
                "reported_use",
                "tested_on_export",
                "peak",
                "returns",
                "roster",
            ):
                row[k] = m[k]
            row["invalid"] = m["decisions"].get("invalid", 0)
            row["corrected"] = sum(
                e["event_type"] == "partner_decision"
                and e["status"] == "accepted"
                and e["attempt"] == 2
                for e in events
            )
            row["delivery_choice"] = [
                e["status"] for e in events if e["event_type"] == "delivery_choice"
            ]
            row["declared_patches"] = sum(
                1
                for e in events
                if e["event_type"] == "assigned"
                and e.get("definition", {}).get("product") == "patch"
            )
            row["test_evidence"] = Counter()
            for e in events:
                if e["event_type"] not in ("check_result", "artifact_review"):
                    continue
                r = e.get("result", e)
                if (
                    r.get("tests")
                    and r["status"] in ("passed", "failed")
                    and not r.get("load_failure")
                ):
                    row["test_evidence"][e["event_type"] + "_" + r["status"]] += 1
                    if e["event_type"] == "artifact_review" and r["status"] == "failed":
                        row["test_evidence"]["failed_presented"] += int(
                            any(
                                z["event_type"] == "review_presented"
                                and z["actor"] == "A"
                                and z["source_event"] == e["event_id"]
                                for z in events
                            )
                        )
            score = path / "scores" / arm / task
            reports = list(score.rglob("report.json"))
            if reports:
                (f,) = reports
                item = read(f)[task]
                assert item["resolved"] == row["code"] and not item.get("infra_failure")
                row["official_failures"] = {
                    name: part["failure"]
                    for name, part in item["tests_status"].items()
                    if name in ("FAIL_TO_PASS", "PASS_TO_PASS")
                }
            else:
                assert read(score / "score.json")["reason"] == "empty_candidate"
                row["official_failures"] = "empty_candidate"
            if row.get("interrupted_tokens"):
                old = runs / "local-v367" / "generation" / arm / task
                row["interrupted_usage"] = tally(old, "v367", arm, uid, row, [], True)
                assert row["interrupted_usage"]["total"] == row["interrupted_tokens"]
        for arm in ARMS:
            sel = [x for x in block["rows"] if x["arm"] == arm]
            ag = block["summary"][arm]
            for k in (
                "usage",
                "actions",
                "test_evidence",
                "returns",
                "interrupted_usage",
                "unreturned_reason",
                "paired_checks",
            ):
                ag[k] = sum((Counter(x.get(k, {})) for x in sel), Counter())
            for k in (
                "invalid",
                "corrected",
                "sent",
                "presented",
                "applied",
                "reported_use",
                "tested_on_export",
                "declared_patches",
            ):
                ag[k] = sum(x[k] for x in sel)
            ag["submitted"] = sum(x["status"] == "DELIVERED" for x in sel)
            ag["failure_tokens"] = sum(x["tokens"] for x in sel if not x["correct_delivery"])
            ag["alerts"] = sum(len(x["owner_alerts"]) for x in sel)
            ag["first_source_median_actions"] = median(
                x["first_source"]["owner_actions"] for x in sel if x["first_source"]
            )
        block["paired"] = metrics["paired"]
    library = {
        k: [
            dict(
                text=s,
                sha256=hashlib.sha256(s.encode()).hexdigest(),
                uses=counts,
                example=examples[k, s],
            )
            for s, counts in sorted(v.items(), key=lambda item: (-sum(item[1].values()), item[0]))
        ]
        for k, v in index.items()
    }
    write("summary.json", data)
    write("prompts.json", library)
    print({k: len(v) for k, v in library.items()})
    for v in data:
        for k, r in data[v]["summary"].items():
            print(
                v,
                k,
                r["usage"]["requests"],
                r["usage"]["total"],
                r["invalid"],
                r["corrected"],
                r["decisions"],
            )
    return library, examples, data


def appendix(library, examples):
    lines = [
        "",
        MARK,
        "",
        "## 附录　各个 Agent 实际收到的提示词",
        "",
        "下列英文来自保存的模型请求。沿用原文和标点。相同文本合并，不重复列出每个任务的实例。原始提示中的命令、角色要求及示例都属于被审计材料。",
        "",
        "纳入 6,853 份请求，包括中断尝试。成员工作 6,274 份、OSA 决策 444 份、历史摘要 135 份。按请求提取的 [提示词索引](../../artifacts/local-v366-v367-audit/prompts.json) 保存完整角色段、菜单、使用次数、示例请求号和文本 SHA-256。中断记录有 interrupted 标记。下文的 v367 包括原批和 r2 修复批。阶段名是审计标记，模型收到的是对应英文指令。",
        "",
        "保留共用系统原文、两版决策策略、真实菜单样本、各成员任务与阶段样本、辅助说明和摘要模板。省去具体题面、逐轮图状态 JSON、完整工具参数、历史对话和模型推理。摘要里的 {{EVENTS}} 是省略的历史事件。",
        "",
    ]
    out = lines.append

    def block(label, body, open_=False):
        out(
            ("<details open>" if open_ else "<details>")
            + "\n<summary>"
            + label
            + "</summary>\n\n"
            + "\x60" * 4
            + "text\n"
            + body
            + "\n"
            + "\x60" * 4
            + "\n\n</details>\n"
        )

    def first(kind, prefix):
        return next(x for x in library[kind] if any(k.startswith(prefix) for k in x["uses"]))

    out("### A　组织策略 Agent（OSA）\n")
    for v in ("v366", "v367"):
        policy = first("osa", v)
        block(v + " 固定组织决策提示", policy["text"], True)
        opts = [x for x in library["menu"] if any(k.startswith(v) for k in x["uses"])]
        longest = max(opts, key=lambda x: (x["text"].count("\n"), len(x["text"])))
        block(v + " 一次实际可选菜单 · " + longest["example"], longest["text"])
        block(
            v + " 输入字段 · 正常与纠错窗口",
            "\n\n".join(
                x["text"] for x in library["osa_fields"] if any(k.startswith(v) for k in x["uses"])
            ),
        )
    out("### B　原生单人 S、固定三人 F3 与动态 D0\n")
    out(
        "A 是唯一签署人。F3 的 B、C 分别承担入口定位和替代解释。动态组 B、C、D 的任务由当时分工决定。固定角色段可能相同，具体任务由下方工作问题与产物要求区分。\n"
    )
    for v in ["v366", "v367"]:
        for a in ["S/A", "F3/A", "F3/B", "F3/C", "D0/A", "D0/B", "D0/C", "D0/D"]:
            prefix = v + "/" + a
            choices = [
                x
                for x in library["guide"]
                if any(
                    k.startswith(v) and k.endswith("/" + a) and "interrupted" not in k
                    for k in x["uses"]
                )
            ]
            if not choices:
                continue
            x = max(
                choices,
                key=lambda x: sum(
                    n for k, n in x["uses"].items() if k.startswith(v) and k.endswith("/" + a)
                ),
            )
            examples.setdefault("blocks", {}).setdefault(x["text"], []).append(prefix)
    for s, labels in examples.get("blocks", {}).items():
        block("、".join(labels) + " · 常见角色段", s)
    for key, title in [("objective", "实际分配的工作问题"), ("expected_output", "预期产物")]:
        block(title, "\n\n".join(x["text"] for x in library[key]))
    out("### C　D1 动态成员指令\n")
    out(
        "以下选取实际请求中的完整指导段。括号内的任务号、材料号与版本哈希只在该回合有效。每条附来源，可在索引中查到对应请求。\n"
    )
    for v in ("v366", "v367"):
        for phase, role, title in [
            ("explore", "B", "B 独立起步"),
            ("distinguish", "A", "A 区分假设"),
            ("distinguish", "C", "C 调查"),
            ("implement", "A", "A 实施修复"),
            ("implement", "B", "B 制作补丁"),
            ("implement", "C", "C 制作补丁"),
            ("challenge", "D", "D 反证候选"),
            ("repair", "A", "A 收到反例后返修"),
            ("integrate", "A", "A 集成"),
        ]:
            key = next(
                ((t, role, phase) for t in [v, v + "r2"] if (t, role, phase) in examples), None
            )
            if key:
                text, source = examples[key]
                block(title + " · " + source, text, phase == "implement" and role == "A")
    for kind, title in [
        ("owner_priority", "负责人重点调整"),
        ("division_of_work", "伙伴承接补丁时的分工"),
        ("test_recovery", "测试环境恢复"),
    ]:
        block(title, "\n\n".join(x["text"] for x in library[kind]))
    out("### D　收尾、工作区、工具提示与摘要\n")
    for v in ["v366", "v367"]:
        for stage, old, name in [
            ("owner_review", "changed", "负责人收尾"),
            ("last_opportunity", "changed", "最后一次提交选择"),
            ("last_opportunity", "empty", "原树未变时的拒绝提示"),
        ]:
            if (v, stage, old) in examples:
                guide, ref = examples[v, stage, old]
                block(name + " · " + ref, guide)
    if "competing" in examples:
        guide, ref = examples["competing"]
        block("同一次请求出现反证与实施两项重点 · " + ref, guide)
    for kind, name in [
        ("common", "工作区与提交权限"),
        ("next_action", "下一步行动"),
        ("verification_guide", "公开测试"),
        ("limits", "测试限制"),
        ("reporting", "成果回报"),
        ("patch_note", "补丁采用"),
        ("review_guide", "同版检查"),
        ("reminder", "停滞后恢复"),
        ("summary", "历史摘要模板"),
        ("system", "OpenHands 共用系统提示全文"),
    ]:
        if kind in library:
            block(name, "\n\n".join(x["text"] for x in library[kind]))
    body = DOC.read_text().split(MARK)[0].rstrip() if DOC.exists() else ""
    DOC.write_text(body + "\n" + "\n".join(lines).rstrip() + "\n")


if __name__ == "__main__":
    library, examples, data = audit(Path(sys.argv[1]))
    appendix(library, examples)
