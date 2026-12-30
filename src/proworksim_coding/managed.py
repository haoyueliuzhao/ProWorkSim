"""Native fixed and adaptive teams. Decisions run between completed parallel turns."""

from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack
import json
import time
import re
from hashlib import sha256

from .actor import Actor
from .evidence import check_result, share_status
from .coordination import decide, dimensions, fixed, view
from .independent import analyze
from .team import store, run as single


def deactivate(plan, closed):
    team = []
    for p in plan["team"]:
        if p["member"] in closed:
            continue
        p = dict(p, contacts=[m for m in p["contacts"] if m not in closed])
        if p.get("after") in closed:
            p.pop("after")
        if plan.get("flow"):
            p["needs"] = [d for d in p["needs"] if d["producer"] not in closed]
            if p["deliver_to"] in closed:
                p["deliver_to"] = plan["integrator"]
        team.append(p)
    next_plan = dict(plan, team=team)
    if "work" in plan:
        next_plan["work"] = {m: v for m, v in plan["work"].items() if m not in closed}
    return next_plan


def lead_batch(plan, priority):
    """One head start per new dependency or priority. No indefinite waits."""
    if priority:
        return [priority]
    return [p["member"] for p in plan["team"] if not p.get("after")]


def public_state(task, plan, stats, findings, links, paused, version):
    packages = plan["team"] if plan else []
    obligations = {
        rid: dict(
            assigned=[p["member"] for p in packages if not p["scope"] or rid in p["scope"]],
            verification=[
                p["member"]
                for p in packages
                if p["check"] != "none" and (not p["scope"] or rid in p["scope"])
            ],
            reports=[f for f, x in findings.items() if x["requirement_id"] == rid][-6:],
            satisfaction="unconfirmed",
        )
        for rid in task["requirements"]
    }
    recent = []
    for x in list(findings.values())[-12:]:
        recent.append({k: (v[:500] if isinstance(v, str) else v) for k, v in x.items()})
    overlaps = [
        dict(
            members=[a, b],
            overlapping_file_hints=len(
                set(stats[a].get("recent_file_hints", []))
                & set(stats[b].get("recent_file_hints", []))
            ),
        )
        for a in stats
        for b in stats
        if a < b
    ]
    return dict(
        overlaps=overlaps,
        version=version,
        obligations=obligations,
        activity=stats,
        shared_evidence=recent,
        channel_requests=sorted(links),
        paused=sorted(paused),
    )


def capture_turn(actor, request, model):
    # Only public receipt IDs, utilization and coarse action classes leave this boundary.
    visible = {}
    units = 0
    attempts = 0
    targets = set()
    tools = []

    def invoke(member, wire):
        nonlocal units, attempts
        ans = model(member, wire)
        if ans.get("stop"):
            return ans
        units += ans["usage"]["total_tokens"]
        if wire.get("tools"):
            for m in wire["messages"]:
                if m["role"] != "user":
                    continue
                c = m["content"]
                texts = (
                    [c]
                    if isinstance(c, str)
                    else [x.get("text", "") for x in c if isinstance(x, dict)]
                )
                for message in request["mail"]:
                    marker = (
                        f"[Finding {message['id']} from {message['author']}, source tree {message['tree']}] Peer claim, check before use. "
                        + message["message"]
                    )
                    if any(marker in t for t in texts):
                        visible.setdefault(message["id"], ans.get("id"))
            for t in ans["choices"][0]["message"].get("tool_calls") or []:
                tools.append(t["function"])
                if t["function"]["name"] == "share":
                    attempts += 1
                if t["function"]["name"] in ("terminal", "file_editor"):
                    try:
                        args = json.loads(t["function"]["arguments"])
                        reference = args.get("path") or args.get("command") or ""
                        for path in re.findall(
                            r"[A-Za-z0-9_./-]+[.](?:py|rst|cfg|toml|h)\b", reference
                        )[:10]:
                            targets.add(
                                sha256(path.removeprefix("/testbed/").encode()).hexdigest()[:16]
                            )
                    except (ValueError, AttributeError, TypeError):
                        pass
        return ans

    result = actor.turn(request, invoke)
    result["check"] = None
    records = result.pop("public_runs", [])
    if any("finding" in x for x in records):
        from .evidence import structured_check

        result["artifact_reviews"] = []
        for x in records:
            if "finding" in x:
                report = structured_check(x, actor.public_tests, x["tree"], x["tree"])
                report.update(finding=x["finding"], target=x["target"])
                result["artifact_reviews"].append(report)
        records = [x for x in records if "finding" not in x]
    if records:
        from .evidence import structured_check

        reports = [
            structured_check(row, actor.public_tests, result["before"], result["after"])
            for row in records
        ]
        result["check"] = reports[-1]
        if len(reports) > 1:
            result["earlier_public_checks"] = reports[:-1]
    if (
        len(tools) == len(result["actions"]) == 1
        and tools[0]["name"] == "terminal"
        and result["actions"][0]["tool"] == "terminal"
        and len(result.get("initial_observation", [])) == 1
    ):
        try:
            args = json.loads(tools[0]["arguments"])
        except (TypeError, ValueError, KeyError):
            args = {}
        if isinstance(args, dict) and not args.get("is_input"):
            result["check"] = check_result(
                args.get("command"),
                result["initial_observation"][0],
                result["before"],
                result["after"],
                getattr(actor, "public_tests", None),
            )
            if getattr(actor, "verification", False):
                from .evidence import terminal_blocker

                result["check"] = terminal_blocker(
                    result["check"],
                    args.get("command"),
                    result["initial_observation"][0],
                    actor.public_tests,
                )
            if getattr(actor,"restart",False):
                from .handoff import terminal_receipt
                result["terminal_receipt"]=terminal_receipt(actor,args.get("command"),result)
    recovery = set(result.get("interventions", ())) & {
        "terminal_poll",
        "terminal_interrupt",
        "terminal_requested_input",
    }
    if recovery:
        # The SDK ran a recovery action, not the model's original command.
        result["check"] = dict(
            runner="probe",
            status="not_run",
            terminal_busy=True,
            tests=None,
            tree=result["before"],
            exit_code=None,
            method="terminal",
            invocation="terminal_recovery",
        )
    result.update(
        visible=visible, turn_tokens=units, share_attempts=attempts, target_hints=sorted(targets)
    )
    return result


def run(task, arm, model, folder, *, factory=Actor):
    if arm == "S":
        return single(task, "S", model, folder, factory=factory)
    if arm not in ("K", "K0", "O"):
        raise ValueError(arm)
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    (folder / "patches").mkdir()
    managed = arm == "O"
    plan = None if managed else fixed()
    if arm == "K0":
        plan["team"][1].update(role="verify", check="none")
    actors = {}
    closed = set()
    paused = set()
    initialized = set()
    notes = {}
    mail = defaultdict(list)
    findings = {}
    checks = defaultdict(list)
    stats = {}
    links = set()
    version = 0
    cycle = 0
    first_batch = None
    signals = set()
    last_assessment = 0
    checkpoints = iter([0.10, 0.30, 0.55, 0.80])
    next_checkpoint = next(checkpoints)

    def log(kind, **fields):
        with (folder / "events.jsonl").open("a") as f:
            print(
                json.dumps(
                    dict(
                        kind=kind,
                        cycle=cycle,
                        version=version,
                        used=model.used,
                        time=time.time(),
                        **fields,
                    )
                ),
                file=f,
            )

    def assess(opening=False):
        nonlocal plan, version, first_batch, last_assessment, paused
        state = public_state(task, plan, stats, findings, links, paused, version)
        proposal = decide(model, task, plan, state, closed, sorted(signals))
        dims = []
        if proposal["status"] == "change":
            old = dimensions(plan) if plan else {}
            new = proposal["plan"]
            active = {p["member"] for p in new["team"]}
            retired = set(proposal["retire"])
            closed.update(retired)
            paused = set(actors) - active - closed
            dims = [k for k, v in dimensions(new).items() if v != old.get(k)]
            if retired and "D0" not in dims:
                dims.append("D0")
            first_batch = (
                lead_batch(new, proposal["priority"])
                if opening or "D4" in dims or proposal["priority"]
                else None
            )
            if proposal["priority"]:
                dims.append("D7")
            if not dims:
                proposal["status"] = "keep"
                first_batch = None
            else:
                plan = new
                version += 1
        log(
            "organization",
            opening=opening,
            signals=sorted(signals),
            result=proposal,
            dimensions=dims,
            active_plan=plan,
            paused=sorted(paused),
            closed=sorted(closed),
        )
        links.clear()
        signals.clear()
        last_assessment = cycle
        if opening and plan is None:
            raise RuntimeError("OSA opening invalid after bounded correction; no fixed substitute")

    log(
        "start",
        task=task["instance_id"],
        arm=arm,
        head=task["actor_head"],
        tree=task["base_tree"],
        plan=plan,
    )
    if managed:
        signals.add("opening")
        assess(True)
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=4))
        while True:
            cycle += 1
            active = [p["member"] for p in plan["team"]]
            lead = plan["integrator"]
            batch = first_batch or active
            first_batch = None
            pending = {
                m: pool.submit(factory, task, m, True, folder, model.model)
                for m in batch
                if m not in actors
            }
            for m, f in pending.items():
                if not f.exception():
                    actors[m] = f.result()
                    stack.callback(actors[m].close)
            for f in pending.values():
                f.result()
            jobs = {}
            routes = {
                m: view(plan, m, version, task["requirements"], managed, arm == "K0") for m in batch
            }
            for m in batch:
                routing = routes[m]
                first = arm != "K0" and m not in initialized
                request = dict(
                    capture=True,
                    private_note=notes.pop(m, None),
                    peers=routing["direct"],
                    routing=routing,
                    integrator=lead,
                    mail=[] if first else mail.pop(m, []),
                )
                log(
                    "dispatch",
                    member=m,
                    queued=[x["id"] for x in request["mail"]],
                    direct=routing["direct"],
                    requestable=routing["requestable"],
                )
                jobs[m] = pool.submit(capture_turn, actors[m], request, model)
            wait(jobs.values())
            reports = {
                m: pool.submit(
                    analyze,
                    model,
                    task,
                    m,
                    f.result()["initial_observation"],
                    role=routes[m]["role"],
                )
                for m, f in jobs.items()
                if m not in initialized and arm != "K0" and f.result()["status"] == "paused"
            }
            for m, f in reports.items():
                note = f.result()
                log(
                    "independent",
                    member=m,
                    observation=jobs[m].result()["initial_observation"],
                    **note,
                )
                if note["status"] == "recorded":
                    notes[m] = note["note"]
            initialized.update(batch)
            ending = None
            done = set()
            for m, job in jobs.items():
                r = job.result()
                if r["status"] not in ("paused", "finished", "budget", "stuck"):
                    raise RuntimeError(r["status"])
                log(
                    "step",
                    member=m,
                    **{k: v for k, v in r.items() if k not in ("outbox", "initial_observation")},
                )
                st = stats.setdefault(
                    m,
                    dict(
                        turns=0,
                        changed_turns=0,
                        commands_failed=0,
                        tools=Counter(),
                        spent=0,
                        shares=0,
                    ),
                )
                st["turns"] += 1
                st["spent"] += r["turn_tokens"] + (
                    reports[m].result().get("tokens", 0) if m in reports else 0
                )
                st["tree"] = r["after"]
                st["status"] = "ready" if r["status"] == "paused" else r["status"]
                st["recent_file_hints"] = list(
                    dict.fromkeys(st.get("recent_file_hints", []) + r["target_hints"])
                )[-12:]
                if r.get("check"):
                    checks[m].append(r["check"])
                    st["last_check"] = r["check"]
                    if r["check"]["status"] == "failed":
                        signals.add("public check failed")
                sent = sum(x.get("mode", "explicit") == "explicit" for x in r["outbox"])
                if r["share_attempts"] > sent:
                    st["undispatched_attempts"] = (
                        st.get("undispatched_attempts", 0) + r["share_attempts"] - sent
                    )
                    signals.add("undispatched share")
                st["last_change_cycle"] = (
                    cycle if r["before"] != r["after"] else st.get("last_change_cycle")
                )
                if r["before"] != r["after"]:
                    st["changed_turns"] += 1
                    if st["changed_turns"] == 1:
                        signals.add("first workspace change")
                for a in r["actions"]:
                    st["tools"][a["tool"]] += 1
                    if a["tool"] == "terminal" and a.get("exit_code") not in (None, 0, -1):
                        st["commands_failed"] += 1
                for fid in r["received"]:
                    findings[fid]["delivery_status"] = (
                        "in_worker_input" if fid in r["visible"] else "sdk_only"
                    )
                    findings[fid]["first_input"] = r["visible"].get(fid)
                for name in r["channel_requests"]:
                    if name in routes[m]["requestable"]:
                        links.add((m, name))
                        signals.add("requested channel")
                for item in r["outbox"]:
                    dest = item["recipient"]
                    if dest not in routes[m]["direct"]:
                        raise ValueError("Outbox bypassed graph")
                    if "patch" in item:
                        store(folder, item)
                    fields = item["details"] = dict(
                        item.get("details", {}), execution=share_status(item, checks[m])
                    )
                    fid = f"F{len(findings) + 1}"
                    stamped = dict(
                        item,
                        id=fid,
                        author=m,
                        workspace=f"{task['instance_id']}/{arm}/{m}",
                        organization_version=version,
                    )
                    log(
                        "share",
                        **{
                            k: v
                            for k, v in stamped.items()
                            if k not in ("patch", "mode", "details")
                        },
                        mode=item.get("mode", "explicit"),
                        details=fields,
                    )
                    mail[dest].append(stamped)
                    ref = fields.get("requirement")
                    findings[fid] = dict(
                        finding_id=fid,
                        producer=m,
                        recipient=dest,
                        requirement_id=ref if ref in task["requirements"] else None,
                        requirement_claim=ref,
                        source_version=item["tree"],
                        workspace=stamped["workspace"],
                        organization_version=version,
                        sent_at=item["sent_at"],
                        observed_by_sender=fields.get("evidence"),
                        interpretation=item["message"],
                        alternative=fields.get("alternative"),
                        snapshot=item.get("digest"),
                        delivery_status="queued",
                        adoption_status="unknown",
                        validation_status="unknown",
                        execution=fields["execution"],
                    )
                    prev = findings.get(fields.get("reply_to"))
                    if (
                        prev
                        and prev["recipient"] == m
                        and prev["producer"] == dest
                        and prev["delivery_status"] == "in_worker_input"
                    ):
                        status = fields.get("disposition")
                        if status in ("adopted", "rejected"):
                            prev["adoption_status"] = "reported_" + status
                        if status == "checked":
                            prev["validation_status"] = "reported_checked"
                    st["shares"] += 1
                    signals.add("new public finding")
                if r["status"] != "paused":
                    done.add(m)
                    if m == lead:
                        ending = r["status"]
            if ending:
                candidate = actors[lead].export()
                raw = store(folder, candidate)
                (folder / "prediction.json").write_text(
                    json.dumps(
                        dict(
                            instance_id=task["instance_id"],
                            model_name_or_path="native-" + arm,
                            model_patch=raw.decode("utf-8", "surrogateescape"),
                        )
                    )
                )
                result = dict(
                    member=lead,
                    termination=ending,
                    finished=ending == "finished",
                    tree=candidate["tree"],
                    digest=candidate["digest"],
                    tokens=model.used,
                    undelivered={m: [x["id"] for x in xs] for m, xs in mail.items() if xs},
                )
                for group in result["undelivered"].values():
                    for fid in group:
                        findings[fid]["delivery_status"] = "unread_at_export"
                (folder / "shared.json").write_text(json.dumps(findings, indent=2))
                log("export", **result)
                return result
            if done:
                closed.update(done)
                plan = deactivate(plan, closed)
                version += 1
                log("availability", finished=sorted(done), active_plan=plan)
                signals.add("availability changed")
            if managed:
                links.difference_update({pair for pair in links if any(m in closed for m in pair)})
                while next_checkpoint and model.used >= model.budget * next_checkpoint:
                    signals.add("resource checkpoint")
                    next_checkpoint = next(checkpoints, None)
                # Coalesce observations. A new graph by itself never causes another call.
                due = (
                    links
                    or "resource checkpoint" in signals
                    or (signals and cycle - last_assessment >= 4)
                )
                if due and model.remaining >= 40000:
                    assess()
