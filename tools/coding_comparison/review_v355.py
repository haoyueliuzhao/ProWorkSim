"""Read sealed v354–355 evidence. No model calls, scoring, or edits to original artifacts."""

from collections import Counter, defaultdict
import csv
import json
import sys
from pathlib import Path
from statistics import mean
from hashlib import sha256
from export_v351_prompts import flat, read, dump
from audit_v353_final import production, errors

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs"
OUT = ROOT / "artifacts/local-v355-review"
DOC = ROOT / "docs/experiments/v354-v355-consolidated-review.md"
V = RUN / "local-v355"
MARKER = "<!-- v355 observed prompts -->"
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.runtime_contract import check_surface  # noqa: E402


def save(name, obj):
    (OUT / name).write_text(dump(obj) + "\n")


def table(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def unknowns():
    """Archive minimal log evidence; retain the grader's original null outcomes."""
    cases = []
    for row in read(V / "metrics.json")["rows"]:
        if row["code"] is not None:
            continue
        d = V / "scores" / row["arm"] / row["task"]
        g = V / "generation" / row["arm"] / row["task"]
        terminal = read(g / "terminal.json")
        case = dict(
            task=row["task"],
            arm=row["arm"],
            score=read(d / "score.json"),
            candidate_digest=terminal["digest"],
            delivery=terminal["delivery_status"],
            logs=[],
        )
        for name, terms in [
            (
                "run_instance.log",
                (
                    "Applied patch sphinx/domains/cpp.py",
                    "Applied patch django/core/management/__init__.py",
                    "Test timed out after",
                    "patch_successfully_applied",
                ),
            ),
            (
                "test_output.txt",
                (
                    "collected 25 items",
                    "tests/test_domain_cpp.py .",
                    "Timeout error: 1800",
                    "_MutuallyExclusiveGroupAction",
                    "SWEBENCH_TEST_EXIT_CODE=1",
                ),
            ),
        ]:
            (log,) = d.rglob(name)
            lines = log.read_text(errors="replace").splitlines()
            case["logs"].append(
                dict(
                    path=str(log.relative_to(ROOT)),
                    sha256=sha256(log.read_bytes()).hexdigest(),
                    excerpts=[
                        dict(line=n, text=line)
                        for n, line in enumerate(lines, 1)
                        if any(term in line for term in terms)
                    ],
                )
            )
        cases.append(case)
    save("unresolved.json", cases)


def sources():
    for tag in ["354a", "354b", "354c", "355"]:
        root = RUN / f"local-v{tag}"
        for p in sorted(root.glob("**/calls/*/*/response.json")):
            unit = p.parents[2].parent
            if tag == "355":
                label = unit.parents[1].name
                group = unit.parent.name if label == "generation" else "shared"
            else:
                group = tag
            yield group, p
    for p in (RUN / "v354-combo-probe").glob("calls/*/*/response.json"):
        yield "354-extra", p


def prompts():
    seen = set()
    catalog = defaultdict(dict)
    samples = {}
    counts = defaultdict(Counter)
    roles = defaultdict(Counter)
    branches = defaultdict(Counter)
    osa = {}
    workers = {}
    for group, p in sources():
        r = read(p)
        uid = r["id"]
        assert uid not in seen
        seen.add(uid)
        req = read(p.with_name("request.json"))
        snap = read(p.with_name("snapshot.json"))
        assert uid == snap["request"]
        member = p.parents[1].name
        source = dict(group=group, actor=member, id=uid, path=str(p.parent.relative_to(ROOT)))

        def add(key, text):
            if not text:
                return
            rec = catalog[key].setdefault(text, dict(example=source, counts=Counter()))
            rec["counts"][group] += 1

        def sample(key, obj):
            samples.setdefault(key, dict(example=source, value=obj))

        c = counts[group]
        usage = r["usage"]
        assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]
        c.update(
            requests=1,
            inputs=usage["prompt_tokens"],
            outputs=usage["completion_tokens"],
            tokens=usage["total_tokens"],
            reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
        )
        if group.startswith("G") or group == "shared":
            unit = p.parents[3]
            branches[group, unit.name].update(
                requests=1,
                inputs=usage["prompt_tokens"],
                outputs=usage["completion_tokens"],
                tokens=usage["total_tokens"],
            )
        msgs = req["messages"]
        system = flat(msgs[0]["content"])
        if member == "OSA":
            c["osa"] += 1
            state = json.loads(msgs[1]["content"])
            names = [x["function"]["name"] for x in req["tools"]]
            key = names[0] if len(names) == 1 else group
            if group.startswith("354") and len(names) > 1:
                key = "diagnostic"
            add("osa/" + key, system)
            sample("menu/" + key, req["tools"])
            if group == "shared":
                sample("current/" + key, req["tools"])
            if state.get("export_state"):
                add("note", state["export_state"].get("note"))
            sample("fields/" + key, list(state))
            if state.get("angles"):
                sample("angles", {z: state[z] for z in ("angles", "outputs")})
            if "correction" in state:
                add("retry", state["correction"].get("instruction"))
                c["corrections"] += 1
            for field in ("controlled_request", "conflicting_operations"):
                if field in state:
                    sample(field, state[field])
            if group.startswith("G") or group == "shared":
                ch = r["choices"][0]
                fns = [x["function"] for x in ch["message"].get("tool_calls") or []]
                osa[uid] = dict(
                    names=[x["name"] for x in fns],
                    seconds=snap["service_roundtrip"],
                    length=ch["finish_reason"] == "length",
                    tokens=usage["total_tokens"],
                )
                if group.startswith("G") and list(osa[uid]["names"]) == ["KEEP"]:
                    c["keep_alone"] += 1
            continue
        if not req.get("tools"):
            c["summary"] += 1
            h, mid, t = system.partition("<EVENT>")
            assert mid and "</EVENT>" in t
            add("summary", h + "{{EVENTS}}" + t.rsplit("</EVENT>", 1)[1])
            continue
        s = check_surface(req)
        c["worker"] += 1
        header, common, _, guide = flat(msgs[-1]["content"]).split("\n", 3)
        assert header == "CURRENT ORGANIZATION" and s["you"] == member
        owner = s["integrator"] == member
        role = s["package"]["role"] + ("/owner" if owner else "/peer")
        ctx = s["coordination"]
        phase = ctx["phase"]
        roles[role][phase] += 1
        c[phase] += 1
        add("worker", system)
        add("common", common)
        add("guide/" + role, guide)
        add("next", s["next_action"])
        sample("fields/" + phase, dict(state=list(s), coordination=list(ctx)))
        for k in ("convention", "interpretation", "reporting"):
            add(k, ctx.get(k))
        add("note", ctx.get("export_state", {}).get("note"))
        add("question", s.get("independent_question", {}).get("question"))
        cap = s["capabilities"]
        workers[uid] = (cap["finish"], bool(ctx.get("owner_window")), member)
        if ctx.get("owner_window"):
            c["owner_window"] += 1
            c["owner_finish"] += cap["finish"]
        if ctx.get("peer_activity"):
            c["delta_requests"] += 1
        space = flat(msgs[-2].get("content", []))
        if space.startswith("LOCAL WORKSPACE\n"):
            fields = json.loads(space.split("\n", 1)[1])
            sample("workspace", list(fields))
            for k in ("patch_note", "verification_guide", "runner_note"):
                add(k, fields.get(k))
        for msg in msgs:
            if msg["role"] == "user":
                text = flat(msg.get("content", []))
                if text.startswith(
                    (
                        "A finish was requested.",
                        "Review outstanding handoffs",
                        "Your prior finish coincided",
                        "Your text did not submit.",
                    )
                ):
                    add("notice", text.split("[Finding ")[0].splitlines()[0])
        for tool in req["tools"]:
            fn = tool["function"]
            name = fn["name"]
            add("tool/" + name, fn["description"])
            sample(
                "params/"
                + name
                + ("-without-reply" if name == "share" and not cap["replies"] else ""),
                fn["parameters"],
            )
    index = dict(
        groups=counts,
        roles=roles,
        samples=samples,
        prompts={
            k: [dict(text=text, **rec) for text, rec in variants.items()]
            for k, variants in catalog.items()
        },
    )
    save("prompts.json", index)
    return branches, osa, workers, index


def classify(err):
    for sub, label in [
        ("select events from", "invisible_event"),
        ("maxItems", "too_many"),
        ("duplicate or paused", "member"),
        ("duplicate question", "duplicate"),
        ("Same role", "duplicate"),
        ("new integrator", "transfer"),
        ("combination", "combination"),
        ("choose distinct", "call_count"),
        ("unchanged", "unchanged"),
        ("preserve", "preserve"),
        ("Dependency cycle", "cycle"),
        ("output limit", "length"),
        ("no structural change", "unchanged"),
        ("additionalProperties", "extra_field"),
        ("contacts", "contact"),
        ("needs", "needs"),
        ("enum", "enum"),
        ("required", "required"),
    ]:
        if sub in err:
            return label
    return errors(err)


def analyze(branches, osa, workers):
    metrics = read(V / "metrics.json")
    data = []
    decisions = []
    totals = defaultdict(Counter)
    for x in sorted(metrics["rows"], key=lambda x: (x["task"], x["arm"])):
        name = x["task"]
        arm = x["arm"]
        d = V / "generation" / arm / name
        term = read(d / "terminal.json")
        events = read(d / "timeline.json")
        start = next(e["event_id"] for e in events if e["event_type"] == "resume")
        seq = events[start:]

        def of(k):
            return [e for e in seq if e["event_type"] == k]

        opening = V / "opening/355" / name / "boundary.json"
        assert sha256(opening.read_bytes()).hexdigest() == x["opening"]["hash"]
        assert x["opening"]["tokens"] == branches["shared", name]["tokens"]
        cost = branches[arm, name] + branches["shared", name]
        assert cost["tokens"] == term["tokens"] == x["logical"]
        (ex,) = of("export")
        assert term["tree"] == ex["project_version"] and term["digest"] == ex["digest"]
        score = read(V / "scores" / arm / name / "score.json")
        assert score["resolved"] == x["code"]
        owner = ex["actor"]
        snapshots = [e for e in of("private_snapshot") if e["actor"] == owner]
        last = snapshots[-1]["event_id"] if snapshots else None
        tail = [
            e
            for e in of("action")
            if last and e["actor"] == owner and e["event_id"] > last and e["tokens"]
        ]
        after = [
            workers[k["request"]] for e in tail for k in e["snapshots"] if k["stage"] == "worker"
        ]
        assert all(m == owner for _, _, m in after)
        finish = [e for e in of("delivery_state") if e["status"] == "FINISH_REQUESTED"]
        checks = [
            e
            for e in of("check_result")
            if e.get("tests")
            and e["status"] in ("passed", "failed")
            and e["project_version"] == term["tree"]
        ]
        activity = [e for e in of("activity_presented")]
        assert len({(e["actor"], i) for e in activity for i in e["sources"]}) == sum(
            len(e["sources"]) for e in activity
        )
        reviews = []
        for e in seq:
            if e["event_type"] == "review":
                reviews.append([])
            if e["event_type"] == "assessment":
                reviews[-1].append(e)
                r = osa[e["request"]]
                if e["status"] == "invalid":
                    totals[arm]["reject_" + classify(e["reason"])] += 1
                decisions.append(
                    dict(
                        task=name,
                        arm=arm,
                        event=e["event_id"],
                        review=len(reviews),
                        attempt=e["attempt"],
                        stage=e["snapshot"]["stage"],
                        request=e["request"],
                        tools="+".join(r["names"]),
                        status=e["status"],
                        reason=e.get("reason", "")[:260],
                        tokens=r["tokens"],
                        seconds=round(r["seconds"], 3),
                    )
                )
        count = x["mechanics"]
        same = term["delivery_status"] == "DELIVERED"
        assert same == term["finished"] and (not same or term["explicit_finish"])
        patches = [f for f in x["links"] if f["patch"]]
        retained = [f for f in patches if f.get("integrated") and f["files_in_export"]]
        org = read(d / "organization.json")
        src = [
            f
            for f in retained
            if any(production(s) for s in org["registry"]["items"][f["artifact"]]["files"])
        ]
        verified = [
            f
            for f in src
            if any(e["status"] == "passed" and e["event_id"] > f["integrated"] for e in checks)
        ]
        data.append(
            dict(
                task=name,
                arm=arm,
                opening=x["opening"]["hash"],
                fallback=int(x["fallback"]),
                code=x["code"],
                delivery=int(same),
                correct=int(bool(same and x["code"])),
                termination=x["termination"],
                owner=owner,
                export=ex["event_id"],
                last_owner_snapshot=last,
                more_owner_actions=len(tail),
                after_requests=len(after),
                finish_available=sum(r[0] for r in after),
                owner_warning=sum(r[1] for r in after),
                more_owner_tokens=sum(e["tokens"] for e in tail),
                owner_windows=len(of("owner_window")),
                finish_intents=len(finish),
                explicit=sum(e.get("explicit", False) for e in finish),
                exact=len(checks),
                exact_pass=sum(e["status"] == "passed" for e in checks),
                **cost,
                seconds=round(x["seconds"], 3),
                reviews=len(reviews),
                first_valid=sum(bool(q and q[0]["status"] == "accepted") for q in reviews),
                retry_success=sum(len(q) == 2 and q[-1]["status"] == "accepted" for q in reviews),
                unaccepted=sum(not q or q[-1]["status"] != "accepted" for q in reviews),
                invalid=count.get("osa_invalid", 0),
                osa_calls=count.get("osa_requests", 0),
                osa_tokens=count.get("osa_tokens", 0),
                osa_seconds=round(sum(osa[e["request"]]["seconds"] for e in of("assessment")), 3),
                keep_calls=sum(osa[e["request"]]["names"] == ["KEEP"] for e in of("assessment")),
                kept=count.get("kept", 0),
                abstain=count.get("abstain", 0),
                structure=count.get("structure", 0),
                schedule=count.get("schedule", 0),
                joint=count.get("joint", 0),
                activation=count.get("active", 0),
                commit_errors=count.get("commit_errors", 0),
                resolutions=count.get("conflict_resolution", 0),
                sent=len(x["links"]),
                display=count.get("shown", 0),
                deltas=sum(len(e["sources"]) for e in activity),
                patches=len(patches),
                patch_shown=sum(bool(f["file_seen"]) for f in patches),
                applied=count.get("applied", 0),
                integrated=count.get("integrated", 0),
                kept_files=len(retained),
                source_kept=len(src),
                source_delivered=int(bool(src and x["delivered"])),
                source_delivered_checked=int(bool(verified and x["delivered"])),
                conflicts=sum(e["status"] == "conflict" for e in of("artifact_checkpoint")),
            )
        )
    table("cells.csv", data)
    table("decisions.csv", decisions)
    physical = sum(c["tokens"] for c in branches.values())
    assert physical == metrics["physical_with_returned_account"]
    for row in data:
        fields_not_counts = {"last_owner_snapshot", "export"}
        totals[row["arm"]].update(
            {
                k: v
                for k, v in row.items()
                if k not in fields_not_counts and isinstance(v, (int, float))
            }
        )
        totals[row["arm"]].update(
            unknown=row["code"] is None,
            changed=bool(row["structure"]),
            scheduled=bool(row["schedule"]),
            joint_cells=bool(row["joint"]),
            exact_cells=bool(row["exact"]),
            pass_cells=bool(row["exact_pass"]),
        )
    complete = set(metrics["complete_blocks"])
    same = {
        g: {
            k: mean(x[k] for x in data if x["arm"] == g and x["task"] in complete)
            for k in ["inputs", "outputs", "tokens", "seconds", "code", "correct"]
        }
        for g in totals
    }
    save(
        "totals.json",
        dict(
            physical=physical,
            logical=sum(x["tokens"] for x in data),
            groups=totals,
            paired_means=same,
            complete=metrics["complete_blocks"],
            contrasts=metrics["contrasts"],
        ),
    )
    return data


def appendix(data):
    lines = []
    emit = lines.append
    catalog = data["prompts"]
    samples = data["samples"]
    labels = {
        "shared": "v355 开局",
        "354a": "v354a",
        "354b": "v354b",
        "354c": "v354c",
        "354-extra": "独立纠错",
    }

    def code(value):
        raw = value if isinstance(value, str) else dump(value)
        body = "\n".join(line.rstrip() for line in raw.splitlines())
        emit("~~~~" + ("text" if isinstance(value, str) else "json") + "\n" + body + "\n~~~~")

    def show(*keys):
        for key in keys:
            for item in catalog.get(key, []):
                where = "、".join(f"{labels.get(g, g)} × {n}" for g, n in item["counts"].items())
                emit("**" + key + "**　" + where)
                code(item["text"])

    def sample(key):
        emit("**" + key + "**")
        code(samples[key]["value"])

    def fold(label):
        emit("<details>\n<summary>" + label + "</summary>")

    def close():
        emit("</details>")

    totals = sum((Counter(c) for c in data["groups"].values()), Counter())
    emit('<a id="prompts"></a>')
    emit("## 附录　模型实际收到的提示词")
    emit(
        f"逐一读取 {totals['requests']:,} 个已返回请求，合并完全相同的文字。包含 OSA {totals['osa']:,} 次、Worker {totals['worker']:,} 次、历史摘要 {totals['summary']:,} 次。包括 v354a、b、c、独立纠错与 v355，排除脚本模拟和旧轨迹回放。下列英文取自实际发送的请求，排版去除行尾空格。工具参数和动态状态按样例列示，题面、代码、历史对话、私人推理及每轮变化的事实值不展开。原文、来源请求编号及频数可查[提示词索引](../../artifacts/local-v355-review/prompts.json)。"
    )
    emit("### A　OSA 如何确定团队和交付人")
    emit(
        "先选成员，再连接成员。v354a 用单独的编号指定交付人，v354b 起由模型输出名单的第一人负责交付。v355 又明确允许不同角色围绕同一行为分工。"
    )
    show("osa/SELECT_TEAM", "osa/CONNECT_TEAM")
    fold("v355 开局的两份工具定义、输入字段和角色产物说明")
    for key in (
        "fields/SELECT_TEAM",
        "current/SELECT_TEAM",
        "fields/CONNECT_TEAM",
        "current/CONNECT_TEAM",
        "angles",
    ):
        sample(key)
    close()
    emit("### B　中途如何选择是否调整")
    emit(
        "G00 不请求中途 OSA。G01、G11 的可选重点事件字段随历史变化，因而有不同版本。这里展示所有实际出现的系统提示。"
    )
    for k in ("G01", "G10", "G11"):
        show("osa/" + k)
        fold(k + " 的实际菜单与输入字段示例")
        sample("fields/" + k)
        sample("menu/" + k)
        close()
    fold("v354a 短前缀及单列诊断的中途系统提示")
    show("osa/diagnostic")
    sample("controlled_request")
    close()
    emit("### C　纠错与冲突选择")
    show("retry", "osa/RESOLVE")
    emit("下列受限选择来自 v354c 诊断。v355 未产生 RESOLVE 请求。")
    sample("conflicting_operations")
    sample("menu/RESOLVE")
    code(read(ROOT / "artifacts/local-v354a/correction-probe.json")["change"])
    emit("### D　Worker 共用系统提示和实际职责")
    emit(
        "A、B、C、D 是成员编号，角色按当次请求统计。owner 持有最终交付权，peer 为其他成员。单人阶段指其他成员退出或暂不参与后的状态。"
    )
    fold("OpenHands 完整系统提示")
    show("worker")
    close()
    show("common", "question")
    for role, label in [
        ("implement", "实现"),
        ("diagnose", "诊断"),
        ("analyst", "替代解释与反例"),
        ("verify", "验证"),
        ("integrate", "集成"),
    ]:
        for who, desc in [("owner", "持有交付权"), ("peer", "伙伴")]:
            key = role + "/" + who
            if key not in data["roles"]:
                continue
            n = data["roles"][key]
            fold(
                f"{label} · {desc}　独立 {n.get('independent', 0)}，协作 {n.get('collaboration', 0)}，单人 {n.get('solo', 0)} 次"
            )
            show("guide/" + key)
            close()
    fold("工作区和组织状态实际字段")
    for key in ["workspace", "fields/independent", "fields/collaboration", "fields/solo"]:
        sample(key)
    close()
    emit("### E　证据、收件、测试及结束")
    show(
        "note",
        "convention",
        "interpretation",
        "reporting",
        "verification_guide",
        "patch_note",
        "runner_note",
    )
    fold("当前行动指导的全部变体")
    show("next")
    close()
    emit("通知只抽取固定首行，历史重复呈现也会计数。")
    show("notice")
    emit("### F　成员工具说明及参数示例")
    for key in sorted(k for k in catalog if k.startswith("tool/")):
        name = key.split("/")[1]
        fold(name)
        show(key)
        if name == "share":
            sample("params/share-without-reply")
        sample("params/" + name)
        close()
    emit("### G　历史摘要提示")
    emit("仅将每轮待总结的历史替换成 {{EVENTS}}。")
    show("summary")
    return "\n\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if "--append" in sys.argv:
        text = DOC.read_text().split(MARKER)[0].rstrip()
        DOC.write_text(text + "\n\n" + MARKER + "\n\n" + appendix(read(OUT / "prompts.json")))
    else:
        branches, osa, workers, index = prompts()
        data = analyze(branches, osa, workers)
        unknowns()
        print(len(data), "cells", len(osa), "OSA calls in v355")
