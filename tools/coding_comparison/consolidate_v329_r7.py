"""Read existing results only. Keep failed starts, independent attempts and grade corrections separate."""

from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
OUT = ART / "local-v333r5" / "consolidated"
RUN = ROOT / "runs"
VERSIONS = [
    "v330",
    "v330r1",
    "v330r2",
    "v331",
    "v333",
    "v333r1",
    "v333r2",
    "v333r3",
    "v333r4",
    "v333r5",
]
EDITS = {"create_file", "write_file", "replace_file", "delete_file", "rename_file"}


def read(p, default=None):
    return json.loads(p.read_bytes()) if p.is_file() else default


def gen(v):
    p = RUN / ("local-" + v) / "generation"
    return p / {"v330r1": "osa-local-v330", "v333r2": "osa-local-v333r1"}.get(v, "")


def save_rows(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def usage(calls):
    return dict(
        calls=len(calls),
        inputs=sum(c["input_tokens"] for c in calls),
        outputs=sum(c["output_tokens"] for c in calls),
        new_tokens=sum(c["total_tokens"] for c in calls),
    )


def outcome(v, arm, d, corrections, retries):
    status = read(d / "generation-status.json", {})
    endpoints = read(d / "endpoints.json", {})
    code = endpoints.get("code", {})
    delivery = endpoints.get("delivery", {})
    calls = read(d / "local-calls.json", [])
    physical = usage(calls)
    state = status.get("status", "running")
    if v == "v333r4" and state == "technical_unknown":
        state = "user_stopped"
    if (v == "v330" and (arm, d.name) in retries) or v in ["v333", "v333r1"]:
        assert state == "technical_unknown"
        state = "superseded"
    if state == "closed" and not endpoints:
        state = "awaiting_grade"
    include = state == "closed"
    series = "v330" if v == "v330r1" else v
    opening = read(d / "opening.json", {}) or {}
    start = status.get("opening_tokens", opening.get("tokens", 0))
    total = physical["new_tokens"] + start
    assert (
        total == status.get("logical_tokens", total)
        and physical["inputs"] + physical["outputs"] == physical["new_tokens"]
    ), d
    if arm in ["I", "D"] and include:
        ref = gen("v330" if series == "v330" else "v330r2") / "openings/Q" / d.name / "seed.json"
        if v == "v330r1":
            assert (arm, d.name) in retries and all(
                opening[key] == read(ref)[key] for key in ("tokens", "selection", "input_hash")
            ), d
        else:
            assert opening == read(ref), d
    corrected = code.get("resolved")
    reviewed = corrections.get((v, arm, d.name))
    if reviewed:
        assert code["patch"] == reviewed["patch"] and corrected == reviewed["old"]
        corrected = reviewed["protected"]
    native = v == "v330r2" and arm == "S"
    signed = (status["termination"] == "terminal_DELIVERED") if include and not native else None
    ep = d / "episode"
    row = dict(
        series=series,
        attempt=v,
        arm=arm,
        task=d.name,
        state=state,
        include=include,
        termination=status.get("termination"),
        raw_pass=code.get("resolved"),
        reviewed=bool(reviewed),
        code_pass=corrected,
        signed=signed,
        correct_delivery=delivery.get("resolved"),
        empty=code.get("empty"),
        patch=code.get("patch"),
        team_tokens=total,
        opening_tokens=start,
        **physical,
        workers=sum(c["role"] == "worker" for c in calls),
        worker_input=sum(c["input_tokens"] for c in calls if c["role"] == "worker"),
        osa_tokens=sum(c["total_tokens"] for c in calls if c["role"] == "osa"),
        members_at_start=len(opening.get("graph", {}).get("members", []))
        if arm in ["I", "D"]
        else (1 if arm == "S" else 2),
        opening_status=opening.get("status"),
        route=str(d.relative_to(ROOT)),
    )
    if not include or arm != "D":
        return row, None
    events = read(ep / "boundary.json")["outcomes"]
    decisions = read(ep / "result.json")["decisions"]
    actions = Counter()
    failures = []
    edits = []
    warnings = Counter()
    for n, event in enumerate(events, 1):
        a = event.get("decision") or {}
        name = a.get("action")
        args = a.get("arguments") or {}
        r = event.get("response") or {}
        value = r.get("result") or {}
        err = (r.get("error") or {}).get("rejection") or {}
        if r.get("ok") is False:
            warnings[err.get("code") or (r.get("error") or {}).get("code") or "unknown"] += 1
        if event.get("status") == "model_format_feedback":
            actions["format"] += 1
        if name == "run_patch_review_tests":
            actions["independent_requested"] += 1
        if not r.get("ok"):
            continue
        actions[name] += 1
        if (
            name in EDITS
            and args.get("path", "").startswith(
                ("django/", "sklearn/", "sphinx/", "sympy/", "xarray/")
            )
            and not (set(Path(args["path"]).parts[:-1]) & {"test", "tests"})
            and not Path(args["path"]).name.startswith("test_")
        ):
            edits.append(n)
        if name in ("run_tests", "run_patch_review_tests"):
            if value.get("executed"):
                actions["executed"] += 1
                if (value.get("counts", {}).get("tests_run") or 0) > 0:
                    actions["counted"] += 1
                    if name == "run_patch_review_tests":
                        actions["independent_counted"] += 1
                    if not value.get("passed"):
                        failures.append(n)
    obs = Counter(
        o["dimension"] for x in decisions for o in x.get("completed") or [] if o.get("dimension")
    )
    trace = dict(
        series=series,
        task=d.name,
        decisions=len(decisions),
        changes=sum(x["status"] == "CHANGE" for x in decisions),
        **{"D" + str(i): obs["D" + str(i)] for i in range(8)},
        role_or_turn_only=sum(
            x["status"] == "CHANGE"
            and bool(x.get("completed"))
            and all(y.get("dimension") in {"D1", "D7"} for y in x["completed"])
            for x in decisions
        ),
        patch_checks_requested=actions["independent_requested"],
        patch_checks_accepted=actions["run_patch_review_tests"],
        patch_checks_nonzero=actions["independent_counted"],
        rejected=sum(warnings.values()),
        format=actions["format"],
        public_executed=actions["executed"],
        nonzero=actions["counted"],
        first_product=edits[0] if edits else None,
        first_failure=failures[0] if failures else None,
        later_product=next((n for n in edits if failures and n > failures[0]), None),
        published=actions["fix_patch"],
        integrated=actions["integrate_patch"],
        errors=json.dumps(warnings, sort_keys=True),
    )
    return row, trace


def prompt_samples():
    # Actual system messages, without generated reasoning or Worker private history.
    import hashlib

    text = [
        "# 模型实际收到的提示与作用边界",
        "",
        "选取 Django-11179 的首个相应请求。原生单人使用 OpenHands 内置系统提示。I、D 由 OSA 选择开局，执行者共用基础提示，每人的任务、权限和工具按状态另行注入。下列英文和 JSON 为审计材料。原文保留英文，未附模型思考内容、源码、隐藏评分材料或完整历史。",
        "",
    ]

    def add(title, f):
        w = read(f)
        msg = w["messages"][0]
        assert msg["role"] == "system"
        body = msg["content"]
        if isinstance(body, list):
            body = "\n".join(x["text"] for x in body if x["type"] == "text")
        text.extend(
            [
                "## " + title,
                "",
                f"原始请求 `{f.parent.name}`，系统正文 SHA-256 `{hashlib.sha256(body.encode()).hexdigest()}`。",
                "",
                "~~~~text",
                body,
                "~~~~",
                "",
            ]
        )
        return w

    task = "django__django-11179"

    def first(v, arm, role, member=None):
        path = gen(v) / ("Q-" + arm) / task
        c = next(
            x
            for x in read(path / "local-calls.json")
            if x["role"] == role and (not member or x["member"] == member)
        )
        return (
            path
            / "episode"
            / ("api" if role == "worker" else "osa-api")
            / c["request"]
            / "http_request.raw"
        )

    add("原生单人 S · v330r2", first("v330r2", "S", "worker"))
    opening = gen("v330r2") / "openings/Q" / task
    w = add(
        "开局 OSA · v330r2，后续动态组复用开局",
        opening
        / "requests"
        / read(opening / "local-calls.json")[0]["request"]
        / "http_request.raw",
    )
    text.append(
        "开局决策输入字段为 " + ", ".join(json.loads(w["messages"][-1]["content"])) + "。\n"
    )
    add("固定双人成员 K · v330r2", first("v330r2", "K", "worker"))
    add("中途 OSA · v330r2", first("v330r2", "D", "osa"))
    w = add("中途 OSA · v333r5（r7）", first("v333r5", "D", "osa"))
    obj = json.loads(w["messages"][-1]["content"])
    text.extend(
        [
            "这一请求还实际提供以下判断维度与返修提示。",
            "",
            "~~~~json",
            json.dumps(
                {k: obj.get(k) for k in ("mismatch_questions", "product_rule", "repair_rule")},
                ensure_ascii=False,
                indent=2,
            ),
            "~~~~",
            "",
        ]
    )
    w = add("执行成员 · v333r5（r7）", first("v333r5", "D", "worker"))
    shared = w["messages"][0]["content"]
    text.extend(
        [
            "### 本题四名成员各自首次收到的分工",
            "",
            "同一基础提示通过以下不同的分工字段落到每个人。工具名称取对应请求，不能当成所有回合均可操作的固定清单。",
            "",
        ]
    )
    for m in range(1, 5):
        f = first("v333r5", "D", "worker", f"member_{m:03}")
        w = read(f)
        assert shared == w["messages"][0]["content"]
        org = json.loads(w["messages"][-1]["content"])["organization_context"]
        text.extend(
            [
                f"**{org['member']}** · 请求 `{f.parent.name}` · 组织图版本 {org['organization_version']}。",
                "",
                "~~~~json",
                json.dumps(
                    {k: org[k] for k in ("final_signer", "assignments", "channels")},
                    indent=2,
                    ensure_ascii=False,
                ),
                "~~~~",
                "",
                "工具包括 " + ", ".join(x["function"]["name"] for x in w["tools"]) + "。",
                "",
            ]
        )
    text.extend(
        [
            "## 两个异常现场怎样呈现给模型",
            "",
            "为复核界面是否给出恰当的行动选项，下面只摘录当时真实请求中的相关字段。",
            "",
        ]
    )
    for iid, step, name in [
        ("django__django-11141", 61, "integrate_patch"),
        ("pydata__xarray-7233", 148, "submit_integration"),
        ("django__django-11211", 169, "submit_integration"),
    ]:
        p = gen("v333r5") / "Q-D" / iid
        c = [x for x in read(p / "local-calls.json") if x["role"] == "worker"][step - 1]
        w = read(p / "episode/api" / c["request"] / "http_request.raw")
        ctx = json.loads(w["messages"][-1]["content"])["decision_context"]
        fields = {k: ctx.get(k) for k in ("next_choice", "budget", "repair_advice")}
        fields["workspace"] = {
            k: ctx["workspace"].get(k) for k in ("version", "changed_count", "available")
        }
        fields["visible_tool"] = next(t for t in w["tools"] if t["function"]["name"] == name)
        text.extend(
            [
                f"### {iid} 第 {step} 步 · `{c['request']}`",
                "",
                "~~~~json",
                json.dumps(fields, indent=2, ensure_ascii=False),
                "~~~~",
                "",
            ]
        )
    (OUT / "prompts.md").write_text("\n".join(text))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    retries = {(x["arm"][2:], x["task"]) for x in read(ART / "local-v330r1/plan.json")["jobs"]}
    corrections = {
        ("v330r2", e["group"][2:], e["task"]): e
        for e in read(ART / "local-v330r2/scoreguard-r1.json")
    }
    attempts = []
    traces = []
    starts = []
    for v in VERSIONS:
        root = gen(v)
        for p in sorted((root / "openings/Q").glob("*/seed.json")):
            seed = read(p)
            u = usage(read(p.parent / "local-calls.json"))
            assert seed["tokens"] == u["new_tokens"]
            starts.append(
                dict(
                    series=v,
                    task=p.parent.name,
                    size=len(seed["graph"]["members"]),
                    state=seed["status"],
                    **u,
                )
            )
        for g in sorted(root.glob("Q-?")):
            for d in sorted(g.iterdir()):
                if (
                    not (d / "started.json").exists()
                    and not (d / "generation-status.json").exists()
                ):
                    continue
                row, trace = outcome(v, g.name[2:], d, corrections, retries)
                attempts.append(row)
                if trace:
                    traces.append(trace)
    counts = []
    panel = {}
    for v in ["v330", "v330r2", "v331", "v333r2", "v333r3", "v333r4", "v333r5"]:
        for arm in "SKID" if v in ("v330", "v330r2") else "D":
            group = [
                x
                for x in attempts
                if x["series"] == v and x["arm"] == arm and x["state"] != "superseded"
            ]
            assert len(group) == len({x["task"] for x in group}) == 8
            rows = [x for x in group if x["include"]]
            for x in group:
                mark = x["state"]
                if x["include"]:
                    mark = (
                        "unknown"
                        if x["code_pass"] is None
                        else "pass"
                        if x["code_pass"]
                        else "fail"
                    )
                    if x["signed"] is not None:
                        mark += ":signed" if x["signed"] else ":unsigned"
                    if x["empty"]:
                        mark += ":empty"
                panel.setdefault(x["task"], dict(task=x["task"]))[v + "_" + arm] = mark
            counts.append(
                dict(
                    series=v,
                    arm=arm,
                    n=len(rows),
                    raw=sum(x["raw_pass"] is True for x in rows),
                    passed=sum(x["code_pass"] is True for x in rows),
                    unknown=sum(x["code_pass"] is None for x in rows),
                    signed=sum(x["signed"] for x in rows)
                    if rows and rows[0]["signed"] is not None
                    else None,
                    correct=sum(x["correct_delivery"] is True for x in rows)
                    if rows and rows[0]["signed"] is not None
                    else None,
                    budget_stop=sum(
                        str(x["termination"]).startswith("budget_boundary") for x in rows
                    ),
                    avg_tokens=round(sum(x["team_tokens"] for x in rows) / len(rows), 2)
                    if rows
                    else None,
                    worker_calls=sum(x["workers"] for x in rows),
                    osa_tokens=sum(x["osa_tokens"] for x in rows),
                )
            )
    save_rows("attempts.csv", attempts)
    save_rows("panel.csv", list(panel.values()))
    save_rows("mechanisms.csv", traces)
    save_rows("openings.csv", starts)
    save_rows("groups.csv", counts)
    physical = {}
    for state in (
        "closed",
        "superseded",
        "user_stopped",
        "running",
        "awaiting_grade",
        "technical_unknown",
        "opening",
    ):
        rows = starts if state == "opening" else [x for x in attempts if x["state"] == state]
        physical[state] = dict(
            rows=len(rows),
            **{k: sum(r[k] for r in rows) for k in ("calls", "inputs", "outputs", "new_tokens")},
        )
    (OUT / "accounting.json").write_text(
        json.dumps(
            dict(
                through=stamp,
                scope="Recorded generation calls, including superseded attempts and partially returned tasks. Opening generation counted once. Excludes separate probes, warmups and one-turn replay.",
                totals=physical,
            ),
            indent=2,
        )
        + "\n"
    )
    prompt_samples()
    matched = []
    ids = {r["task"] for r in traces if r["series"] == "v333r5"}
    for ver in ["v330r2", "v331", "v333r2", "v333r3", "v333r5"]:
        subset = [x for x in traces if x["task"] in ids and x["series"] == ver]
        episodes = [
            x
            for x in attempts
            if x["task"] in ids and x["series"] == ver and x["include"] and x["arm"] == "D"
        ]
        assert len(ids) == len(subset) == len(episodes)
        errors = Counter()
        for t in subset:
            errors.update(json.loads(t["errors"]))
        matched.append(
            dict(
                series=ver,
                n=len(ids),
                passed=sum(r["code_pass"] is True for r in episodes),
                signed=sum(r["signed"] for r in episodes),
                correct=sum(r["correct_delivery"] for r in episodes),
                **{
                    k: sum(r[k] for r in episodes)
                    for k in ("team_tokens", "worker_input", "workers", "osa_tokens")
                },
                **{
                    k: sum(r[k] for r in subset)
                    for k in (
                        "decisions",
                        "changes",
                        "role_or_turn_only",
                        "published",
                        "integrated",
                        "patch_checks_requested",
                        "patch_checks_accepted",
                        "patch_checks_nonzero",
                        "rejected",
                        "format",
                        "public_executed",
                        "nonzero",
                    )
                },
                **{
                    k: sum(r[k] is not None for r in subset)
                    for k in ("first_product", "first_failure", "later_product")
                },
                **{
                    k: errors[k]
                    for k in (
                        "source_path_not_found",
                        "source_cursor_invalid",
                        "public_test_selection_invalid",
                        "stale_structure_selection",
                    )
                },
            )
        )
    save_rows("matched.csv", matched)
    print(stamp, physical)


if __name__ == "__main__":
    main()
