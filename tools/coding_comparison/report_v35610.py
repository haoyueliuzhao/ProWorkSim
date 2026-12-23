"""Read-only cross-run audit. Only export model-facing instructions and public metadata."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from hashlib import sha256

from audit_v35610 import windows
from export_v351_prompts import flat, dump
from report_v3562_snapshot import code, fold

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v35610-review"
DOC = ROOT / "docs/experiments/v3567-v35610-audit.md"
MARK = "<!-- actual-prompt-appendix -->"


def read(f):
    return json.loads(f.read_bytes())


def table(name, items):
    with (OUT / name).open("w") as f:
        writer = csv.DictWriter(f, list(items[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(items)


def extract():
    OUT.mkdir(exist_ok=True)
    catalog = defaultdict(dict)
    examples = {}
    rows = []
    choices = []
    errors = []
    volumes = []
    for v, run in [("9", "9a"), ("10", "10")]:
        name = "v356." + v
        root = ROOT.parent / "ProWorkSim/runs" / ("local-v356r" + run)
        m = read(root / "metrics.json")
        plan = read(ROOT / f"artifacts/local-v356{v}/protocol.json")
        assert sorted(plan["jobs"]) == sorted([r["task"], r["group"]] for r in m["rows"])
        assert all(r["tokens"] <= plan["team_tokens"] for r in m["rows"])
        assert len(m["rows"]) == 18 and all(r["accounted"] for r in m["rows"])
        for r in m["rows"] + [None]:
            probe = r is None
            arm = "probe" if probe else r["group"]
            iid = "fixture" if probe else r["task"]
            label = name + " " + arm
            d = root / "probe" if probe else root / "generation" / arm / iid
            events = read((d / "D" if probe else d) / "timeline.json")
            if v == "10":
                windows(events)
            stats = Counter()
            cost = Counter()
            seen_errors = {
                e["request"]: e
                for e in events
                if e["event_type"] == "public_test_arguments" and e["status"] == "rejected"
            }
            trigger = {e["request"]: e for e in events if e["event_type"] == "partner_decision"}
            for f in sorted(d.glob("calls/*/*/response.json")):
                actor = f.parents[1].name
                res = read(f)
                q = read(f.with_name("request.json"))
                ref = str(f.parent.relative_to(root.parent))
                role = label + "/" + actor
                msgs = q["messages"]
                tools = q.get("tools", [])
                instruction = flat(msgs[0]["content"])

                def add(key, text):
                    if not text:
                        return
                    item = catalog[key].setdefault(text, dict(source=ref, requests=Counter()))
                    item["requests"][role] += 1

                def sample(key, value):
                    examples.setdefault(key, dict(source=ref, value=value))

                u = res["usage"]
                stats["input"] += u["prompt_tokens"]
                stats["output"] += u["completion_tokens"]
                cost[actor] += u["total_tokens"]
                if actor == "OSA":
                    stats["OSA"] += 1
                    add("osa/" + v, instruction)
                    state = json.loads(msgs[1]["content"])
                    sample("osa/" + v, dict(keys=list(state), tools=tools))
                    e = trigger[res["id"]]
                    for item in state["results"]:
                        if item.get("owner_response"):
                            sample("response", item)
                        if item.get("kind") == "first_published_source":
                            sample("candidate", item)
                    choices.append(
                        dict(
                            version=name,
                            arm=arm,
                            task=iid,
                            event=e["event_id"],
                            action=e["operation"],
                            status=e["status"],
                            attempt=e["attempt"],
                            trigger=",".join(x["kind"] for x in state["results"]),
                            source_ids=e["sources"],
                            observed_tools=[
                                z["owner_response"]["tools"]
                                for z in state["results"]
                                if z.get("owner_response")
                            ],
                            source_paths=state.get("modified_source_paths"),
                            candidate=state.get("available_candidate"),
                            remaining=state["remaining_team_tokens"],
                            reason=e["arguments"].get("reason"),
                            usage=u["total_tokens"],
                            request=res["id"],
                        )
                    )
                    continue
                if not tools:
                    stats["summary"] += 1
                    left, sep, right = instruction.partition("<EVENT>")
                    assert sep and "</EVENT>" in right
                    add("summary", left + "{{EVENTS}}" + right.rsplit("</EVENT>", 1)[1])
                    continue
                stats[actor] += 1
                add("system", instruction)
                tag, common, raw, guide = flat(msgs[-1]["content"]).split("\n", 3)
                assert tag == "CURRENT ORGANIZATION"
                s = json.loads(raw)
                add("common", common)
                add("guide", guide)
                for key in (
                    "access",
                    "next_action",
                    "original_goal",
                    "comparison",
                    "overlap_warning",
                ):
                    add(key, s.get(key))
                for key in ("reporting", "convention", "interpretation"):
                    add(key, s["coordination"].get(key))
                add("note", s["coordination"].get("export_state", {}).get("note"))
                if len(msgs) == 4 and not probe:
                    sample(
                        "role/" + arm + "/" + actor,
                        {
                            k: s[k]
                            for k in (
                                "you",
                                "integrator",
                                "assignment",
                                "consumer",
                                "output_contract",
                                "capabilities",
                            )
                            if k in s
                        },
                    )
                area = json.loads(flat(msgs[-2]["content"]).split("\n", 1)[1])
                for key in ("verification_guide", "review_guide", "patch_note", "runner_note"):
                    add(key, area.get(key))
                for msg in msgs:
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
                        )
                    ):
                        add("reminders", txt.splitlines()[0])
                for tool in tools:
                    fn = tool["function"]
                    key = fn["name"]
                    props = fn["parameters"]["properties"]
                    add("tool/" + key, fn["description"])
                    if key == "public_test":
                        key += "/" + v + ("/peer" if "finding" in props else "/local")
                    if key == "share" and "reply_to" in props:
                        key += "/reply"
                    sample("api/" + key, fn)
                for call in res["choices"][0]["message"].get("tool_calls") or []:
                    if call["function"]["name"] != "public_test":
                        continue
                    stats["public_test"] += 1
                    args = json.loads(call["function"]["arguments"])
                    err = seen_errors.get(res["id"])
                    if err and err["call"] == call["id"]:
                        stats["refused"] += 1
                        later = next(
                            (
                                e["event_id"]
                                for e in events
                                if e["actor"] == actor
                                and e["event_type"] == "check_result"
                                and e.get("tests")
                                and e["event_id"] > err["event_id"]
                            ),
                            None,
                        )
                        errors.append(
                            dict(
                                version=name,
                                task=iid,
                                group=arm,
                                member=actor,
                                event=err["event_id"],
                                field=err["field"],
                                timeout=args.get("timeout"),
                                keys=sorted(args),
                                later_counted_check=later,
                                request=res["id"],
                            )
                        )
            total = stats["input"] + stats["output"]
            assert (
                total
                == sum(cost.values())
                == (r["tokens"] if not probe else m["probe"]["model_tokens"])
            )
            volumes.append(
                dict(
                    version=name,
                    task=iid,
                    group=arm,
                    **{
                        k: stats[k]
                        for k in ("A", "B", "OSA", "summary", "input", "output", "public_test")
                    },
                    refused=stats["refused"] if v == "10" else None,
                    tokens=total,
                )
            )
            if probe:
                continue
            term = read(d / "terminal.json")
            patch = read(d / "prediction.json")["model_patch"]
            grade = root / "scores" / arm / iid
            assert sha256(patch.encode("utf-8", "surrogateescape")).hexdigest() == term["digest"]
            scored = read(grade / "score.json")
            assert r["code"] is scored["resolved"] and type(r["code"]) is bool
            if patch:
                checks = read(next(grade.rglob("report.json")))[iid]["tests_status"]
            else:
                assert scored["reason"] == "empty_candidate"
                checks = {}
            rows.append(
                dict(
                    version=name,
                    task=iid,
                    group=arm,
                    code=r["code"],
                    submitted=r["delivery"],
                    correct_delivery=r["success"],
                    empty=not patch,
                    termination=r["termination"],
                    token=total,
                    A=cost["A"],
                    B=cost["B"],
                    OSA=cost["OSA"],
                    generation_minutes=round(r["seconds"] / 60, 3),
                    failed_targets=checks.get("FAIL_TO_PASS", {}).get("failure", []),
                    regressions=checks.get("PASS_TO_PASS", {}).get("failure", []),
                    peer_sent=sum(e["event_type"] == "send" and e["actor"] == "B" for e in events),
                    peer_presented=sum(
                        e["event_type"] == "presented" and e["actor"] == "A" for e in events
                    ),
                    reassignments=r["reassigned"],
                    tree=term["tree"],
                )
            )
    table("outcomes.csv", rows)
    table("requests.csv", volumes)
    table("decisions.csv", sorted(choices, key=lambda z: (z["version"], z["task"], z["event"])))
    table("public-test-rejections.csv", errors)
    data = {
        k: [dict(text=t, **metadata) for t, metadata in bank.items()] for k, bank in catalog.items()
    }
    (OUT / "prompts.json").write_text(dump(dict(catalog=data, examples=examples)) + "\n")
    print({k: len(v) for k, v in data.items()}, list(examples))


def render():
    data = read(OUT / "prompts.json")
    cat = data["catalog"]
    examples = data["examples"]

    def parts(*keys):
        chunks = []
        for k in keys:
            for line in cat.get(k, []):
                labels = "、".join(line["requests"])
                chunks.append(labels + "\n" + code(line["text"]))
        return "\n".join(chunks)

    def example(key):
        s = examples[key]
        return "示例位置 `" + s["source"] + "`\n" + code(dump(s["value"]), "json")

    with (OUT / "requests.csv").open() as f:
        activity = list(csv.DictReader(f))
    with (OUT / "decisions.csv").open() as f:
        decisions = list(csv.DictReader(f))
    lines = [
        '<a id="prompts"></a>',
        "## 附录　各 Agent 的提示词原文",
        "以下摘自 v356.9、v356.10 实际模型请求。相同英文指令只列一次，保留原文与字段名。A 表示负责人，B 表示伙伴，probe 表示工程验收。组名前的版本号表示该片段实际出现的轮次。任务原文及工作区状态按题变化，给出字段和样本，省去完整对话、私有推理和重复工具输出。历史摘要用 {{EVENTS}} 代替可变事件。可在[提示词索引](../../artifacts/local-v35610-review/prompts.json)定位请求和核对出现次数。",
        "|版本|条件|A 工作请求|B 工作请求|OSA|摘要|合计|\n|---|---|---:|---:|---:|---:|---:|",
    ]
    for v in ("v356.9", "v356.10"):
        for g in ("S", "F", "D", "probe"):
            counts = [
                sum(int(r[k]) for r in activity if r["version"] == v and r["group"] == g)
                for k in ("A", "B", "OSA", "summary")
            ]
            lines[-1] += f"\n|{v}|{g}|" + "|".join(map(str, counts + [sum(counts)])) + "|"
    lines.extend(
        [
            "### 附一　历史盲审任务要求",
            "v356.7 的两位独立 Codex 审阅者使用相同判据。这里记录中文评审口径，非系统提示逐字转录。仅依据原始问题、负责人初判、此前可见报告和最近操作。逐条标注新增、独立佐证、复述、错误、无关或无法判断，再分别评估可验证性、正确性、任务相关性与可行动性，提供具体理由。证据不足保留未知。不以模型自称、后续采纳或最终得分判定。自动材料另列。v356.8 没有真实模型调用。",
            "### 附二　OSA 决策提示",
            "两轮都只提供三类动作。以下先给出系统指令，再列一次真实请求的状态字段及操作定义。具体题号、可选要求、候选是否可用和历史事实会随时刻变化。",
        ]
    )
    for n in ("9", "10"):
        lines.extend(
            [
                f"#### v356.{n}",
                parts("osa/" + n),
                fold("输入字段、动作和参数示例", example("osa/" + n)),
            ]
        )
    lines.append(
        fold("新版的报告反馈与首次源码候选示例", example("response") + example("candidate"))
    )
    lines.extend(
        [
            "#### 正式决策的实际输入与输出范围",
            "共 "
            + str(sum(r["arm"] == "D" for r in decisions))
            + " 次。未出现需要格式重试的正式决策。逐次选择、触发事件和模型给出的理由见[决策清单](../../artifacts/local-v35610-review/decisions.csv)。",
            "### 附三　原生单人与团队负责人 A、伙伴 B",
            fold("共用的 OpenHands 系统指令全文", parts("system")),
            "#### 角色与工作阶段指令",
            parts("guide"),
            fold(
                "各组初始工作目标、职责及工具权限",
                "\n".join(
                    "**" + k[5:] + "**\n\n" + example(k)
                    for k in sorted(examples)
                    if k.startswith("role/")
                ),
            ),
            fold(
                "运行环境、权限与交付约定",
                parts("common", "access", "original_goal", "note", "reminders"),
            ),
            fold(
                "当前操作、共享与验证说明",
                parts(
                    "next_action",
                    "convention",
                    "reporting",
                    "interpretation",
                    "verification_guide",
                    "review_guide",
                    "patch_note",
                    "runner_note",
                ),
            ),
            "### 附四　工具说明与参数",
            "每种主要参数结构选一个实发样例。local 指没有可选伙伴版本时的示例，peer 表示参数结构内出现 finding 字段，不能据此认定某一次调用已经具备可用版本。两轮的 public_test 分开列出。",
        ]
    )
    for key in sorted(examples):
        if key.startswith("api/"):
            lines.append(fold(key[4:], example(key)))
    lines.extend(
        [
            fold(
                "各工具出现过的说明文本",
                "\n".join(
                    "**" + k[5:] + "**\n" + parts(k) for k in sorted(cat) if k.startswith("tool/")
                ),
            ),
            "### 附五　历史摘要模型",
            parts("summary"),
        ]
    )
    intro = DOC.read_text().split(MARK)[0].rstrip()
    DOC.write_text(
        intro + "\n\n" + MARK + "\n\n" + "\n\n".join(line.strip() for line in lines) + "\n"
    )


if __name__ == "__main__":
    extract()
    render()
