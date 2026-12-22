"""Offline v356 audit. Read sealed outputs, not private reasoning, and keep independent retries distinct."""

# ruff: noqa: E402
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from audit_v353_final import production
from export_v351_prompts import flat, dump
from measure_v351 import load

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
MARKER = "PWS_VERIFIED_TEST_PATCH_APPLIED_V1"
from proworksim_coding.runtime_contract import check_surface
from proworksim_coding.coordination import edges

BASE = ROOT / "runs/local-v356"
NEW = ROOT / "runs/local-v356r1"
OUT = ROOT / "artifacts/local-v356-review"
DOC = ROOT / "docs/experiments/v356-consolidated-audit.md"
GROUPS = ("S0", "M0", "P2")
plan = load(ROOT / "artifacts/local-v356/protocol.json")
metrics = load(NEW / "metrics.json")
retry = {(x["task"], x["arm"]): x for x in metrics["original_interruptions"]}


def save(name, obj):
    (OUT / name).write_text(dump(obj) + "\n")


def table(name, rows):
    with (OUT / name).open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def short(iid):
    return (
        dict(django="Django", sympy="SymPy", matplotlib="Matplotlib", **{"sphinx-doc": "Sphinx"})[
            iid.split("__")[0]
        ]
        + "-"
        + iid.rsplit("-", 1)[1]
    )


def name(x):
    return short(x["task"]) + "/" + str(x["seed"])


def folder(x):
    return ROOT / ("runs/local-" + x["revision"]) / "generation" / x["arm"] / x["task"]


def error(s):
    if s.startswith("for ") and "select events" in s:
        return "visibility"
    if "focus_events" in s:
        return "event_format"
    if "output limit" in s:
        return "length"
    if "Dependency cycle" in s:
        return "cycle"
    if "ABSTAIN" in s:
        return "abstain_reason"
    return "combination"


def extract():
    catalog = defaultdict(dict)
    examples = {}
    counts = defaultdict(Counter)
    lookup = {}
    by_dir = defaultdict(list)

    def source(p):
        return str(p.relative_to(ROOT))

    for run in (BASE, NEW):
        for path in sorted(
            list(run.glob("opening/*/*/calls/*/*/response.json"))
            + list(run.glob("generation/*/*/calls/*/*/response.json"))
            + list(run.glob("generation/*/*/search-*/calls/*/*/response.json"))
        ):
            if (
                run == NEW
                and path.relative_to(run).parts[0] == "opening"
                and path.parents[3].is_symlink()
            ):
                continue
            member = path.parents[1].name
            part, arm, task = path.relative_to(run).parts[:3]
            group = (
                "opening"
                if part == "opening"
                else "interrupted"
                if run == BASE and (task, arm) in retry
                else arm[:2]
            )
            src = source(path.parent)
            req = load(path.with_name("request.json"))
            r = load(path)
            uid = r["id"]
            snap = load(path.with_name("snapshot.json"))
            assert uid == snap["request"] and uid not in lookup

            def add(k, v):
                if v:
                    rec = catalog[k].setdefault(v, dict(sample=src, counts=Counter()))
                    rec["counts"][group] += 1

            def sample(k, value):
                examples.setdefault(k, dict(sample=src, value=value))

            msgs = req["messages"]
            sysmsg = flat(msgs[0]["content"])
            tools = req.get("tools", [])
            names = [t["function"]["name"] for t in tools]
            c = counts[group]
            usage = r["usage"]
            n = usage["total_tokens"]
            assert n == usage["prompt_tokens"] + usage["completion_tokens"]
            c.update(
                inputs=usage["prompt_tokens"],
                outputs=usage["completion_tokens"],
                tokens=n,
                requests=1,
            )
            ch = r["choices"][0]
            calls = [v["function"] for v in ch["message"].get("tool_calls") or []]
            ops = [v["name"] for v in calls]
            text = (ch["message"].get("content") or "").strip()
            row = dict(
                uid=uid,
                at=path.stat().st_mtime_ns,
                actor=member,
                tokens=n,
                nin=usage["prompt_tokens"],
                ops=ops,
                summary=not tools,
                finish_visible="finish" in names,
                empty=bool(tools and not ops and not text),
                length=ch["finish_reason"] == "length",
                fragment=bool(
                    text and re.fullmatch(r"(?:</(?:parameter|function|tool_call)>\s*)+", text)
                ),
                edits=[],
            )
            by_dir[source(path.parents[3])].append(row)
            lookup[uid] = row
            if member == "OSA":
                key = names[0] if len(names) == 1 else "update"
                add("osa/" + key, sysmsg)
                s = json.loads(msgs[1]["content"])
                if "correction" in s:
                    add("correction", s["correction"].get("instruction"))
                sample("osa-menu/" + key, tools)
                sample("osa-input/" + key, list(s))
                if "angles" in s:
                    sample("angle-output", {v: s[v] for v in ("angles", "outputs")})
                row.update(
                    recent={e["id"]: e["member"] for e in s.get("recent", [])},
                    org=s.get("organization"),
                    menu_ids=next(
                        (
                            t["function"]["parameters"]["properties"]
                            .get("focus_events", {})
                            .get("items", {})
                            .get("enum", [])
                            for t in tools
                            if t["function"]["name"] == "SET_SCHEDULE"
                        ),
                        [],
                    ),
                    arg={},
                )
                for f in calls:
                    if f["name"] == "SET_SCHEDULE":
                        try:
                            row["arg"] = json.loads(f["arguments"])
                        except ValueError:
                            pass
                continue
            if not tools:
                h, mid, t = sysmsg.partition("<EVENT>")
                assert mid and "</EVENT>" in t
                add("summary", h + "{{EVENTS}}" + t.rsplit("</EVENT>", 1)[-1])
                continue
            add("system", sysmsg)
            role = "native"
            for f in calls:
                if f["name"] not in ("terminal", "file_editor"):
                    continue
                try:
                    args = json.loads(f["arguments"])
                except ValueError:
                    continue
                cmd = str(args.get("command", "")).strip()
                if f["name"] == "file_editor" and cmd != "view":
                    row["edits"].append(str(args.get("path", "")).removeprefix("/testbed/"))
                if f["name"] != "terminal":
                    continue
                if cmd == "pkill -9 -f python":
                    row["broad_kill"] = True
            if group in ("S0", "P2"):
                assert set(names) == {"terminal", "file_editor", "finish", "task_tracker", "think"}
                assert not any(
                    flat(t.get("content") or []).startswith("CURRENT ORGANIZATION\n")
                    for t in msgs
                    if t["role"] == "user"
                )
                sample("native-tools", tools)
            else:
                s = check_surface(req)
                ctx = s["coordination"]
                cap = s["capabilities"]
                if "reply_to" in ctx.get("convention", "") and not cap["replies"]:
                    c["convention_without_reply"] += 1
                if (
                    group == "M0"
                    and task == "django__django-13410"
                    and arm == "M0_356"
                    and len(msgs) == 4
                    and ctx["phase"] == "independent"
                ):
                    sample("opening-user-" + member, [flat(msg["content"]) for msg in msgs[-2:]])
                role = s["package"]["role"] + ("/owner" if member == s["integrator"] else "/peer")
                _, common, _, guide = flat(msgs[-1]["content"]).split("\n", 3)
                add("common", common)
                add("guide/" + role, guide)
                add("next", s["next_action"])
                for k in ("convention", "reporting", "interpretation"):
                    add(k, ctx.get(k))
                add("note", ctx.get("export_state", {}).get("note"))
                add("question", s.get("independent_question", {}).get("question"))
                phase = ctx.get("delivery_phase", "peer")
                sample("fields/" + ctx["phase"], dict(state=list(s), coordination=list(ctx)))
                local = flat(msgs[-2].get("content") or [])
                if local.startswith("LOCAL WORKSPACE\n"):
                    workspace = json.loads(local.split("\n", 1)[1])
                    for k in ("patch_note", "verification_guide", "runner_note"):
                        add(k, workspace.get(k))
                selected = ctx.get("selected_events", [])
                row.update(
                    selected=[e["id"] for e in selected],
                    phase=phase,
                    replies=bool(cap["replies"]),
                    attachments=bool(cap["apply_artifact"]),
                )
                for tool in tools:
                    fn = tool["function"]
                    add("tool/" + fn["name"], fn["description"])
                    sample(
                        "schema/"
                        + fn["name"]
                        + ("-reply" if fn["name"] == "share" and cap["replies"] else ""),
                        fn["parameters"],
                    )
            for msg in msgs:
                if msg["role"] != "user":
                    continue
                v = flat(msg.get("content") or [])
                if v.startswith(
                    (
                        "A finish was requested.",
                        "Review outstanding handoffs",
                        "Your prior finish coincided",
                        "Your text did not submit.",
                        "Your last response did not include",
                    )
                ):
                    add("reminder", v.split("[Finding ")[0].splitlines()[0])
            c["worker"] += 1
    save(
        "prompts.json",
        dict(
            catalog={
                k: [dict(text=v, **z) for v, z in items.items()] for k, items in catalog.items()
            },
            examples=examples,
            counts=counts,
        ),
    )
    return {k: sorted(rows, key=lambda x: x["at"]) for k, rows in by_dir.items()}


def records(x, d, bank):
    def at(p):
        return bank.get(str(p.relative_to(ROOT)), [])

    dirs = [d / f"search-{j}" for j in [0, 1]] if x["group"] == "P2" else [d]
    chosen = dirs[x.get("chosen", 0)]
    selected = at(chosen)
    all_calls = [c for p in dirs for c in at(p)]
    start = []
    if x["group"] == "M0":
        opening = d.parents[2] / "opening" / str(x["seed"]) / x["task"]
        start = at(
            (BASE if opening.is_symlink() else d.parents[2])
            / "opening"
            / str(x["seed"])
            / x["task"]
        )
        all_calls += start
    assert sum(a["tokens"] for a in all_calls) == x["tokens"], (x["task"], x["arm"])
    terminal = load(chosen / "terminal.json")
    known = x["closed"]
    target = d.parents[2] / "scores" / x["arm"] / x["task"]
    raw = load(d / "prediction.json").get("model_patch", "").encode("utf-8", "surrogateescape")
    verified = "missing"
    failures = {}
    if known:
        assert sha256(raw).hexdigest() == terminal["digest"]
        assert terminal["finished"] == x["delivery"]
        assert load(target / "score.json")["resolved"] == x["code"]
        if raw.strip():
            (rep,) = target.rglob("report.json")
            report = load(rep)[x["task"]]
            assert (
                report["resolved"] == x["code"]
                and report["patch_successfully_applied"]
                and not report.get("infra_failure")
            )
            assert raw == (rep.parent / "patch.diff").read_bytes()
            if x["code"]:
                assert (
                    MARKER
                    in (rep.parent / "test_output.txt").read_text(errors="replace").splitlines()
                )
            failures = {k: len(v["failure"]) for k, v in report["tests_status"].items()}
            verified = "official"
        else:
            assert x["code"] is False and load(target / "score.json")["reason"] == "empty_candidate"
            verified = "empty"
    g = x["group"]
    worker = [v for v in selected if v["actor"] != "OSA"]
    if g == "M0":
        seq = load(d / "timeline.json")
        owner = next(q["graph"]["integrator"] for q in seq if q["event_type"] == "opening")
        worker = [v for v in worker if v["actor"] == owner]
    budget = 2500000 if g == "P2" else 5000000
    last = worker[-1]
    changed = re.findall("^diff --git a/(.+?) b/", raw.decode("utf-8", "replace"), re.M)
    edits = [
        i for i, a in enumerate(worker) if any(s in changed and production(s) for s in a["edits"])
    ]
    last_edit = edits[-1] if edits else None
    return dict(
        task=x["task"],
        group=g,
        seed=x["seed"],
        run=x["revision"],
        recovered=x["recovered"],
        code=x["code"],
        delivery=x["delivery"],
        success=x["success"],
        grade=verified,
        unresolved_target=failures.get("FAIL_TO_PASS"),
        regression=failures.get("PASS_TO_PASS"),
        last_source_editor=last_edit + 1 if last_edit is not None else None,
        after_editor=sum(a["tokens"] for a in worker[last_edit + 1 :])
        if last_edit is not None
        else None,
        broad_kill_request="|".join(v["uid"] for v in all_calls if v.get("broad_kill")),
        terminal=x["terminal"],
        explicit=terminal.get("explicit_finish"),
        selected=x.get("chosen") if g == "P2" else None,
        inputs=sum(a["nin"] for a in all_calls),
        outputs=sum(a["tokens"] - a["nin"] for a in all_calls),
        tokens=x["tokens"],
        opening=sum(a["tokens"] for a in start),
        osa=sum(a["tokens"] for a in all_calls if a["actor"] == "OSA"),
        requests=len(all_calls),
        summary_tokens=sum(a["tokens"] for a in all_calls if a["summary"]),
        rounds=sum(not a["summary"] for a in worker),
        finish_visible=sum(a["finish_visible"] for a in worker),
        finish_calls=sum(a["ops"].count("finish") for a in worker),
        empty_replies=sum(a["empty"] for a in worker),
        tail_fragment=last["fragment"],
        last_response=last["uid"],
        last_input=last["nin"],
        last_type="summary"
        if last["summary"]
        else "+".join(last["ops"]) or "text"
        if not last["empty"]
        else "empty",
        left=budget - terminal["tokens"] if known else None,
        seconds=round(x["seconds"], 2) if known else None,
        changed_paths="|".join(changed),
        patch_sha256=terminal.get("digest"),
    )


def team(x, bank, overview):
    d = folder(x)
    seq = load(d / "timeline.json")
    opening = next(e for e in seq if e["event_type"] == "opening")
    lead = opening["graph"]["integrator"]
    start = next(e["event_id"] for e in seq if e["event_type"] == "resume")
    post = seq[start:]
    workers = bank[str(d.relative_to(ROOT))]
    uid = {r["uid"]: r for r in workers}
    active = [(i, e) for i, e in enumerate(post) if e["event_type"] == "review"]
    rows = []
    decisions = []
    c = Counter()
    for j, (i, w) in enumerate(active):
        section = post[i + 1 : active[j + 1][0] if j + 1 < len(active) else None]
        calls = [q for q in section if q["event_type"] == "assessment"]
        for q in calls:
            t = uid[q["request"]]
            arg = t["arg"]
            rcpt = arg.get("next_member", lead) if isinstance(arg, dict) else lead
            focus = arg.get("focus_events", []) if isinstance(arg, dict) else []
            denied = []
            if q.get("reason", "").startswith("for "):
                peers = {rcpt}
                for u, v in edges(t["org"]):
                    if rcpt in (u, v):
                        peers.update((u, v))
                for fid in focus:
                    actor = t["recent"].get(fid)
                    if actor not in peers:
                        denied.append(actor)
            decisions.append(
                dict(
                    task=x["task"],
                    seed=x["seed"],
                    review=w["event_id"],
                    event=q["event_id"],
                    id=q["request"],
                    attempt=q["attempt"],
                    ops="+".join(t["ops"]),
                    status=q["status"],
                    tokens=q["tokens"],
                    cause=error(q["reason"]) if "reason" in q else "",
                    reason=q.get("reason", "")[:320],
                    schedule=str(arg)[:280],
                    visible_issue="|".join(map(str, denied)),
                    all_ids_on_menu=bool(denied and set(focus) <= set(t["menu_ids"])),
                )
            )
        good = calls and calls[-1]["status"] == "accepted"
        dec = calls[-1].get("decision", {}) if good else {}
        label = dec.get("action", "invalid")
        c[label] += 1
        if good and len(calls) > 1:
            c["corrected"] += 1
        if good and len(calls) == 1:
            c["direct"] += 1
        evs = dec.get("focus_events", [])
        order = dec.get("order", [])
        target = order[0] if order else lead
        org = dec.get("plan", {})
        snap = next(
            (q for q in section if q["event_type"] == "context_presented" and q["actor"] == target),
            {},
        )
        batch = next((q for q in section if q["event_type"] == "scheduler_batch"), {})
        move = next(
            (q for q in section if q["event_type"] == "action" and q["actor"] == target), {}
        )
        reached = False
        solo = False
        change = label == "SET_SCHEDULE"
        team_size = len(org.get("team", []))
        if change:
            assert any(
                e["event_type"] == "graph_commit" and e["decision_id"] == dec["decision_id"]
                for e in section
            )
            solo = team_size == 1
            if evs:
                reached = bool(snap and set(evs) <= set(snap["focus"]))
                if snap:
                    assert snap["focus"] == uid[snap["request"]]["selected"]
                c["highlight"] += 1
                c["shown"] += int(reached)
            c["only_one"] += int(solo)
            c["priority"] += bool(order)
            c["first"] += int(bool(order) and batch.get("started_members") == order)
            c["to_owner"] += int(target == lead)
            c["active"] += int(
                any(e["event_type"] == "transition" and e["status"] == "ACTIVE" for e in section)
            )
        refs = [seq[f - 1] for f in evs]
        categories = [f"{f['actor']}/{f['event_type']}/{f['status']}" for f in refs]
        rows.append(
            dict(
                task=x["task"],
                seed=x["seed"],
                review=w["event_id"],
                gaps="|".join(w["gaps"]),
                remaining=w["remaining"],
                result=label,
                attempts=len(calls),
                abstain=dec.get("missing", ""),
                priority="".join(order),
                recipient=target if change else "",
                active_members=team_size if change else "",
                focus="|".join(map(str, evs)),
                events="|".join(categories),
                shown=snap.get("event_id") if evs and reached else "",
                batch="".join(batch.get("started_members", [])) if change else "",
                action_event=move.get("event_id", "") if change else "",
                tools="+".join(move.get("tools", [])) if change else "",
            )
        )
    first = [e for e in seq[:start] if e["event_type"] == "assessment"]
    terminal = load(d / "terminal.json")
    org = load(d / "organization.json")
    reg = org.get("registry", {})
    keep = []
    for fid, rec in reg.get("receipts", {}).items():
        item = reg["items"][rec["artifact"]]
        if (
            rec["integrated"]
            and rec["files_in_export"]
            and any(production(f) for f in item["files"])
        ):
            keep.append(
                dict(
                    id=fid,
                    author=rec["author"],
                    consumer=rec["recipient"],
                    integrated=rec["integrated"],
                    paths=list(item["files"]),
                    exact_pass=[
                        e["event_id"]
                        for e in post
                        if e["event_type"] == "check_result"
                        and e["event_id"] > rec["integrated"]
                        and e["actor"] == lead
                        and e["project_version"] == terminal["tree"]
                        and e["status"] == "passed"
                        and e.get("tests", 0)
                    ],
                )
            )
    owner_windows = [
        v
        for v in workers
        if v["actor"] == lead and v.get("phase") in ("owner_review", "last_opportunity")
    ]
    c.update(
        windows=len(rows),
        calls=len(decisions),
        rejected=sum(y["status"] == "invalid" for y in decisions),
        owner_windows=len(owner_windows),
        risky_windows=sum(bool(v["replies"] or v["attachments"]) for v in owner_windows),
        window_finish=sum("finish" in v["ops"] for v in owner_windows),
    )
    return (
        dict(
            task=x["task"],
            seed=x["seed"],
            graph=opening["graph"],
            opening=opening["status"],
            opening_calls=len(first),
            opening_errors=[e["reason"] for e in first if e["status"] == "invalid"],
            stats=c,
            retained_source=keep,
            exits=[
                (e["actor"], e["event_id"], e["status"])
                for e in post
                if e["event_type"] == "session_end"
            ],
            owner_end=[
                (e["event_id"], e.get("explicit"))
                for e in post
                if e["event_type"] == "delivery_state" and e["status"] == "FINISH_REQUESTED"
            ],
            closeout=overview["terminal"],
            code=x["code"],
            correct=x["success"],
            recovered=x["recovered"],
            empty=x.get("empty"),
            revision=x["revision"],
            initial_order=plan["id_orders"][x["task"]],
            team_actions=dict(
                Counter(e["actor"] for e in post if e["event_type"] == "action" and e["requests"])
            ),
        ),
        rows,
        decisions,
    )


def combined(bank):
    rows = [records(x, folder(x), bank) for x in metrics["rows"]]
    table("cells.csv", rows)
    roster = []
    reviews = []
    calls = []
    for r, x in zip(rows, metrics["rows"]):
        if x["group"] != "M0":
            continue
        b, v, d = team(x, bank, r)
        roster.append(b)
        reviews += v
        calls += d
    save("teams.json", roster)
    table("reviews.csv", reviews)
    table("calls.csv", calls)
    supplemental = []
    for x in metrics["rows"]:
        if x["group"] != "P2":
            continue
        d = folder(x)
        s = load(d / "selection.json")
        for j, z in enumerate(s["searches"]):
            p = d / f"search-{j}"
            t = load(p / "terminal.json")
            assert t["finished"] == z["finished"] and t["tokens"] == z["logical"]
            supplemental.append(
                dict(
                    task=x["task"],
                    seed=x["seed"],
                    search=j,
                    chosen=j == s["chosen"],
                    **{k: z[k] for k in ("logical", "nonempty", "finished")},
                    termination=t["termination"],
                    explicit=t["explicit_finish"],
                )
            )
    table("searches.csv", supplemental)
    assert sum(x["tokens"] for x in rows) == metrics["logical_tokens"]
    assert (
        sum(c["tokens"] for v in bank.values() for c in v)
        == metrics["physical_tokens_with_retries"]
    )
    totals = {}
    for k in GROUPS:
        subset = [x for x in rows if x["group"] == k and x["code"] is not None]
        stats = {
            f: sum(x[f] for x in subset)
            for f in (
                "requests",
                "inputs",
                "outputs",
                "tokens",
                "summary_tokens",
                "seconds",
                "osa",
                "delivery",
                "success",
                "code",
            )
        }
        stats.update(n=len(subset), stop=dict(Counter(x["terminal"] for x in subset)))
        totals[k] = stats
    save(
        "totals.json",
        dict(
            groups=totals,
            paired=metrics["paired"],
            total=metrics["physical_tokens_with_retries"],
            aborted=metrics["aborted_branch_tokens"],
        ),
    )


TRADE = {
    "implement": "实现",
    "diagnose": "诊断",
    "analyst": "反例分析",
    "verify": "验证",
    "integrate": "集成",
}
ANGLE = {
    "behavior": "预期行为",
    "cause": "成因",
    "entry": "用户入口",
    "alternative": "竞争解释",
    "boundary": "边界",
    "regression": "回归",
    "integrated": "合并结果",
}
RISK = {
    "output": "暂未见成果",
    "verification": "未指定验证人",
    "outside_export": "成果尚在交付区外",
    "candidate_failure": "候选检查失败",
    "pending": "消息待呈现",
    "implementation_missing": "缺实现角色",
    "waiting": "等待依赖",
    "same_tree": "工作区同版",
}
ACTION = {
    "terminal": "终端",
    "file_editor": "编辑器",
    "public_test": "公开测试",
    "apply_artifact": "应用补丁",
    "finish": "请求结束",
    "think": "思考",
    "share": "分享",
}
WHY = {"evidence": "证据不足", "validation": "需验证", "coverage": "覆盖待查", "product": "等产物"}
TYPE = {
    "artifact_checkpoint": "产物",
    "check_result": "检查",
    "produced": "产出",
    "presented": "呈现",
    "send": "发送",
    "adopted": "采用",
    "attachment_presented": "附件呈现",
    "reported_reply": "回信",
}
FLAG = {
    "unconfirmed_probe": "待确认探测",
    "possible_error": "疑似异常",
    "passed": "通过",
    "failed": "失败",
    "not_run": "未跑",
    "unconfirmed": "待确认",
    "no_cases": "零用例",
    "invalid_target": "目标无效",
    "timeout": "超时",
    "integrated": "合入",
    "applied": "应用",
    "created": "创建",
}


def mark(x):
    if not x:
        return "未设"
    if x["code"] == "":
        return "中断"
    return {
        ("True", "True"): "正确交付",
        ("True", "False"): "正确未交",
        ("False", "True"): "错且已交",
        ("False", "False"): "错且未交",
    }[x["code"], x["delivery"]]


def render():
    def readtab(n):
        with (OUT / n).open() as f:
            return list(csv.DictReader(f))

    cells = readtab("cells.csv")
    index = {(x["task"], int(x["seed"]), x["group"]): x for x in cells}
    teams = load(OUT / "teams.json")
    reviews = readtab("reviews.csv")
    prompts = load(OUT / "prompts.json")
    c = prompts["catalog"]
    samples = prompts["examples"]
    text = []

    def line(s=""):
        text.append(s)

    def block(s, typ="text"):
        line("\n````" + typ + "\n" + s + "\n````\n")

    def fold(title):
        line(f"\n<details>\n<summary>{title}</summary>\n")

    def end():
        line("\n</details>\n")

    line("## 八、逐题对照和 OSA 实际执行记录")
    line("\n每行是一道独立题。每格先列种子 356，再列 357。所有组别均保留原始失败。\n")
    line("| 任务 | S0 原生 | M0 协作 | P2 独立搜索 |")
    line("|---|---|---|---|")
    for iid in plan["tasks"]:
        line(
            "| "
            + short(iid)
            + " | "
            + " | ".join(
                " ／ ".join(mark(index.get((iid, s, g))) for s in plan["seeds"])
                if (iid, 356, g) in index
                else "未设"
                for g in GROUPS
            )
            + " |"
        )
    line('\n<a id="teams"></a>\n\n### 8.1　每个团队怎样开局，谁在中途获得优先行动\n')
    line(
        "开局列给出成员、职责和关注点，★ 是唯一交付人。优先顺序从左到右，每个字母代表一次实际获得的优先行动。连续两次选择同一人，中间仍可能有常规并行行动。第四列按“调度／维持／暂缓／无效”列出次数。\n"
    )
    line("| 任务／种子 | 生效的初始分工 | 优先顺序 | 四类次数 | 结果 |")
    line("|---|---|---|---:|---|")

    def key(x):
        return x["task"], int(x["seed"])

    teams.sort(key=key)
    for t in teams:
        members = t["graph"]["team"]
        lead = t["graph"]["integrator"]
        roles = "；".join(
            p["member"]
            + ("★" if p["member"] == lead else "")
            + TRADE[p["role"]]
            + "·"
            + ANGLE[p["angle"]]
            for p in members
        )
        moves = " → ".join(r["priority"] for r in reviews if key(r) == key(t) and r["priority"])
        score = "／".join(
            str(t["stats"].get(k, 0)) for k in ("SET_SCHEDULE", "KEEP", "ABSTAIN", "invalid")
        )
        idx = index[(*key(t), "M0")]
        line(
            f"| {name(t)} | {roles} | {moves} | {score} | {mark(idx)}{'（恢复）' if t['recovered'] else ''} |"
        )
    line("\n### 8.2　逐回合交接路线与每次判断\n")
    line(
        "展开任一回合可查看职责去向、所有评估、临时调度的对象和下一次实际操作。开局的“联系人”是主动设置的联络关系，成果去向和前置依赖也能提供发送路径。硬依赖要求先取得产物，软依赖允许并行。空范围按全题处理。“缺实现角色”是当时的观察信号，不代表仍然一定需要编码。无工具动作时按日志注明。\n"
    )
    line(
        "事件号只在各自回合内有效。原始日志在本地 runs 下，记录不外发成员私有历史。风险是决策前提供给 OSA 的线索，不能解释为模型亲自给出的理由。\n"
    )
    for t in teams:
        idx = index[(*key(t), "M0")]
        rr = [r for r in reviews if key(r) == key(t)]
        assert len(rr) == t["stats"]["windows"]
        g = t["graph"]
        fold(f"{name(t)}　{mark(idx)}　交付人 {g['integrator']}　{len(rr)} 次评估")
        line(
            f"名单展示顺序为 {t['initial_order']}，开局调用 {t['opening_calls']} 次。"
            + ("自主分工生效。" if t["opening"] == "built" else "连线连续截断，回退到固定双人。")
            + ("此位置为单独恢复。" if t["recovered"] else "")
        )
        if t["opening_errors"]:
            line("\n开局被拒记录为 " + "、".join("`" + z + "`" for z in t["opening_errors"]) + "。")
        line(
            "\n| 成员 | 角色与关注点 | 范围 | 主交接对象 | 联系人 | 上游需要 | 明确验证项 | 有请求的行动步 |"
        )
        line("|---|---|---|---|---|---|---|---:|")
        for p in g["team"]:
            m = p["member"]
            need = "、".join(
                z["producer"]
                + ("补丁" if z["kind"] == "patch" else "报告")
                + ("（硬）" if z["wait"] == "hard" else "（软）")
                for z in p["needs"]
            )
            line(
                "| "
                + " | ".join(
                    [
                        m + ("★" if m == g["integrator"] else ""),
                        TRADE[p["role"]] + "·" + ANGLE[p["angle"]],
                        ",".join(p["scope"]) or "全题",
                        p["deliver_to"] if p["deliver_to"] != m else "本人交付",
                        ",".join(p["contacts"]) or "无",
                        need or "无",
                        ANGLE.get(p["check"], "未指定"),
                        str(t["team_actions"].get(m, 0)),
                    ]
                )
                + " |"
            )
        line(
            "\n| 评估事件 | 当时剩余万 token | 公开风险 | 决定 | 指定重点（事件号及来源） | 优先成员首个动作 |"
        )
        line("|---:|---:|---|---|---|---|")
        for z in rr:
            risk = []
            for k in z["gaps"].split("|"):
                if k:
                    fields = k.split("/")
                    risk.append(
                        RISK.get(fields[0], fields[0])
                        + (" " + "/".join(fields[1:]) if len(fields) > 1 else "")
                    )
            move = {
                "KEEP": "维持",
                "ABSTAIN": "暂缓·" + WHY.get(z["abstain"], z["abstain"]),
                "invalid": "未形成有效决定",
                "SET_SCHEDULE": z["priority"] + " 先行",
            }[z["result"]]
            if z["active_members"] == "1":
                move += "（仅一人）"
            if int(z["attempts"]) > 1 and z["result"] != "invalid":
                move += "（纠正后）"
            focus = []
            if z["focus"]:
                for i, info in zip(z["focus"].split("|"), z["events"].split("|")):
                    a, k, s = info.split("/", 2)
                    focus.append(f"{i} {a}" + TYPE[k] + FLAG.get(s, ""))
            act = "+".join(ACTION.get(f, f) for f in z["tools"].split("+")) or (
                "无工具" if z["priority"] else "—"
            )
            if z["action_event"]:
                act += " #" + z["action_event"]
            line(
                f"| {z['review']} | {int(z['remaining']) / 1e4:.1f} | {'、'.join(risk) or '无登记缺口'} | {move} | {'、'.join(focus) or '—'} | {act} |"
            )
        exits = "、".join(f"{m}（#{i}）" for m, i, _ in t["exits"]) or "无"
        ends = "、".join(f"#{i} " + ("显式" if v else "文本") for i, v in t["owner_end"]) or "无"
        line(
            f"\n成员会话退出记录为{exits}。交付人结束请求为{ends}。收尾窗口实际呈现 {t['stats']['owner_windows']} 次。"
        )
        if t["retained_source"]:
            for s in t["retained_source"]:
                line(
                    f"\n{s['author']} 的 {s['id']} 在 #{s['integrated']} 合入 {s['consumer']}，源码按文件身份保留到导出。"
                    + (
                        "交付人随后在同版检查通过，见 " + str(s["exact_pass"]) + "。"
                        if s["exact_pass"]
                        else "未找到其后交付人同版通过的检查记录。"
                    )
                )
        line(
            f"\n轨迹位于 `runs/local-{idx['run']}/generation/{idx['group']}_{idx['seed']}/{idx['task']}/timeline.json`。"
        )
        end()
    line("## 九、复核索引\n")
    line(
        "[计量总账](../../artifacts/local-v356-review/totals.json) · [64 个位置及最终补丁摘要](../../artifacts/local-v356-review/cells.csv) · [P2 搜索与选稿](../../artifacts/local-v356-review/searches.csv) · [组织图与交接](../../artifacts/local-v356-review/teams.json) · [评估及执行](../../artifacts/local-v356-review/reviews.csv) · [决策请求与拒绝原因](../../artifacts/local-v356-review/calls.csv) · [提取脚本](../../tools/coding_comparison/review_v356.py)\n"
    )
    line(
        "回合以题号、种子和组别唯一定位。七条恢复位置只用新分支计成绩，原中断单独计成本。开局从原始目录回读一次。工具参数和引导以实际模型请求为准，成员执行以动作日志为准，成绩由导出文件与评分日志关联。相同文件身份可以确认保留，无法证明贡献不可替代。缺少预先登记的可执行跨成员依赖检查，本轮不报 ADPR 和 DRS。\n"
    )
    line('<a id="prompts"></a>\n\n## 附录　实际送入各 Agent 的提示词\n')
    line(
        "以下按实际请求提取固定英文原文。未把源码中存在但从未送入模型的旧版长提示算进本轮。系统提示、角色说明、收尾、纠错和摘要模板按完全相同文本去重；每题 issue、事件正文、工具历史、成员编号和候选参数动态填充。每个固定片段的样例路径、分组出现次数与参数样例见[提示词索引](../../artifacts/local-v356-review/prompts.json)。为避免复制历史对话，动态材料仅列输入字段及界面样例。\n"
    )

    def parts(keys):
        seen = set()
        for k in keys:
            for r in c[k]:
                if r["text"] not in seen:
                    block(r["text"])
                    seen.add(r["text"])

    def example(k):
        block(dump(samples[k]["value"]), "json")

    line("### A　单人、独立双人和团队成员共用的 OpenHands 系统提示\n")
    line(
        "S0 和 P2 直接使用下列原生系统提示，后接完整原题。P2 不增加角色提示或相互可见信息。团队成员另接 D 节的动态工作说明。"
    )
    fold("展开 OpenHands 原生系统提示全文")
    parts(["system"])
    end()
    fold("展开原生五个工具的说明和参数")
    example("native-tools")
    end()
    line("### B　OSA 开局选人和建立联系\n")
    for k, title in [
        ("SELECT_TEAM", "第一步，选人、定角色、指定交付人"),
        ("CONNECT_TEAM", "第二步，填范围、联系人、依赖和验证要求"),
    ]:
        line("**" + title + "**")
        parts(["osa/" + k])
        fold("对应输入字段与工具参数实例")
        example("osa-input/" + k)
        example("osa-menu/" + k)
        end()
    line("### C　OSA 中途评估及纠错\n")
    line("当近期事件列表为空时，只能指定下一个行动成员。下列两版指令均来自实际请求。")
    parts(["osa/update", "correction"])
    fold("展开中途评估输入字段、角色产物、问题视角及操作参数示例")
    for k in ["osa-input/update", "angle-output", "osa-menu/update"]:
        example(k)
    end()
    line("### D　团队成员的职责、协作和交付\n")
    line(
        "同一模型按照当前职责收到不同说明。角色名与最终交付权分别判定。每次请求的组织信息按“CURRENT ORGANIZATION、共同说明、当时的状态、职责或收尾指引”排列。"
    )
    fold("展开共同指令、角色问题和动态输入字段")
    parts(["common", "question"])
    for k in ["fields/independent", "fields/collaboration", "fields/solo"]:
        example(k)
    end()
    fold("实际成员请求样例 · Django-13410／356 首轮，省略前面已经列出的系统提示与公共题面")
    for member in "ABCD":
        row = samples["opening-user-" + member]
        line("**成员 " + member + "**")
        for part in row["value"]:
            block(part)
    end()
    for k in TRADE:
        for kind in ("owner", "peer"):
            key = f"guide/{k}/{kind}"
            if key in c:
                fold(
                    TRADE[k]
                    + "成员 · "
                    + ("负责最终交付" if kind == "owner" else "伙伴")
                    + "，含运行中实际出现的变体"
                )
                parts([key])
                end()
    fold("展开下一步操作、验证、报告、补丁、剩余预算和结束纠错原文")
    parts(
        [
            "next",
            "convention",
            "interpretation",
            "reporting",
            "verification_guide",
            "patch_note",
            "note",
            "reminder",
        ]
    )
    end()
    for k in [
        "terminal",
        "file_editor",
        "task_tracker",
        "think",
        "public_test",
        "apply_artifact",
        "share",
        "finish",
    ]:
        fold("团队工具 " + k + " 的实际说明及参数示例")
        parts(["tool/" + k])
        example("schema/" + k)
        if k == "share":
            example("schema/share-reply")
        end()
    line("### E　历史摘要调用\n")
    line("三组共用。模板中的 {{EVENTS}} 代替本次待压缩的事件，实际请求以 user 消息发送。")
    parts(["summary"])
    marker = "<!-- generated-v356 -->"
    prefix = DOC.read_text().split(marker)[0]
    DOC.write_text(prefix + marker + "\n\n" + "\n".join(text).rstrip() + "\n")


if __name__ == "__main__":
    if "--render-only" not in sys.argv:
        OUT.mkdir(exist_ok=True)
        combined(extract())
    render()
