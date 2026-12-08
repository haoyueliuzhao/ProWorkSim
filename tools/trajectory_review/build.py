"""Export a local, read-only v305 audit snapshot; run with Python 3."""

import json
import os
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
NAME = "osa-autonomous-v305"
ART = ROOT / "artifacts" / NAME
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / NAME
OUT = ART / "trajectory-review.html"
TITLES = [
    "类继承时，测试标记应怎样传递？",
    "让有序集合支持反向迭代",
    "构建命令与 ABI 标签如何配合？",
    "导出 HTML 表格时保留列格式",
    "切片坐标系的像素转换应保持一致",
    "恢复项目依赖查询接口",
]
TOOLS = {}
for group, pairs in {
    "定位": "read_file 读取文件 search_file 在文件内搜索 search_repository 跨仓库搜索 list_files 浏览目录 locate_work 定位工作范围 diff_workspace 查看工作区差异",
    "修改": "write_file 写入文件 replace_file 替换代码 create_file 新建文件 delete_file 删除文件 rename_file 重命名文件",
    "验证": "run_tests 运行公开测试 run_patch_review_tests 测试指定补丁 read_test_result 阅读测试结果 record_public_check 登记公开检查 public_check_status 查看验证记录 org_review_patch 给出复核意见 open_patch_review 打开待审补丁",
    "协作": "send_message 发送消息 fix_patch 固定补丁版本 handoff_patch 交接补丁 integrate_patch 集成补丁 complete_evidence 交付验证证据 adopt_evidence 采用证据 review_evidence 复核证据 begin_work 开始工作包 complete_work 完成工作包 dynamic_status 查看组织状态 read_task 阅读任务 read_work_event 回读项目事件 reopen_work 重开工作包",
    "记录": "work_note 写入工作笔记 work_todo 更新待办事项",
    "收尾": "submit_integration 提交当前集成树 staff_done 结束本人工作 staff_wait 等待 abort_episode 中止回合",
}.items():
    words = pairs.split()
    TOOLS.update({k: (group, v) for k, v in zip(words[::2], words[1::2])})
DEC = {
    "KEEP": "维持当前分工",
    "CHANGE": "激活组织调整",
    "ABSTAIN": "暂不作出调整",
    "unassessed_budget": "资源不足，未完成评估",
}


def load(p):
    return json.loads(p.read_bytes()) if p.is_file() else {}


def ref(p):
    return os.path.relpath(p, ART)


def short(s, n=500):
    if not isinstance(s, str):
        s = json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


OPERATIONS = {
    "ROLE": "分配职责",
    "TURN": "安排行动",
    "LINK": "建立沟通关系",
    "JOIN": "加入成员",
    "RETIRE": "退出成员",
    "SPLIT": "拆分工作包",
    "TRANSFER": "移交工作",
    "DEPEND": "建立依赖",
    "REORDER": "调整顺序",
    "PAUSE": "暂停成员",
    "RESUME": "恢复成员",
}


def describe_op(op):
    fields = [op.get("dimension", ""), OPERATIONS.get(op.get("operation"), op.get("operation", ""))]
    fields.extend(actor(op[k]) for k in ("member", "peer") if op.get(k))
    if op.get("task"):
        fields.append("工作包 " + op["task"])
    if op.get("role"):
        fields.append(op["role"])
    return " · ".join(fields)


def actor(a):
    return {"member_001": "成员 001", "member_002": "成员 002", "member_003": "成员 003"}.get(
        a, a or "系统"
    )


def stream(p):
    if p.exists():
        with p.open("rb") as f:
            for i, line in enumerate(f, 1):
                if not line.endswith(b"\n"):
                    break
                yield i, json.loads(line)


def timeline(ep):
    log = ep / "runtime/experience.jsonl"
    turns = {}
    calls = {}
    events = []
    last = 0
    for line, e in stream(log):
        k = e["kind"]
        v = e["payload"]
        who = e.get("worker_id")
        if k == "organization_work_opportunity_v049":
            last = v["opportunity_ordinal"]
            turns[v.get("opportunity_id")] = last
        if k == "model_response":
            for c in v["response"].get("choices", []):
                for t in c.get("message", {}).get("tool_calls") or []:
                    calls[v["call_id"], t["id"]] = (
                        turns.get(v.get("opportunity_id"), last),
                        t["function"],
                    )
        if k != "model_tool_result":
            continue
        step, fn = calls.get((v.get("call_id"), v.get("model_tool_call_id")), (last, {}))
        op = fn.get("name", "未知工具")
        group, label = TOOLS.get(op, ("其他", op))
        try:
            a = json.loads(fn.get("arguments", "{}"))
        except ValueError:
            a = {}
        if not isinstance(a, dict):
            a = {}
        w = v.get("world_response") or {}
        r = w.get("result") or {}
        if not isinstance(r, dict):
            r = {}
        target = (
            a.get("path") or a.get("task_id") or a.get("patch_id") or a.get("path_prefix") or ""
        )
        if op in ("search_file", "search_repository"):
            target = short(a.get("text", a.get("query", "")), 90) + " " + target
        if op in ("send_message", "handoff_patch"):
            target = " → " + actor(a.get("recipient") or a.get("to_member")) + " " + target
        ok = w.get("ok")
        out = "操作成功" if ok is True else "操作被拒绝" if ok is False else "无明确回执"
        if op in ("run_tests", "run_patch_review_tests") and ok:
            counts = r.get("counts") or {}
            out = (
                (
                    "测试通过"
                    if r.get("passed") is True
                    else "测试未通过"
                    if r.get("passed") is False
                    else "测试状态未定"
                )
                if r.get("executed")
                else "未证实执行"
            )
            out += "　" + " · ".join(
                str(counts[key]) + suffix
                for key, suffix in [("passed", " 通过"), ("failed", " 失败"), ("errors", " 错误")]
                if counts.get(key) is not None
            )
            target = ", ".join((a.get("selection") or {}).get("targets") or []) or target
        if ok is True and op in ("search_file", "search_repository"):
            matches = r.get("total_matches", len(r.get("matches") or []))
            out = f"返回 {matches} 个匹配" + ("（本页）" if "total_matches" not in r else "")
        if (
            ok is True
            and op in ("fix_patch", "integrate_patch", "handoff_patch")
            and r.get("patch_id")
        ):
            out += " · 补丁 " + str(r["patch_id"])
        if ok is False:
            out += (
                "　" + short((w.get("error") or {}).get("message", ""), 200)
                if isinstance(w.get("error"), dict)
                else ""
            )
        if op == "submit_integration" and r.get("submitted"):
            out = "已主动提交；正确性见官方评分"
        detail = {k: short(val, 950) for k, val in a.items() if val is not None}
        version = r.get("source_reference") or {}
        version = version.get("version_id") if isinstance(version, dict) else None
        events.append(
            dict(
                step=step,
                who=actor(who),
                group=group,
                title=label,
                target=target,
                out=out,
                negative=ok is False or r.get("passed") is False,
                detail=detail,
                version=version,
                source=ref(log),
                line=line,
                op=op,
            )
        )
    for p in sorted((ep / "decisions").glob("*/decision.json")):
        d = load(p)
        pr = load(p.with_name("proposal.json"))
        st = load(p.with_name("state.json"))
        choice = pr.get("choice")
        ops = st.get("candidates", {}).get(choice, {}).get("operations", [])
        events.append(
            dict(
                step=d["opportunity"],
                who="组织策略 OSA",
                group="组织",
                title=DEC.get(d["status"], d["status"]),
                target="；".join(describe_op(op) for op in ops),
                out=f"组织图 v{d.get('version_before')} → v{d.get('version_after')}",
                negative=False,
                version=None,
                detail={
                    "模型当时的判断（原文）": short(
                        (pr.get("assessment") or {}).get("event", ""), 1400
                    ),
                    "组织操作": short(ops, 1600),
                    "重评条件": short(pr.get("reevaluate"), 500),
                },
                source=ref(p),
                line=None,
                op=d["status"],
            )
        )
    return sorted(events, key=lambda e: (e["step"], e["group"] == "组织"))


def main():
    plan = load(ART / "protocol.json")
    q = {r["task"]: r for r in load(ART / "queue.json") or []}
    sources = {}
    for revised in sorted(ART.parent.glob(NAME + "-fb-r*")):
        for iid in load(revised / "protocol.json").get("pilot", []):
            sources[iid] = GEN.with_name(revised.name)
            q.pop(iid, None)
        q.update({r["task"]: r for r in load(revised / "queue.json") or []})
    data = []
    with sqlite3.connect(f"file:{ROOT / plan['ledger']}?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        for idx, row in enumerate(plan["rows"]):
            iid = row["instance_id"]
            pk = load(ART / "inputs" / (iid + ".json"))
            runs = {}
            for arm in plan["arms"]:
                source = sources.get(iid, GEN)
                slot = q.get(iid, {})
                folder = source / arm / iid
                ep = folder / "episode"
                end = load(folder / "generation-status.json")
                grade = load(folder / "endpoints.json")
                opening = load(folder / "opening.json")
                ev = timeline(ep)
                usage = db.execute(
                    "select count(*),coalesce(sum(tokens),0),coalesce(sum(amount),0) from calls where task=? and arm in (?,?) and status='settled'",
                    (iid, source.name + "-" + arm, source.name + "-" + arm + "-opening"),
                ).fetchone()
                code = grade.get("code", {}).get("resolved")
                status = (
                    "技术中断"
                    if end.get("status") == "technical_unknown"
                    else "已评分"
                    if type(code) == bool
                    else "评分未定"
                    if grade
                    else "等待评分"
                    if end
                    else "执行中"
                    if (folder / "started.json").exists()
                    else "环境未准入"
                    if slot.get("controls") is False
                    else "预算未准入"
                    if slot.get("status") == "not_admitted"
                    else "未启动"
                )
                graph = opening.get("graph") or {}
                runs[arm] = dict(
                    status=status,
                    code=code,
                    delivery=grade.get("delivery", {}).get("resolved"),
                    usage=usage,
                    events=ev,
                    groups=dict(Counter(e["group"] for e in ev)),
                    packages=[
                        dict(
                            id=p["id"],
                            owner=actor(p.get("owner")),
                            recipient=actor(p.get("recipient")),
                            product=short(p.get("product", ""), 700),
                        )
                        for p in graph.get("packages", [])
                    ],
                    opening=opening.get("status"),
                    links={
                        label: ref(path)
                        for label, path in [
                            ("开局记录", folder / "opening.json"),
                            ("运行终态", folder / "generation-status.json"),
                            ("评分回执", folder / "endpoints.json"),
                        ]
                        if path.is_file()
                    },
                )
            data.append(
                dict(
                    id=iid,
                    name=TITLES[idx],
                    repo=row["repo"],
                    bench=row["benchmark"],
                    issue=pk["issue"],
                    runs=runs,
                )
            )
    snapshot = dict(
        time=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M"), tasks=data
    )
    html = (
        Path(__file__)
        .with_name("page.html")
        .read_text()
        .replace(
            "__SNAPSHOT__",
            json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
        )
    )
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(html)
    tmp.replace(OUT)


if __name__ == "__main__":
    main()
