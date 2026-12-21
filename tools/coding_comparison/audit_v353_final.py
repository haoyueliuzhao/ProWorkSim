"""Read-only audit of v353 originals, resumed cells and two independent recoveries."""

from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean
from math import comb
import csv
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v353-review"
RUN = ROOT / "runs"


def read(f):
    return json.loads(f.read_bytes())


def production(s):
    return (
        s.startswith(("django/", "lib/matplotlib/", "sphinx/", "sympy/"))
        and s.endswith((".py", ".pyx"))
        and not set(s.split("/")[:-1]) & {"tests", "test", "testing"}
        and not Path(s).name.startswith("test_")
    )


def usage(p, focus=None):
    ctr = Counter()
    for f in p.glob("calls/*/*/response.json"):
        data = read(f)
        if focus and data["id"] in focus:
            context = focus.pop(data["id"])
            wire = read(f.with_name("request.json"))
            content = wire["messages"][-1]["content"]
            presentation = json.loads(content.split("\n", 3)[2])["coordination"]["selected_events"]
            assert [a["id"] for a in presentation] == context["focus"]
            ctr.update(focused_requests=1)
            for a in presentation:
                ctr["focus_self" if a["member"] == context["actor"] else "focus_other"] += 1
                ctr["info_" + a["kind"]] += 1
        u = data["usage"]
        assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
        ctr.update(
            requests=1,
            tokens=u["total_tokens"],
            inputs=u["prompt_tokens"],
            outputs=u["completion_tokens"],
            reasoning=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0,
        )
        if f.parents[1].name == "OSA":
            ctr.update(osa=u["total_tokens"], osa_requests=1)
    return ctr


def errors(reason):
    for pat, tag in [
        ("output limit", "length"),
        ("no structural change", "unchanged"),
        ("cyclic needs", "cycle"),
        ("missing implementation", "no_implementer"),
        ("additional properties", "extra_field"),
        ("contacts must", "contact_scope"),
        ("not one of", "enum"),
        ("needs:", "producer"),
        ("is a required property", "required"),
        ("one tool call", "call_count"),
        ("is not of type", "type"),
    ]:
        if pat in reason.lower():
            return tag
    return "other"


def audit(x, folder, bank):
    task, key = x["task"], x["arm"]
    arm, seed = key.split("-")
    p = folder / "generation" / key / task
    s = folder / "scores" / key / task
    meta = read(p / "arm.json")
    terminal = read(p / "terminal.json")
    score = read(s / "score.json")
    patch = read(p / "prediction.json")
    raw = patch["model_patch"].encode("utf-8", "surrogateescape")
    assert patch["instance_id"] == task and sha256(raw).hexdigest() == terminal["digest"]
    report = list(s.rglob("report.json"))
    failures = {}
    if raw:
        (fn,) = report
        d = read(fn)[task]
        assert (
            d["resolved"] == score["resolved"]
            and d["patch_successfully_applied"]
            and not d.get("infra_failure")
        )
        assert (fn.parent / "patch.diff").read_bytes() == raw
        if x["code"]:
            assert (
                "PWS_VERIFIED_TEST_PATCH_APPLIED_V1"
                in (fn.parent / "test_output.txt").read_text(errors="replace").splitlines()
            )
        failures = {k: y["failure"] for k, y in d["tests_status"].items() if y.get("failure")}
    else:
        assert not report and score["reason"] == "empty_candidate" and score["resolved"] is False
    assert score["resolved"] is x["code"] and terminal["finished"] == (
        terminal["sdk_finished"] and terminal["explicit_finish"]
    )
    assert x["delivered"] == (x["code"] and terminal["finished"])
    start = bank[task, seed]
    assert start["hash"] == meta["opening"]["hash"] == x["opening"]["hash"]
    timeline = read(p / "timeline.json")
    focus = {
        e["request"]: e
        for e in timeline
        if e["event_type"] == "context_presented" and e.get("focus")
    }
    cost = usage(p, focus)
    assert not focus and cost["focused_requests"] == x["routed_focus"]
    assert cost["tokens"] == meta["physical_worker_branch"]
    assert cost["tokens"] + start["tokens"] == terminal["tokens"] == x["logical"] <= 5000000
    (resume,) = [e for e in timeline if e["event_type"] == "resume"]
    assert resume["remaining"] == 5000000 - start["tokens"]
    events = timeline[resume["event_id"] :]

    def of(k):
        return [e for e in events if e["event_type"] == k]

    (export,) = of("export")
    assert export["digest"] == terminal["digest"] and export["project_version"] == terminal["tree"]
    lead = export["actor"]
    acts = of("action")
    own = [e for e in acts if e["actor"] == lead]
    final = [e for e in own if e.get("project_version") == terminal["tree"]]
    first = final[0]["event_id"] if raw and final else None
    lastchange = max(
        (e["event_id"] for e in of("private_snapshot") if e["actor"] == lead), default=None
    )
    assessments = of("assessment")
    assert sum(e["tokens"] for e in assessments) == cost["osa"]
    # Review attempts are associated with their initiating review, including rejected retries.
    reviews = []
    for e in events:
        if e["event_type"] == "review":
            reviews.append([])
        elif e["event_type"] == "assessment":
            reviews[-1].append(e)
    first_keep = Counter()
    keep_tokens = 0
    keep_single = 0
    keep_errors = Counter()
    keep_schema = Counter()
    output = {v["id"]: (v, f) for f in p.glob("calls/OSA/*/response.json") for v in [read(f)]}
    for review in reviews:
        for step, rec in enumerate(review):
            r, file = output[rec["request"]]
            calls = r["choices"][0]["message"].get("tool_calls") or []
            if [q["function"]["name"] for q in calls] != ["KEEP"]:
                continue
            keep_single += 1
            if rec["status"] == "invalid":
                keep_errors[errors(rec["reason"])] += 1
                keep_tokens += rec["tokens"]
                spec = next(
                    fn["function"]["parameters"]
                    for fn in read(file.with_name("request.json"))["tools"]
                    if fn["function"]["name"] == "KEEP"
                )
                keep_schema[",".join(sorted(spec["properties"])) or "no_fields"] += 1
                if not step:
                    next_action = review[-1].get("decision", {}).get("action", "invalid")
                    first_keep[next_action] += 1
    valid = [e for e in assessments if e["status"] == "accepted"]
    commits = of("graph_commit")
    props = [timeline[e["source_event"] - 1] for e in commits]
    active = {e["source_event"] for e in of("transition") if e["status"] == "ACTIVE"}
    structural = [e for e in props if set(e["structural"]) - {"D7"}]
    timing = [e for e in props if "D7" in e["structural"]]
    assert not structural or arm in ("G10", "G11")
    assert not timing or arm in ("G01", "G11")
    dims = Counter(dim for e in props for dim in e["structural"])
    contexts = of("context_presented")
    priority = [e for e in props if e["order"]]
    first_actor_hits = 0
    priority_hits = 0
    for e in priority:
        first_actor_hits += int(
            next((a["actor"] for a in acts if a["event_id"] > e["event_id"]), None) == e["order"][0]
        )
        after = next((c for c in contexts if c["event_id"] > e["event_id"]), None)
        priority_hits += int(bool(after and after["actor"] == e["order"][0]))
    links = x["links"]
    files = [link for link in links if link["patch"]]
    retained = [link for link in files if link["integrated"] and link["files_in_export"]]
    sources = [link for link in retained if any(map(production, link["files"]))]
    checks = [
        e for e in of("check_result") if e.get("tests") and e["status"] in ("passed", "failed")
    ]
    exact = [e for e in checks if e["project_version"] == terminal["tree"]]
    paths = re.findall(r"^diff --git a/(.*?) b/", raw.decode("utf-8", "replace"), re.M)
    source_files = list(filter(production, paths))
    ever_source = any(
        any(map(production, z.get("paths", [])))
        for z in of("artifact_checkpoint")
        if z["status"] == "created"
    )
    first_change = next((z["event_id"] for z in structural), None)
    first_timing = next((z["event_id"] for z in timing), None)

    row = dict(
        task=task,
        seed=int(seed),
        group=arm,
        run=folder.name,
        opening=start["version"],
        fallback=start["fallback"],
        ever_source=ever_source,
        first_structure=first_change,
        first_timing=first_timing,
        n_members=start["members"],
        recovery=bool(x.get("recovered")),
        hash=start["hash"],
        code=x["code"],
        delivered=x["delivered"],
        submitted=terminal["finished"],
        sdk=terminal["sdk_finished"],
        termination=terminal["termination"],
        explicit=terminal["explicit_finish"],
        empty=not raw,
        source=bool(source_files),
        paths="|".join(paths),
        digest=terminal["digest"],
        logical=x["logical"],
        inputs=cost["inputs"] + start["inputs"],
        outputs=cost["outputs"] + start["outputs"],
        reasoning=cost["reasoning"] + start["reasoning"],
        requests=cost["requests"] + start["requests"],
        branch_tokens=cost["tokens"],
        opening_tokens=start["tokens"],
        osa_tokens=cost["osa"],
        osa_seconds=round(sum(e["event_time"] - e["started"] for e in assessments), 3),
        invalid_seconds=round(
            sum(e["event_time"] - e["started"] for e in assessments if e["status"] == "invalid"), 3
        ),
        truncated_seconds=round(
            sum(
                e["event_time"] - e["started"]
                for e in assessments
                if e.get("reason", "").startswith("output limit")
            ),
            3,
        ),
        osa_requests=cost["osa_requests"],
        seconds=round(x["seconds"], 3),
        actions=len(acts),
        members_acted=len(set(e["actor"] for e in acts)),
        owner=lead,
        first_export_tree=first,
        last_owner_change=lastchange,
        owner_turns_after_change=sum(e["event_id"] > lastchange for e in own)
        if lastchange
        else None,
        reviews=len(reviews),
        failed_reviews=sum(
            not any(e["status"] == "accepted" for e in review) for review in reviews
        ),
        retry_success=sum(
            len(review) > 1 and review[-1]["status"] == "accepted" for review in reviews
        ),
        rejected=len(assessments) - len(valid),
        commits=len(commits),
        structural=len(structural),
        structure_active=sum(e["event_id"] in active for e in structural),
        timing=len(timing),
        simultaneous=sum("D7" in e["structural"] for e in structural),
        priority=len(priority),
        priority_hits=priority_hits,
        first_actor_hits=first_actor_hits,
        focus_requests=x["requested_focus"],
        focus_presented=x["routed_focus"],
        sent=len(links),
        seen=sum(bool(link["seen"]) for link in links),
        patches=len(files),
        patch_presented=sum(bool(link["file_seen"]) for link in files),
        applied=sum(bool(link["applied"]) for link in files),
        integrated=sum(bool(link["integrated"]) for link in files),
        retained=len(retained),
        retained_source=len(sources),
        verification_after_integration=sum(
            bool(link["tested_on_export"] and link["last_check"]["status"] == "passed")
            for link in sources
        ),
        conflicts=sum(e["status"] == "conflict" for e in of("artifact_checkpoint")),
        owner_windows=len(of("owner_window")),
        finish_windows=len(of("finish_window")),
        final_pass=sum(e["status"] == "passed" for e in exact),
        final_fail=sum(e["status"] == "failed" for e in exact),
        viewed=x["all_view_attempts"],
        repeated=x["repeated_view_attempts"],
        unread=len(terminal["unread"]),
    )
    row.update({f"D{i}": dims[f"D{i}"] for i in range(8)})
    row.update(
        {a: sum(e["decision"]["action"] == a for e in valid) for a in ("KEEP", "CHANGE", "ABSTAIN")}
    )
    details = dict(
        task=task,
        arm=key,
        failures=failures,
        reason=score.get("reason"),
        focus={k: v for k, v in cost.items() if k.startswith(("info_", "focus_"))},
        keep_single=keep_single,
        invalid_keep_tokens=keep_tokens,
        keep_errors=keep_errors,
        keep_schema=keep_schema,
        after_invalid_first_keep=first_keep,
        invalid=Counter(errors(e["reason"]) for e in assessments if e["status"] == "invalid"),
        structure=[
            dict(id=e["event_id"], dims=e["structural"], active=e["event_id"] in active)
            for e in structural
        ],
        priorities=[[e["event_id"], e["order"][0]] for e in priority],
        integrations=[
            {
                k: link[k]
                for k in (
                    "id",
                    "author",
                    "recipient",
                    "integrated",
                    "files",
                    "files_in_export",
                    "tested_on_export",
                )
            }
            for link in files
            if link["integrated"]
        ],
        exact_checks=[[e["event_id"], e["status"], e["actor"], e["tests"]] for e in exact],
        ending=[[e["event_id"], e["status"], e["tools"]] for e in own[-3:]],
    )
    return row, details


ARMS = ["G00", "G01", "G10", "G11"]


def describe(group):
    out = {}
    for a in ARMS:
        g = [x for x in group if x["group"] == a]
        out[a] = {
            "n": len(g),
            **{
                k: sum(x[k] for x in g)
                for k in (
                    "code",
                    "delivered",
                    "submitted",
                    "logical",
                    "seconds",
                    "osa_tokens",
                    "osa_seconds",
                    "invalid_seconds",
                    "truncated_seconds",
                    "requests",
                    "empty",
                    "source",
                    "sdk",
                    "inputs",
                    "outputs",
                    "reasoning",
                    "structural",
                    "structure_active",
                    "timing",
                    "simultaneous",
                    "viewed",
                    "repeated",
                    "reviews",
                    "failed_reviews",
                    "rejected",
                    "KEEP",
                    "CHANGE",
                    "ABSTAIN",
                    "osa_requests",
                    "priority",
                    "priority_hits",
                    "first_actor_hits",
                    "focus_requests",
                    "focus_presented",
                    "sent",
                    "seen",
                    "patches",
                    "patch_presented",
                    "applied",
                    "integrated",
                    "retained",
                    "retained_source",
                    "conflicts",
                    "verification_after_integration",
                    "retry_success",
                    "finish_windows",
                    "owner_windows",
                    *[f"D{i}" for i in range(8)],
                )
            },
            "cases": {
                k: sum(bool(x[k]) for x in g)
                for k in (
                    "structural",
                    "timing",
                    "simultaneous",
                    "priority",
                    "retained",
                    "retained_source",
                    "final_pass",
                    "final_fail",
                    "conflicts",
                    "verification_after_integration",
                    "owner_windows",
                )
            },
            "termination": Counter(x["termination"] for x in g),
        }
    return out


def comparisons(rows):
    grouped = defaultdict(dict)
    for x in rows:
        grouped[x["task"], x["seed"]][x["group"]] = x
    assert len(grouped) == 24
    results = {}
    for outcome in ("code", "delivered"):
        results[outcome] = {}
        for rival in ("G00", "G01", "G10", "interaction"):
            diffs = defaultdict(list)
            for (task, _), g in grouped.items():
                v = {a: int(x[outcome]) for a, x in g.items()}
                gap = (
                    v["G11"] - v[rival]
                    if rival != "interaction"
                    else v["G11"] - v["G01"] - v["G10"] + v["G00"]
                )
                diffs[task].append(gap)
            by_task = {k: mean(v) for k, v in diffs.items()}
            w = sum(x > 0 for x in by_task.values())
            losses = sum(x < 0 for x in by_task.values())
            p = min(
                1,
                2 * sum(comb(w + losses, i) for i in range(min(w, losses) + 1)) / 2 ** (w + losses),
            )
            gaps = [x for v in diffs.values() for x in v]
            results[outcome][rival] = dict(
                mean=mean(gaps),
                per_task=by_task,
                wins_ties_losses=[w, 12 - w - losses, losses],
                descriptive_two_sided_task_sign_p=p,
                per_seed_wins_ties_losses=[
                    sum(x > 0 for x in gaps),
                    gaps.count(0),
                    sum(x < 0 for x in gaps),
                ],
                leave_one_task_out=[
                    mean([v for k, v in by_task.items() if k != t]) for t in sorted(by_task)
                ],
            )
    return results


def metrics(rows):
    keys = {(x["task"], x["seed"]) for x in rows if x["recovery"]}
    recovered = {k[0] for k in keys}
    select = {
        "all": rows,
        "without_recovered_blocks": [x for x in rows if (x["task"], x["seed"]) not in keys],
        "without_recovered_tasks": [x for x in rows if x["task"] not in recovered],
    }
    for k in ("seed", "opening", "fallback", "n_members"):
        for v in sorted({x[k] for x in rows}):
            select[f"{k}={v}"] = [x for x in rows if x[k] == v]

    for k in ("django", "sympy", "matplotlib", "sphinx-doc"):
        select["excluding_" + k] = [x for x in rows if not x["task"].startswith(k + "__")]
    summaries = {}
    for key, group in select.items():
        g = describe(group)
        if key != "all":
            g = {
                a: {
                    k: v
                    for k, v in r.items()
                    if k in ("n", "code", "delivered", "logical", "seconds")
                }
                for a, r in g.items()
            }
        summaries[key] = g
    return dict(paired=comparisons(rows), panels=summaries)


def keep_control(point):
    from proworksim_coding.flow_runtime import restore
    from proworksim_coding.adaptive import compile_answer

    t, _, _ = restore(point)
    t.task["factor"] = "G10"

    def parse(args):
        fn = dict(name="KEEP", arguments=json.dumps(args))
        return compile_answer(
            dict(
                choices=[
                    dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))
                ]
            ),
            t,
            [],
        )

    out = parse({})
    assert out["plan"] == t.plan and not out["order"] and not out["focus_events"]
    try:
        parse({"pause": []})
    except ValueError as ex:
        assert "Additional properties" in str(ex)
    else:
        raise ValueError("G10 KEEP unexpectedly accepted a field")


def main():
    sys.path.insert(0, str(ROOT / "src"))

    roots = [RUN / ("local-v353" + tag) for tag in ("", "r1", "r2")]
    src = read(roots[2] / "supplemented.json")
    bank = {}
    graphs = defaultdict(list)
    for r in roots[:2]:
        for p in sorted(r.glob("opening/*/*/sealed.json")):
            if p.parent.is_symlink():
                continue
            b = p.with_name("boundary.json")
            point = read(b)
            keep_control(point)
            graphs[p.parent.name].append(point["timeline"]["plan"])
            info = read(p)
            c = usage(p.parent)
            assert (
                info["hash"] == sha256(b.read_bytes()).hexdigest() and info["tokens"] == c["tokens"]
            )
            fallback = any(
                e["event_type"] == "opening_fallback" for e in point["timeline"]["events"]
            )
            bank[p.parent.name, p.parents[1].name] = dict(
                hash=info["hash"],
                version=r.name,
                fallback=fallback,
                stage=info.get("build", {}).get("stage", "fallback"),
                members=len(point["timeline"]["plan"]["team"]),
                **c,
            )
    assert len(bank) == 24
    rows = []
    details = []
    for x in sorted(src["rows"], key=lambda v: (v["task"], v["seed"], v["arm"])):
        (f,) = [
            r for r in roots if (r / "generation" / x["arm"] / x["task"] / "terminal.json").exists()
        ]
        row, detail = audit(x, f, bank)
        rows.append(row)
        details.append(detail)
    lost = [usage(p.parent) for p in roots[1].glob("generation/*/*/interruption.json")]
    physical = (
        sum(x["branch_tokens"] for x in rows)
        + sum(s["tokens"] for s in bank.values())
        + sum(r["tokens"] for r in lost)
    )
    assert len(lost) == 2 and physical == src["original_physical"] + src["added_physical"]
    assert len(set((x["task"], x["group"], x["seed"]) for x in rows)) == len(rows) == 96
    print("verified", len(rows), physical)
    OUT.mkdir(exist_ok=True)
    with (OUT / "final-cells.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    data = dict(
        **metrics(rows),
        opening_equivalence={
            k: dict(
                identical=a == b,
                same_size=len(a["team"]) == len(b["team"]),
                same_owner=a["integrator"] == b["integrator"],
            )
            for k, (a, b) in graphs.items()
        },
        g10_static_keep_controls=len(bank),
        physical_tokens=physical,
        interruptions=lost,
        openings=list(dict(task=k[0], seed=k[1], **v) for k, v in bank.items()),
        trajectories=details,
    )
    (OUT / "final-evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
