"""Native continuation at a frozen inter-turn boundary. One intervention per branch."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import ExitStack
from copy import deepcopy
import json
import time

from .actor import Actor
from . import reliability, incident_response
from .contracts import ready, waiting
from .application import applied_snapshot
from .evidence import share_status
from .managed import capture_turn, deactivate
from .team import store
from .timing_policy import (
    alternatives,
    apply,
    OPENING,
    TIMING,
    opening_schema,
    compile_opening,
)


def open_team(model, task):
    answer = model(
        "OSA",
        dict(
            messages=[
                dict(role="system", content=TIMING + " " + OPENING),
                dict(
                    role="user",
                    content=json.dumps(
                        dict(
                            issue=task["issue"],
                            requirements=task["requirements"],
                            remaining=model.remaining,
                        )
                    ),
                ),
            ],
            tools=[opening_schema(task["requirements"])],
            tool_choice="required",
            max_tokens=6144,
        ),
    )
    (choice,) = answer["choices"]
    (item,) = choice["message"]["tool_calls"]
    if item["function"]["name"] != "build" or choice["finish_reason"] == "length":
        raise ValueError("No complete team")
    return compile_opening(json.loads(item["function"]["arguments"]), task["requirements"])


def final_stop(result):
    interventions = result.get("interventions", ())
    if "declined" in interventions:
        return "declined"
    if "final_choice_no_submission" in interventions:
        return "no_submission"
    return "stuck"


def worker_turn(actor, t, m, mail, model, notice, timing=None):
    route = t.routing(m)
    route["pool_run"] = bool(t.task.get("pool"))
    route["check_requirements"] = list(t.work[t.package[m]]["requirements"]) if route["pool_run"] else []
    route["explicit_decline"] = bool(t.task.get("pool"))
    route["team_review"] = bool(t.task.get("team_review"))
    route["work_gap"] = bool(t.task.get("work_gap"))
    route["owner_feedback"] = bool(t.task.get("owner_feedback"))
    # The paired continuation isolates one intervention. No further channel
    # request can be honoured. Hide the operation in both branches.
    route["requestable"] = []
    route["reliable"] = bool(t.task.get("reliable"))
    route["delivery_guard"] = bool(getattr(model, "delivery_guard", False))
    route["final_choice"] = bool(
        route["delivery_guard"]
        and m == t.plan["integrator"]
        and (timing or {}).get("delivery_phase") == "last_opportunity"
    )
    header, common, body, guide = route["context"].split("\n", 3)
    state = json.loads(body)
    state.update(
        requestable=[],
        current_tree=t.current[m],
        active_products={
            a: dict(
                version=t.current[a],
                changed=t.current[a] != t.task["base_tree"],
                status=t.work[key]["status"],
            )
            for a, key in t.package.items()
        },
    )
    if timing is not None:
        state["coordination"] = timing
        if timing.get("priority"):
            state["next_action"] = timing["priority"]["action"]
        if t.task.get("verification"):
            for a, v in state["active_products"].items():
                if a != m and v["status"] in ("verified", "check_failed"):
                    v["status"] = "started"
    guide = guide.split(" Use request_channel")[0]
    if t.task.get("unified"):
        relevant = set(route["direct"]) | {m, t.plan["integrator"]}
        state["assignments"] = [p for p in state["assignments"] if p["member"] in relevant]
        state["active_products"] = {
            a: v for a, v in state["active_products"].items() if a in relevant
        }
        state["public_versions"] = dict(list(state["public_versions"].items())[-6:])
        state["public_quotes"] = {
            k: v
            for k, v in state["public_quotes"].items()
            if k in t.work[t.package[m]]["requirements"]
        }
        if len(t.package) == 1:
            common = "Work independently in your persistent /testbed checkout. Edit and test freely with native tools. No network or approval needed. Finish exports your checkout. Use the full issue as the specification. Verify actual behavior, case counts and possible regressions."
            guide = "You are responsible for the complete issue, including implementation, testing and delivery."
    if t.task.get("adaptive") and not t.task.get("four_views") and len(t.package) > 1:
        from .adaptive import assignment

        state["independent_question"] = assignment(t, m)
        stage = (timing or {}).get("phase", "collaboration")
        if stage == "independent":
            for k in ("assignments", "public_versions", "pending_handoffs", "active_products"):
                state.pop(k, None)
            state["next_action"] = (
                "Develop your own answer from public evidence first. Peer materials are queued. Share evidence or uncertainty when ready."
            )
        elif not route["reliable"]:
            state["next_action"] = (
                "Compare relevant findings with your evidence. Use reply_to and a disposition to report use or disagreement. Check the integrated version before relying on a result."
            )
        guide += (
            " Decide the technical approach yourself. Distinguish your new evidence from a repeat."
        )
    if route["reliable"]:
        state["delivery"] = getattr(t, "delivery", None)
        if m != t.plan["integrator"] and timing.get("phase") == "independent":
            state["delivery"] = None
        state["coordination"]["remaining_team_tokens"] = timing["remaining_team_tokens"]
        state["dependency_status"] = reliability.progress(t, m, mail)
        state["waiting_for"] = waiting(t, m)
        if state["waiting_for"]:
            guide += " The listed input is still missing. Handle incoming materials or independent work now. Do not claim completion of the dependent work."
        if state.get("independent_question", {}).get("required_reports"):
            guide += " Send required reports to all listed required_reports recipients first."
        if timing.get("owner_window"):
            guide += " Final owner window. Decide whether to finish the current version now. Another request may not fit."
    if t.task.get("panel3562"):
        from .compact import project

        route["aligned"] = True
        guide = project(t, m, state, guide)
    if t.task.get("evidence_arm"):
        from .independence import project as project_private

        guide = project_private(t, m, route, state, guide)
    if t.task.get("four_views"):
        from .delegation import dispatch

        dispatch(t, m, route, state)
        if t.task.get("structured"):
            from .structured import worker_state

            route["structured"] = True
            if t.task.get("pool"):
                from .pool import worker_view
                from .pool import INDEPENDENT
                from .stage_prompt import project as phase_view

                guide = worker_view(t, m, state, mail)
                guide = phase_view(
                    t, m, state, guide, bool(route.get("independent_gate")), INDEPENDENT
                )
                route["audit_phase"] = state.pop("work_phase")
                if m == "A":
                    route["persistent_role"] = (
                        INDEPENDENT
                        + " You own implementation, integration, verification and submission. Peer review is optional."
                    )
            else:
                guide = worker_state(t, m, state, mail)
            if t.task.get("product_review"):
                from .work_product import WORKER

                guide += " " + WORKER
    if t.task.get("work_gap") and not t.task.get("graph_focus"):
        from .evidence import recent_verification

        latest = recent_verification(t, m)
        if latest:
            state["last_verification"] = latest
    if t.task.get("graph_focus"):
        from .closure import compile_view

        guide = compile_view(t, m, state, route, mail)
    elif t.task.get("pool") == "S":
        # Use the SDK system prompt and shared execution contract, without team strategy.
        guide = ""
        route["persistent_role"] = "You own the issue and delivery."
        route["solo_baseline"] = True
        for key in list(state):
            if key not in {
                "assignment",
                "owner_progress",
                "you",
                "integrator",
                "current_tree",
                "organization_version",
                "coordination",
                "assignment_id",
                "last_verification",
                "work_package",
            }:
                state.pop(key)
        state["assignment"] = dict(state["assignment"])
    if t.task.get("recovery_v385") and m == t.plan["integrator"]:
        from .import_probe import feedback
        health = feedback(t)
        if health:
            state["candidate_health"] = health
    if t.task.get("receipts386"):
        from .run_evidence import inject
        inject(t, m, state)
        if t.task.get("gap387") and m!="A":
            from .independence import private as is_private
            from .investigation import feed
            if not is_private(t,m):
                state["new_peer_activity"]=feed(t,m)
    route["context"] = "\n".join((header, common, json.dumps(state), guide))
    route["reply_authors"].update(
        {x["id"]: x["author"] for x in mail if x["author"] in route["direct"]}
    )
    route["reply_ids"] = list(route["reply_authors"])
    req = dict(
        peers=route["direct"],
        routing=route,
        mail=mail,
        integrator=t.plan["integrator"],
        capture=True,
        notice=notice,
    )
    if route.get("evidence_arm"):
        route["considered_ids"].extend(x["id"] for x in mail)
        if "failed_items" in route:
            ids = list(dict.fromkeys(route["pending_ids"] + [x["id"] for x in mail]))
            ids = [
                f
                for f in ids
                if f not in route["resolved_ids"]
                and sum(f in row for row in route["failed_items"]) < 2
            ]
            route["pending_ids"] = ids
            route["prior_errors"] = max(
                (sum(f in row for row in route["failed_items"]) for f in ids), default=0
            )
            if ids:
                state["pending_comparison"] = ids
                route["context"] = "\n".join(
                    (
                        header,
                        common,
                        json.dumps(state),
                        guide
                        + " Optionally use assess_finding once per item. Put only an exact pending ID in finding. You may continue or finish without recording.",
                    )
                )
    calls = []
    snapshots = []
    timed = t.task.get("contract_v354")
    turn_start = time.monotonic()

    later_seen = {}
    attachments_seen = {}
    presented_inputs = {}
    readable_inputs = {}
    access = []
    graph_requests = []
    reviews_read = []

    visible_ids = set()

    def invoke(member, wire):
        if route["reliable"] and wire.get("tools"):
            from .runtime_contract import check_surface

            delivered = check_surface(wire)
            if t.task.get("pool"):
                from .stage_prompt import visible
                visible_ids.update(visible(wire))
            if t.task.get("structured"):
                local = json.loads(wire["messages"][-2]["content"].split("\n", 1)[1])
                access.append(
                    dict(
                        actor=m,
                        version=t.graph_version,
                        work=t.package[m],
                        before=t.current[m],
                        independent=bool(route.get("independent_gate")),
                        inputs=list(delivered.get("assigned_inputs", {})),
                        review_targets=local.get("review_targets", {}),
                        patches=list(local.get("received_patches", {})),
                        peer_reviews=[x["id"] for x in delivered.get("version_reviews", [])],
                        mail=[x["id"] for x in mail],
                        tools=delivered["capabilities"],
                    )
                )
                if route.get("independent_gate") and any(
                    access[-1][k]
                    for k in (
                        "inputs",
                        "review_targets",
                        "patches",
                        "peer_reviews",
                        "mail",
                    )
                ):
                    raise ValueError("private access drift")
            if route.get("independent_gate") and (
                delivered.get("version_reviews")
                or delivered.get("active_products")
                or mail
                or delivered["capabilities"]["share"]
            ):
                raise ValueError("early peer exposure")
            if t.task.get("four_views"):
                expected = t.plan["work"][m]
                if t.task.get("pool"):
                    from .pool import assignment_view

                    expected = assignment_view(t, m)
                if delivered.get("assignment") != expected:
                    raise ValueError("stale work item")
                presented_inputs.update(delivered.get("assigned_inputs", {}))
            reviews_read.extend(x["id"] for x in delivered.get("version_reviews", []))
            if timed and delivered["coordination"].get("peer_activity", []) != (timing or {}).get(
                "peer_activity", []
            ):
                raise ValueError("missing peer activity in final worker request")
            if delivered["you"] != m or delivered["organization_version"] != t.graph_version:
                raise ValueError("stale member assignment")
        if timed:
            from .decision_contract import ticket

            info = ticket(t, wire, "worker" if wire.get("tools") else "summary")
            start = time.monotonic()
        if t.task.get("pool"):
            from .stage_prompt import trace

            wire["_audit"] = (
                trace(t, member, wire, "worker", delivered)
                if wire.get("tools")
                else trace(t, member, wire, "summary")
            )
            if wire.get("tools"):
                wire["_audit"]["phase"] = route["audit_phase"]
        ans = model(member, wire)
        if timed and not ans.get("stop"):
            snapshots.append(dict(**info, request=ans["id"], elapsed=time.monotonic() - start))
        if not ans.get("stop") and wire.get("tools"):
            if route["reliable"] or wire["messages"][-1].get("content") == route["context"]:
                graph_requests.append(ans["id"])
                # A condensed SDK can drop a peer message yet still expose its
                # verified attachment in LOCAL WORKSPACE. Track these separately.
                if t.task.get("flow"):
                    local = wire["messages"][-2].get("content")
                    if isinstance(local, str) and local.startswith("LOCAL WORKSPACE\n"):
                        if t.task.get("four_views"):
                            readable_inputs.update(
                                json.loads(local.split("\n", 1)[1]).get("review_targets", {})
                            )
                        for fid, info in (
                            json.loads(local.split("\n", 1)[1]).get("received_patches", {}).items()
                        ):
                            if info.get("file") and fid in route["permitted"]:
                                attachments_seen.setdefault(fid, ans["id"])
            # A condenser may defer presentation beyond the SDK enqueue turn.
            for f, x in t.messages.items():
                if x["seen"] or x["recipient"] != member or "verbatim" not in x:
                    continue
                marker = (
                    f"[Finding {f} from {x['author']}, source tree {x['tree']}] Peer claim, check before use. "
                    + x["verbatim"]
                )
                for msg in wire["messages"]:
                    if msg["role"] != "user":
                        continue
                    v = msg["content"]
                    if marker in (
                        v
                        if isinstance(v, str)
                        else "".join(o.get("text", "") for o in v if isinstance(o, dict))
                    ):
                        later_seen.setdefault(f, ans["id"])
                        break
            for item in ans["choices"][0]["message"].get("tool_calls") or []:
                f = item["function"]
                try:
                    args = json.loads(f["arguments"])
                except (TypeError, ValueError):
                    args = {}
                calls.append((f["name"], args if isinstance(args, dict) else {}))
        return ans

    r = capture_turn(actor, req, invoke)
    if t.task.get("incident_response") and r["status"] == "stuck":
        r["stall_detail"] = dict(
            requested_tools=[str(name)[:48] for name, _ in calls[-6:]],
            empty_arguments=sum(not args for _, args in calls),
        )
    if set(r.get("interventions", ())) & {
        "terminal_poll",
        "terminal_interrupt",
        "terminal_requested_input",
    }:
        calls.clear()
    if t.task.get("pool") and len(calls) == 1 and calls[0][0] == "terminal":
        from .pool_feedback import search_miss

        r["search_miss"] = search_miss(calls[0][1].get("command"), r)
    if t.task.get("structured"):
        r["visible_evidence_ids"]=sorted(visible_ids)
        r["access"] = [dict(x, request=req) for x, req in zip(access, graph_requests)]
    r["final_choice"] = route["final_choice"]
    r["offered_ids"] = route.get("pending_ids", [])
    if t.task.get("adaptive"):
        r.update(
            phase=(timing or {}).get("phase", "solo"),
            presented_focus=[x["id"] for x in (timing or {}).get("selected_events", [])],
            presented_mail=list(r["visible"]),
        )
    r["attachments_seen"] = attachments_seen
    r["reviews_read"] = reviews_read if graph_requests else []
    if timed:
        r["snapshots"] = snapshots
        r["turn_seconds"] = time.monotonic() - turn_start
        r["feed"] = timing.get("peer_activity", []) if timing else []
    if t.task.get("flow") and len(calls) == 1 and len(r["actions"]) == 1:
        tool, args = calls[0]
        if (
            tool == "file_editor"
            and args.get("command") == "view"
            and isinstance(args.get("path"), str)
            and r["actions"][0].get("tool") == "file_editor"
        ):
            r["view_attempt"] = args["path"].removeprefix(t.task.get("checkout_dir","/testbed")+"/")[:300]
    if t.task.get("gap_assignment") and route.get("independent_gate"):
        r["inspection_inputs"] = [(name,args.get("command","")) for name,args in calls
                                  if name in ("file_editor","terminal")]
    for f, call in later_seen.items():
        if f not in r["received"]:
            r["visible"].setdefault(f, call)
    if t.task.get("four_views"):
        r.update(presented_inputs=list(presented_inputs), readable_inputs=readable_inputs)
    r.update(
        graph_request=graph_requests[-1] if graph_requests else None, graph_version=t.graph_version
    )
    if t.task.get("unified") and graph_requests:
        r["shown_checks"] = [
            x["event"]
            for rs in (timing or {}).get("automatic_peer_checks", {}).values()
            for x in rs
        ]
    r["sent"] = sum(x.get("mode", "explicit") == "explicit" for x in r["outbox"])
    r["explicit_finish"] = any(name == "finish" for name, _ in calls)
    if t.task.get("panel3562"):
        r["explicit_finish"] = r["explicit_finish"] and r["finish_seen"]
    r["apply_digest"] = None
    r["tests"] = 0
    # A success claim alone cannot establish adoption or validation. Count only
    # a simple, completed command with unambiguous local evidence.
    if (
        len(calls) == len(r["actions"]) == 1
        and calls[0][0] == "terminal"
        and r["actions"][0].get("exit_code") == 0
    ):
        cmd = str(calls[0][1].get("command", "")).strip().removeprefix("cd /testbed && ").strip()
        r["apply_digest"] = applied_snapshot(cmd)
        if r.get("check") and r["check"]["status"] == "passed":
            r["tests"] = r["check"]["tests"]
    if (
        r.get("check")
        and r["check"].get("method") in ("run", "compare")
        and r["check"]["status"] == "passed"
    ):
        r["tests"] = r["check"]["tests"]
    return r


def harvest(jobs, actors, overlap):
    """Keep one in-flight step per member. Never change roster or export across a pending step."""
    if overlap and len(jobs) > 1:
        pending = set(jobs.values())
        while pending:
            _, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
            ready = {m for m, f in jobs.items() if f not in pending}
            if not ready:
                continue
            if any(jobs[m].result()["status"] != "paused" for m in ready):
                break
            if all(getattr(actors[m], "testing", False) for m in jobs if m not in ready):
                return {m: jobs.pop(m).result() for m in list(jobs) if m in ready}
    wait(jobs.values())
    return {m: jobs.pop(m).result() for m in list(jobs)}


def resume(t, states, mail, model, folder, option=None, *, factory=Actor, coordinator=None):
    """Use fresh private SDK workspaces or restore a complete inter-turn checkpoint."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / "patches").mkdir()
    flow = t.task.get("flow", False)
    reliable = bool(t.task.get("reliable"))
    fresh = states is None
    if fresh:
        t.clock = time.time()
        if t.task.get("four_views"):
            if t.task.get("pool"):
                from .pool import opening
            else:
                from .delegation import opening

            opening(t)
        else:
            from .graph_window import initialize

            initialize(t, model, t.task["arm"])
        states = {}
    if not fresh and not set(t.package) <= set(states):
        raise ValueError("missing actor state")
    if flow and not fresh:
        for state in states.values():
            store(folder, state["candidate"])
            for prior in state.get("prior_candidates", []):
                store(folder, prior)
    lead = t.plan["integrator"]
    if t.task.get("panel3562"):
        model.delivery_owner = lead
        model.delivery_floor = 2 * reliability.TURN
    t.clock = time.time()
    start = len(t.events)
    t.emit("resume", "controller", lead, remaining=model.remaining)
    # A restored, unchanged checkout keeps its last delivery/validation state.
    # A new owner or changed version must never inherit that state.
    prior = getattr(t, "delivery", None) or {}
    if reliable and (fresh or not t.task.get("pool") or prior.get("owner") != lead
                     or prior.get("tree") != t.current[lead] or not prior.get("state")):
        reliability.lifecycle(t, "ACTIVE")
    if coordinator:
        coordinator.start(t, option, model.remaining)
    elif option:
        dims = apply(t, alternatives(t, model.remaining)[option])
        if not dims:
            raise ValueError("structural change required")
    inbox = defaultdict(list)
    for item in mail:
        t.messages[item["id"]]["verbatim"] = item["message"]
        inbox[item["recipient"]].append(item)

    def save():
        if t.task.get("evidence_arm") or t.task.get("four_views"):
            from .independence import journal

            journal(folder, t)
        tmp = folder / "timeline.tmp"
        tmp.write_text(json.dumps(t.events))
        tmp.replace(folder / "timeline.json")

    def dispatch(m):
        ctx = coordinator.context(before, m, left) if coordinator else None
        if t.task.get("evidence_arm") in ("B1", "B2", "pair"):
            from .independence import private

            if private(before, m):
                locked = dict(phase="independent", remaining_team_tokens=left)
                if m == before.plan["integrator"]:
                    locked["delivery_phase"] = (
                        "last_opportunity" if left <= 2 * reliability.TURN else "working"
                    )
                return [], locked
        if t.task.get("adaptive"):
            from .adaptive import independent

            if (
                not t.task.get("four_views")
                and independent(before, m)
                and t.task.get("evidence_arm") not in ("B1", "B2", "pair")
                and not (
                    reliable
                    and (reliability.protect(before, left) or (inbox.get(m) and waiting(before, m)))
                )
                and not notices.get(m)
                and not t.closed
                and left > t.turnaround(list(t.package))
            ):
                ctx = {
                    k: ctx[k]
                    for k in ("convention", "your_last_observation", "remaining_team_tokens")
                    if k in ctx
                }
                ctx["phase"] = "independent"
                if t.task.get("panel3562") and m == before.plan["integrator"]:
                    ctx["delivery_phase"] = "working"
                return [], ctx
            ctx["phase"] = "collaboration" if len(t.package) > 1 else "solo"
        if t.task.get("contract_v354"):
            from .coordination_evidence import feed, candidate

            ctx["peer_activity"] = feed(before, m)
            if t.task.get("four_views"):
                from .delegation import filter_inputs

                ctx["peer_activity"], _ = filter_inputs(before, m, ctx["peer_activity"], "finding")
            # The delta carries the initial presentation. Keep later adoption state separately.
            fresh_ids = {x["finding"] for x in ctx["peer_activity"]}
            if "activity" in ctx:
                ctx["activity"]["transfers"] = [
                    row
                    for row in ctx["activity"]["transfers"]
                    if row["id"] not in fresh_ids or row["applied"] or row["reported_use"]
                ]
            if m == before.plan["integrator"]:
                ctx["export_state"] = candidate(before, m)
        if reliable:
            ctx["owner_window"] = m == before.plan["integrator"] and reliability.protect(
                before, left
            )
        if t.task.get("trial356") and m == before.plan["integrator"]:
            ctx["delivery_phase"] = (
                "last_opportunity"
                if left <= 2 * reliability.TURN - (22000 if t.task.get("core387") else 0)
                else "owner_review"
                if ctx["owner_window"]
                else "working"
            )
        mail = inbox.pop(m, [])
        if t.task.get("four_views"):
            from .delegation import filter_inputs

            mail, held = filter_inputs(before, m, mail, "id")
            if held:
                inbox[m] = held
        if t.task.get("graph_focus") and m != "A":
            from .closure import bindings

            allowed = bindings(before, m)
            mail, held = (
                [x for x in mail if x["id"] in allowed],
                [x for x in mail if x["id"] not in allowed],
            )
            if held:
                inbox.setdefault(m, []).extend(held)
            ctx["peer_activity"] = [
                x for x in ctx.get("peer_activity", []) if x["finding"] in allowed
            ]
        return mail, ctx

    actors = {}
    import_cache = {}
    notices = getattr(coordinator, "restored_notices", {})
    windows = getattr(coordinator, "restored_windows", set())
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(4))

        def create(m):
            a = factory(t.task, m, True, folder, model.model)
            stack.callback(a.close)
            if m in states:
                state = states[m]
                a.send({"restore": state})
                if a.read(120) != dict(restored=t.current[m], events=len(state["events"])):
                    raise ValueError("resume mismatch")
            return a

        if reliable:
            coordinator.provision = create
            if t.task.get("pool"):
                coordinator.folder = folder
        futures = {m: pool.submit(create, m) for m in t.package}

        wait(futures.values())
        for m, f in futures.items():
            actors[m] = f.result()
        jobs = {}
        adaptive = bool(t.task.get("verification"))
        while True:
            if t.task.get("pool") and not jobs:
                # The prior clean file is consumed before any new external operation.
                boundary = folder / "boundary.json"
                if boundary.exists():
                    boundary.replace(folder / "inflight.json")
            if adaptive and not jobs and coordinator and not t.queue:
                if t.task.get("unified"):
                    coordinator.runtime = (actors, inbox, notices, windows)
                was_idle = getattr(t, "partner_idle", False)
                applied = coordinator.assess(t, model)
                if was_idle and not t.partner_idle:
                    notices["B"] = (
                        "A new assignment is active. Review the current objective and version before continuing."
                    )
                if getattr(t, "partner_finishing", False):
                    t.partner_finishing = False
                    if applied in ("REASSIGN", "REVISE", "WAIT", "ROUTE"):
                        notices["B"] = (
                            "A new assignment is active. Check the latest question and return the requested evidence."
                        )
                    elif "B" in t.package and t.task.get("team_review"):
                        from .team_review import park

                        park(t, "voluntary_finish")
                    elif "B" in t.package:
                        t.closed.add("B")
                        t.emit("session_end", "B", status="finished")
                        t.graph(deactivate(t.plan, t.closed), t.graph_version + 1)
                lead = t.plan["integrator"]
                for m in t.package:
                    if m not in actors:
                        actors[m] = create(m)
            if flow and not jobs:
                t.registry.route(t, folder, inbox)
            if (
                not jobs
                and t.task.get("four_views")
                and t.task.get("save_revision")
                and not (folder / "boundary.json").exists()
                and not getattr(t, "saved_revision", False)
                and any(e["event_type"] == "partner_reassigned" for e in t.events)
            ):
                from .organization import checkpoint

                t.saved_revision = True
                checkpoint(t, actors, inbox, notices, windows, model, None, folder, [], {})
            paused_partner = False
            if t.task.get("four_views"):
                from .delegation import waiting as paused

                paused_partner = paused(t) or getattr(t, "partner_idle", False)
            t.queue = [
                m
                for m in t.queue
                if m in t.package
                and not (m == "B" and paused_partner)
                and m not in getattr(t, "parked", {})
            ]
            while flow and not reliable and t.queue and not ready(t, t.queue[0]):
                # A blocked priority is not an instruction to starve the producer.
                # Drop only this head start. Other ready members still run.
                blocked = t.queue.pop(0)
                t.emit("priority_deferred", blocked, status="blocked")
                if coordinator and coordinator.state == "TRANSITIONING":
                    coordinator.fail(t, "priority blocked by required output")
            recorded = getattr(model, "batches", None)
            if recorded and jobs:
                active = recorded[0]["launch"]
            elif jobs and (t.queue or any(f.done() for f in jobs.values())):
                active = []
            else:
                active = (
                    [t.queue[0]]
                    if t.queue
                    else [
                        m
                        for m in t.package
                        if m not in jobs
                        and m not in getattr(t, "parked", {})
                        and (reliable or ready(t, m))
                        and not (
                            m == "B" and (paused_partner or getattr(t, "partner_finishing", False))
                        )
                    ]
                )
            if reliable and reliability.protect(t, model.remaining):
                active = [] if jobs else [lead]
                if active:
                    t.queue.clear()
                    t.emit("owner_window", lead, remaining=model.remaining)
            if jobs and active:
                t.emit("parallel_during_test", "controller", waiting=list(jobs), continued=active)
            before = deepcopy(t)
            if t.queue and active:
                t.queue.pop(0)
            if timed_batch := t.task.get("contract_v354"):
                batch_start = time.monotonic()
            left = model.remaining
            if not jobs and lead in active and t.task.get("save_exchange"):
                from .independence import before_exchange

                before_exchange(t, actors, inbox, folder, left)
            if t.task.get("structured") and "B" in active:
                spec = t.plan["work"]["B"]
                model.partner_left = (
                    max(0, spec["max_tokens"] + spec["budget_start"] - sum(t.cost["B"]))
                    if "max_tokens" in spec
                    else None
                )
            dispatches = {m: dispatch(m) for m in active}
            if t.task.get("core387") and lead in dispatches:
                model.reserve_finish = dispatches[lead][1].get("delivery_phase")=="owner_review"
            if lead in dispatches and ("stuck_choice", lead) in windows:
                dispatches[lead][1]["delivery_phase"] = "last_opportunity"
            jobs.update(
                {
                    m: pool.submit(
                        worker_turn,
                        actors[m],
                        before,
                        m,
                        dispatches[m][0],
                        model,
                        notices.pop(m, None),
                        dispatches[m][1],
                    )
                    for m in active
                }
            )
            if recorded and jobs:
                batch = recorded.pop(0)
                results = {m: jobs.pop(m).result() for m in batch["complete"]}
                for member, r in results.items():
                    old = batch["complete"][member]
                    if old and (
                        old["requests"] != r["responses"]
                        or old["project_version"] != r["after"]
                        or old["tools"] != [a["tool"] for a in r["actions"]]
                    ):
                        raise RuntimeError(f"replay divergence on event {old['event_id']}")
            else:
                results = harvest(jobs, actors, adaptive and bool(active))
            t.clock = time.time()
            if timed_batch:
                t.emit(
                    "scheduler_batch",
                    "controller",
                    started_members=list(active),
                    returned=list(results),
                    pending=list(jobs),
                    duration=time.monotonic() - batch_start,
                    waiting_for_inputs={m: waiting(before, m) for m in active},
                )
            ended = set()
            for m, r in results.items():
                if r.get("final_choice"):
                    t.emit(
                        "delivery_choice",
                        m,
                        request=r["graph_request"],
                        remaining=model.remaining,
                        status="declined"
                        if "declined" in r.get("interventions", [])
                        else "finish"
                        if r["explicit_finish"]
                        else "not_submitted",
                    )
                    if not r["explicit_finish"] and r["status"] != "budget":
                        r["status"] = final_stop(r)
                if r["status"] not in ("finished", "stuck", "paused", "budget", "declined", "no_submission"):
                    raise RuntimeError(r["status"])
                if (m in states or t.task.get("unified")) and r["before"] != t.current[m]:
                    raise ValueError("workspace drift")
                if coordinator:
                    for fid in r["received"]:
                        t.emit(
                            "sdk_delivery",
                            m,
                            fid,
                            source=t.messages[fid]["sent"],
                            status="sdk_receipt",
                            tree=t.messages[fid]["tree"],
                        )
                    if t.task.get("adaptive") and r.get("graph_request"):
                        t.emit(
                            "context_presented",
                            m,
                            request=r["graph_request"],
                            visible_evidence_ids=r.get("visible_evidence_ids",[]),
                            status=r["phase"],
                            focus=r["presented_focus"],
                            mail=r["presented_mail"],
                        )
                    coordinator.record(t, m, r)
                if t.task.get("receipts386"):
                    from .run_evidence import observe
                    observe(t,m,r,folder)
                t.step(
                    dict(
                        r,
                        member=m,
                        status="finish_intent" if r["status"] == "finished" else r["status"],
                    )
                )
                t.events[t.last_action[m] - 1].update(
                    requests=r["responses"],
                    tokens=r["turn_tokens"],
                    script_commands=r.get("script_commands", []),
                    exit_codes=[a.get("exit_code") for a in r["actions"]],
                    **(
                        dict(interventions=r.get("interventions", []))
                        if t.task.get("panel3562")
                        else {}
                    ),
                )
                if t.task.get("incident_response"):
                    incident_response.record(t, m, r)
                if t.task.get("pool"):
                    from .pool_feedback import observe as observe_feedback

                    observe_feedback(t, m, r)
                if t.task.get("receipts386"):
                    from .run_evidence import record
                    record(t,m,r)
                if r.get("terminal_receipt"):
                    t.emit("terminal_test",m,source=t.last_action[m],tree=r["before"],**r["terminal_receipt"])
                for audit in r.get("public_test_audit", []):
                    t.emit("public_test_arguments", m, source=t.last_action[m], **audit)
                if t.task.get("contract_v354"):
                    from .coordination_evidence import acknowledge

                    t.events[t.last_action[m] - 1].update(
                        snapshots=r["snapshots"], turn_seconds=r["turn_seconds"]
                    )
                    acknowledge(t, m, r["feed"], r.get("graph_request"))
                if flow and r.get("view_attempt"):
                    t.emit(
                        "file_view_attempt",
                        m,
                        source=t.last_action[m],
                        path=r["view_attempt"],
                        tokens=r["turn_tokens"],
                    )
                if r["before"] != r["after"]:
                    actors[m].send({"save_point": True})
                    candidate = actors[m].read(120)["state"]["candidate"]
                    if candidate["tree"] != r["after"]:
                        raise RuntimeError("unstable snapshot")
                    store(folder, candidate)
                    if flow:
                        t.registry.create(t, m, candidate)
                        if m == lead and t.task.get("recovery_v385"):
                            from .import_probe import inspect_change
                            inspect_change(t, candidate, import_cache)
                    t.emit(
                        "private_snapshot",
                        m,
                        source=t.products[m, r["after"]],
                        digest=candidate["digest"],
                    )
                    if r["apply_digest"] == candidate["digest"] and any(
                        msg.get("matched") and msg["recipient"] == m and msg["tree"] == r["after"]
                        for msg in t.messages.values()
                    ):
                        t.receipts(m, r["after"], t.last_action[m], "adopted")
                if r["status"] != "paused":
                    ended.add(m)
            for m, r in results.items():
                if flow:
                    t.registry.record(t, m, r)
                for review_id in r.get("reviews_read", []):
                    if not any(
                        e["event_type"] == "review_presented"
                        and e["actor"] == m
                        and e["source_event"] == review_id
                        for e in t.events
                    ):
                        review = t.events[review_id - 1]
                        t.emit(
                            "review_presented",
                            m,
                            review["target"],
                            tree=review["project_version"],
                            source=review_id,
                            request=r["graph_request"],
                            status="current"
                            if review["project_version"] == r["before"]
                            else "different_version",
                        )
                if t.task.get("evidence_arm"):
                    from .independence import observe

                    observe(t, m, r)
                if reliable:
                    reliability.observe_delivery(t, m, r)
                if r["tests"] and not (
                    t.task.get("team_review") and r["after"] == t.task["base_tree"]
                ):
                    t.receipts(m, r["after"], t.last_action[m], "verified", tests=r["tests"])
                for item in r["outbox"]:
                    if m != "A" and (t.task.get("product_review") or t.task.get("pool")):
                        from .work_product import separate

                        item = separate(t, item, f"F{len(t.messages) + 1}")
                    if item.get("patch"):
                        store(folder, item)
                    fid = f"F{len(t.messages) + 1}"
                    item["details"] = dict(
                        item.get("details", {}), execution=share_status(item, t.checks.get(m, []))
                    )
                    stamped = dict(
                        item,
                        id=fid,
                        author=m,
                        workspace=t.task["instance_id"] + "/" + m,
                        organization_version=t.graph_version,
                    )
                    t.send(stamped)
                    t.events[t.messages[fid]["sent"] - 1]["execution"] = item["details"][
                        "execution"
                    ]
                    t.events[t.messages[fid]["sent"] - 1]["mode"] = item.get("mode", "explicit")
                    if coordinator:
                        sent = t.messages[fid]["sent"]
                        t.events[sent - 1]["has_patch"] = t.messages[fid]["patch"]
                        if t.task.get("unified"):
                            t.events[sent - 1]["integrator"] = lead
                    t.messages[fid]["verbatim"] = item["message"]
                    if t.task.get("pool"):
                        provenance = t.messages[fid]["provenance"]
                        # Forward only receipt metadata to the owner, never a member's private history.
                        if item["recipient"] == "A" and m != "A":
                            stamped["details"].pop("execution", None)
                            stamped["details"]["assignment_evidence"] = provenance
                    inbox[item["recipient"]].append(stamped)
            if flow:
                t.registry.route(t, folder, inbox)
            if (
                t.task.get("incident_response")
                and lead in ended
                and incident_response.resume_owner(t, results[lead], model.remaining, notices)
            ):
                # Re-enter normal scheduling, including OSA assessment, before another SDK run.
                ended.remove(lead)
                reliability.lifecycle(t, "ACTIVE")
            if t.task.get("pool"):
                from .pool import after_batch

                after_batch(t, results, ended, notices)
            # Keep the finishing partner quiescent through one owner turn. Only
            # an explicit reassignment may reopen it. Never delay an owner finish.
            if (
                t.task.get("owner_feedback")
                and t.task.get("sfd") == "D"
                and ended == {"B"}
                and results["B"]["status"] == "finished"
            ):
                t.partner_finishing = True
                ended.discard("B")
                # Do not hide a previous report already acted on in this batch.
                # If nothing is ready, a final report needs one owner request.
                from .partner_policy import ready_signals

                if t.task.get("four_views"):
                    from .delegation import signals_due

                    if t.task.get("structured"):
                        from .structured import signals

                        ready_to_decide = signals(t)
                    else:
                        ready_to_decide = signals_due(t)
                else:
                    ready_to_decide = ready_signals(coordinator, t)
                if not jobs and not ready_to_decide:
                    t.queue = [lead]
            # A returned final report can warrant another task, but never interrupt
            # an active tool or reopen a locked submission.
            if (
                t.task.get("sfd") == "D"
                and not jobs
                and ended == {"B"}
                and results["B"]["status"] == "finished"
            ):
                decision = coordinator.assess(t, model)
                if decision == "REASSIGN":
                    notices["B"] = (
                        "A new assignment is active. Review the current objective and return the requested result."
                    )
                    ended.discard("B")
                elif decision == "END_B":
                    ended.discard("B")
            # No silent retirement if a peer posted in the same parallel batch.
            if t.task.get("team_review") and ended == {"B"} and results["B"]["status"] == "stuck":
                from .team_review import park

                park(t, "stuck")
                ended.discard("B")
            for m in sorted(ended - {lead}):
                if (
                    inbox[m]
                    and not t.task.get("sfd")
                    and model.remaining >= t.turnaround([m, lead])
                    and results[m]["status"] == "finished"
                    and (m, t.current[m]) not in windows
                ):
                    windows.add((m, t.current[m]))
                    notices[m] = (
                        "Your prior finish coincided with a new message. Review it before leaving."
                    )
                    t.queue = [m, lead]
                    continue
                for msg in inbox[m]:
                    t.emit("unread_at_exit", m, msg["id"], status="abandoned")
                t.closed.add(m)
                t.emit("session_end", m, status=results[m]["status"])
            if set(t.package) & t.closed:
                t.graph(deactivate(t.plan, t.closed), t.graph_version + 1)
            if reliable and getattr(t, "delivery", {}).get("owner") != t.plan["integrator"]:
                reliability.lifecycle(t, "ACTIVE")
            if coordinator and not t.task.get("four_views"):
                coordinator.observe(t)
                coordinator.prioritize(t, model.remaining)
            if lead in ended:
                r = results[lead]
                if "plain_stop_confirmation" in r.get("interventions", []):
                    windows.add(("clarified_finish",))
                order = t.before_finish(model.remaining, record=False)
                pending_peers = [
                    a for a in t.package if a != lead and (inbox[a] or t.unpublished(a))
                ]
                order = list(dict.fromkeys(pending_peers + order))
                if t.task.get("four_views"):
                    order = []
                elif coordinator:
                    order = coordinator.finish(t, order)
                    if coordinator.new_evidence:
                        order = list(
                            dict.fromkeys(
                                [*coordinator.new_evidence, *(m for m in order if m != lead), lead]
                            )
                        )
                if (
                    reliable
                    and reliability.protect(t, model.remaining)
                    and r["status"] == "finished"
                ):
                    order = []
                if order and lead not in order:
                    order.append(lead)
                if order and t.turnaround(order) > model.remaining:
                    t.emit(
                        "finish_window",
                        lead,
                        status="abandoned",
                        required=t.turnaround(order),
                        remaining=model.remaining,
                    )
                    order = []
                key = (lead, t.current[lead])
                clarify = bool(
                    t.task.get("contract_v354")
                    and r["status"] == "finished"
                    and not r["explicit_finish"]
                    and ("clarified_finish",) not in windows
                    and model.remaining >= t.turnaround([lead])
                )
                stuck_choice = (
                    r["status"] == "stuck"
                    and getattr(model, "delivery_guard", False)
                    and t.task.get("sfd")
                    and not r.get("final_choice")
                    and ("stuck_choice", lead) not in windows
                    and t.current[lead] != t.task["base_tree"]
                    and model.remaining >= reliability.TURN
                )
                if stuck_choice:
                    windows.add(("stuck_choice", lead))
                    t.emit("stuck_review", lead, remaining=model.remaining, status="reserved")
                if clarify:
                    windows.add(("clarified_finish",))
                    if not order:
                        order = [lead]
                late_mail = bool(inbox[lead]) and ("late_mail", *key) not in windows
                if (
                    late_mail
                    and key in windows
                    and model.remaining >= t.turnaround([lead])
                    and not (coordinator and coordinator.new_evidence)
                ):
                    order = [lead]
                    windows.add(("late_mail", *key))
                remind = bool(
                    t.task.get("work_gap")
                    and r["status"] == "finished"
                    and r["explicit_finish"]
                    and t.current[lead] == t.task["base_tree"]
                    and not r.get("final_choice")
                    and ("empty_reminder", lead) not in windows
                    and model.remaining >= max(reliability.TURN, t.turnaround([lead]))
                )
                if remind:
                    windows.add(("empty_reminder", lead))
                    t.emit(
                        "empty_finish_reminder",
                        lead,
                        tree=t.current[lead],
                        remaining=model.remaining,
                    )
                if t.task.get("panel3562"):
                    # A single, confirmed owner finish seals this tree across all arms.
                    order = [lead] if clarify or remind or stuck_choice else []
                    if r["explicit_finish"] and not remind:
                        t.emit("owner_seal", lead, tree=t.current[lead], unread=len(inbox[lead]))
                if (
                    (r["status"] == "finished" or stuck_choice)
                    and order
                    and (
                        stuck_choice
                        or key not in windows
                        or clarify
                        or remind
                        or late_mail
                        or (coordinator and coordinator.new_evidence)
                    )
                ):
                    windows.add(key)
                    if reliable:
                        reliability.lifecycle(t, "FINISH_REVIEW")
                    t.emit(
                        "finish_window",
                        lead,
                        status="reserved",
                        order=order.copy(),
                        estimate=t.turnaround(order),
                    )
                    t.queue = order
                    for m in order:
                        notices[m] = (
                            "A finish was requested. Report any pending version-specific evidence to the integrator now."
                            if m != lead
                            else "The SDK stopped a repeated action loop. Do not retry the action. Decide whether to submit your current checkout with finish or decline in plain text."
                            if stuck_choice
                            else "Your checkout has no changes from the original. The requested behavior is unconfirmed. Continue if work remains, or explain why no change is needed and call finish again. No approval required."
                            if remind
                            else "Your text did not submit. Check the candidate and call finish explicitly when ready."
                            if clarify
                            else "Review outstanding handoffs and decide whether to finish again."
                        )
                else:
                    if order:
                        t.emit("unresolved_at_export", lead, status="abandoned", order=order)
                    if coordinator and not t.task.get("four_views"):
                        coordinator.fail(t, "export before execution")
                    if reliable:
                        reliability.lifecycle(
                            t, "EXPORTING" if t.task.get("contract_v354") else "FINALIZING"
                        )
                    final = actors[lead].export()
                    if final["tree"] != t.current[lead]:
                        raise ValueError("export drift")
                    raw = store(folder, final)
                    if flow:
                        t.registry.checkpoint(
                            t,
                            "final_candidate",
                            lead,
                            digest=final["digest"],
                            empty=not bool(raw),
                            explicit_finish=r["explicit_finish"],
                        )
                    report = dict(
                        finished=r["status"] == "finished",
                        **({"empty_candidate": not bool(raw)} if t.task.get("team_review") else {}),
                        explicit_finish=r["explicit_finish"],
                        termination=r["status"],
                        tree=final["tree"],
                        digest=final["digest"],
                        tokens=model.used,
                        branch_events=len(t.events) - start,
                        unread=[k for k, v in t.messages.items() if not v["seen"]],
                    )
                    t.emit("export", lead, status=r["status"], digest=final["digest"])
                    if reliable:
                        if "declined" in r.get("interventions", []):
                            report["declined"] = True
                        report["sdk_finished"] = report["finished"]
                        report["delivery_status"] = reliability.final_state(report)
                        report["finished"] = report["delivery_status"] == "DELIVERED"
                        reliability.lifecycle(t, report["delivery_status"], digest=final["digest"])
                    if coordinator:
                        report["branch_events"] = len(t.events) - start
                    (folder / "prediction.json").write_text(
                        json.dumps(
                            dict(
                                instance_id=t.task["instance_id"],
                                model_name_or_path="native-flow"
                                if flow
                                else "native-v344"
                                if t.task.get("unified")
                                else "native-v342"
                                if adaptive
                                else "native-v340",
                                model_patch=raw.decode("utf-8", "surrogateescape"),
                            )
                        )
                    )
                    save()
                    return report
            save()
            if t.task.get("pool") and not jobs:
                from .pool import save_team

                save_team(t, actors, inbox, notices, windows, model, folder)
