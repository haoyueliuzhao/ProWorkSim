"""Collect one read-only queue snapshot and prompt samples without private worker histories."""

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from status_v344 import ROOT, read, status

ROOT_RUN = ROOT / "runs/local-v344"


def flat(content):
    if isinstance(content, str):
        return content
    return "\n".join(x["text"] for x in content if x["type"] == "text")


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False)


def task_info(row, prompts, examples):
    arm, task = row["arm"], row["task"]
    d = ROOT_RUN / "generation" / arm / task
    timeline = read(d / "timeline.json") or []
    end = read(d / "terminal.json")
    stats = Counter()
    tools = Counter()
    people = defaultdict(Counter)
    files = sorted(d.glob("calls/*/*/response.json"), key=lambda p: p.stat().st_mtime_ns)
    for file in files:
        r = read(file)
        if not r or not r.get("usage"):
            continue
        q = read(file.with_name("request.json"))
        u = r["usage"]
        actor = file.parts[-3]
        role = actor if actor == "OSA" or q.get("tools") else "summary"
        key = "worker" if role not in ("OSA", "summary") else role
        for c in (stats, people[actor]):
            c["calls"] += 1
            c["input"] += u["prompt_tokens"]
            c["output"] += u["completion_tokens"]
            c["tokens"] += u["total_tokens"]
            c[key + "_calls"] += 1
            c[key + "_tokens"] += u["total_tokens"]
        msgs = q["messages"]
        system = flat(msgs[0]["content"])
        ref = dict(arm=arm, task=task, actor=actor, request_id=r["id"])

        def add(kind, text):
            item = prompts[kind].setdefault(text, dict(example=ref, arms=Counter()))
            item["arms"][arm] += 1

        if role == "summary":
            prefix, marker, body = system.partition("<EVENT>")
            if marker and "</EVENT>" in body:
                add(
                    "摘要任务",
                    prefix.rstrip() + "\n\n{{EVENTS}}\n\n" + body.rsplit("</EVENT>", 1)[1].strip(),
                )
            else:
                raise ValueError("Unexpected summary envelope")
            continue
        if role == "OSA":
            add("OSA 系统指令", system)
            state = json.loads(msgs[1]["content"])
            stage = "中途" if state["organization"] else "开局"
            examples.setdefault(stage, dict(ref=ref, fields=list(state), tools=q["tools"]))
            if state.get("correction"):
                add("OSA 纠正反馈", state["correction"])
            continue
        add("Worker 系统指令", system)
        ctx = flat(msgs[-1]["content"])
        header, rules, raw, guide = ctx.split("\n", 3)
        if header != "CURRENT ORGANIZATION":
            raise ValueError("Unexpected member envelope")
        state = json.loads(raw)
        add("成员共同指令", rules)
        lead = state["integrator"] == actor
        if state["coordination"].get("selected_events"):
            stats["requests_with_focus_events"] += 1
        tag = state["package"]["role"] + (" · 集成" if lead else " · 协作")
        add("角色指令 " + tag, guide)
        for field in ("convention", "interpretation", "reporting"):
            if state["coordination"].get(field):
                add(field, state["coordination"][field])
        local = flat(msgs[-2]["content"])
        if local.startswith("LOCAL WORKSPACE\n"):
            data = json.loads(local.split("\n", 1)[1])
            for field in ("verification_guide", "patch_note"):
                if data.get(field):
                    add(field, data[field])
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
                    add("收尾通知", line.split("[Finding ")[0].rstrip().split("\n")[0])
        if task.endswith("-15098"):
            examples.setdefault(
                arm + "-" + actor,
                dict(
                    ref=ref,
                    organization=state,
                    local=local if local.startswith("LOCAL WORKSPACE") else None,
                ),
            )
        for tool in q["tools"]:
            f = tool["function"]
            examples.setdefault("tool-" + f["name"], dict(ref=ref, definition=f))
        for call in r["choices"][0]["message"].get("tool_calls") or []:
            tools[call["function"]["name"]] += 1
    if end and stats["tokens"] != end["tokens"]:
        raise ValueError(f"Request reconciliation failed: {task} {arm}")
    row.update(
        tokens=stats["tokens"],
        calls=stats["calls"],
        usage=stats,
        people=people,
        tool_attempts=tools,
    )
    row["opening"] = next((e["graph"] for e in timeline if e["event_type"] == "opening"), None)
    row["termination"] = end.get("termination")
    row["finished"] = end.get("finished")
    row["explicit_finish"] = end.get("explicit_finish")
    row["correct"] = (
        bool(end.get("finished") and row["resolved"]) if row["resolved"] is not None else None
    )
    row["files"] = None
    if end.get("digest"):
        text = (d / "patches" / (end["digest"] + ".diff")).read_text(errors="replace")
        row["files"] = re.findall(r"^diff --git a/(.*?) b/", text, re.M)
    scores = ROOT_RUN / "scores" / arm / task
    row["reason"] = read(scores / "score.json").get("reason")
    if row["resolved"] is not None:
        for report in scores.glob("logs/*/*/*/*/report.json"):
            x = read(report).get(task, {})
            row["official_counts"] = {
                k: [len(v["success"]), len(v["failure"])]
                for k, v in x.get("tests_status", {}).items()
                if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
            }
    org = read(d / "organization.json")
    row["dependencies"] = org.get("dependencies")
    row["send"] = [
        dict(
            event=e["event_id"],
            sender=e["actor"],
            to=e["target"],
            patch=e["has_patch"],
            presented=e.get("available_event"),
        )
        for e in timeline
        if e["event_type"] == "send"
    ]
    row["checks"] = Counter(
        e["runner"] + "/" + e["status"] for e in timeline if e["event_type"] == "check_result"
    )
    assessment = [e for e in timeline if e["event_type"] == "assessment"]
    row["decisions"] = Counter(e.get("decision", {}).get("action", "invalid") for e in assessment)
    row["keep"] = Counter(
        (
            "both"
            if a["focus_events"] and a["order"]
            else "events"
            if a["focus_events"]
            else "next"
            if a["order"]
            else "neither"
        )
        for e in assessment
        if (a := e.get("decision", {})).get("action") == "KEEP"
    )
    row["missing"] = Counter(
        e["decision"]["missing"]
        for e in assessment
        if e.get("decision", {}).get("action") == "ABSTAIN"
    )
    row["invalid"] = Counter(e["reason"] for e in assessment if e["status"] == "invalid")
    row["transitions"] = Counter(e["status"] for e in timeline if e["event_type"] == "transition")
    row["changes"] = []
    for e in timeline:
        if e["event_type"] == "proposal" and set(e["structural"]) - {"D7"}:
            active = next(
                (
                    x["event_id"]
                    for x in timeline
                    if x["event_type"] == "transition"
                    and x["source_event"] == e["event_id"]
                    and x["status"] == "ACTIVE"
                ),
                None,
            )
            row["changes"].append(
                dict(
                    event=e["event_id"], active=active, dimensions=e["structural"], graph=e["graph"]
                )
            )
    row["saved"] = [
        {k: e.get(k) for k in ("event_id", "signals", "remaining", "status")}
        for e in timeline
        if e["event_type"] == "checkpoint"
    ]


def collect(dest):
    dest.mkdir(parents=True, exist_ok=False)

    def stamp():
        return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")

    start = stamp()
    s = status("v344")
    prompts = defaultdict(dict)
    examples = {}
    for row in s["rows"]:
        task_info(row, prompts, examples)
    for arm, g in s["groups"].items():
        rows = [r for r in s["rows"] if r["arm"] == arm]
        scored = [r for r in rows if r["phase"] == "scored"]
        g["tokens"] = sum(r["tokens"] for r in rows)
        g["scored_tokens"] = sum(r["tokens"] for r in scored)
        g["requests"] = sum(r["calls"] for r in rows)
        g["budget"] = sum(r["termination"] == "budget" for r in scored)
        g["scored_per_delivery"] = g["scored_tokens"] / g["correct"] if g["correct"] else None
    data = dict(
        start=start,
        end=stamp(),
        v345=status("v345")["status"]
        if not (ROOT / "artifacts/local-v345/protocol.json").exists()
        else "see separate protocol",
        **s,
    )
    (dest / "snapshot.json").write_text(dump(data) + "\n")
    prompt_rows = {k: [dict(text=t, **x) for t, x in group.items()] for k, group in prompts.items()}
    (dest / "prompts.json").write_text(dump(prompt_rows) + "\n")
    (dest / "examples.json").write_text(dump(examples) + "\n")
    print(start, data["end"], s["groups"], {k: len(v) for k, v in prompts.items()})


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
