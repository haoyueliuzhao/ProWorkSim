"""Event-sourced, version-specific native team state. No content from private workspaces."""

from copy import deepcopy
from collections import defaultdict
import json
from .coordination import OUTPUTS, view, edges
from .evidence import latest_checks


class Timeline:
    def __init__(self, task):
        self.task = task
        if task.get("flow"):
            from .artifacts import Registry

            self.registry = Registry()
        self.plan = None
        self.current = {}
        self.graph_version = 0
        self.clock = 0
        self.events = []
        self.work = {}
        self.package = {}
        self.messages = {}
        self.last_action = {}
        self.cost = defaultdict(list)
        self.checks = defaultdict(list)
        self.products = {}
        self.suspended = set()
        self.closed = set()
        self.handoff = None
        self.queue = []

    def emit(
        self,
        kind,
        actor,
        target=None,
        *,
        tree=None,
        source=None,
        status="observed",
        at=None,
        package=None,
        **extra,
    ):
        key = package or self.package.get(actor)
        record = dict(
            event_id=len(self.events) + 1,
            event_type=kind,
            actor=actor,
            target=target,
            event_time=self.clock if at is None else at,
            observed_time=self.clock,
            effective_time=self.clock if status not in ("pending", "blocked") else None,
            organization_version=self.graph_version,
            project_version=tree or self.current.get(actor),
            work_package=key,
            source_event=source,
            status=status,
            **extra,
        )
        if record["event_time"] > self.clock or (source and not 0 < source < record["event_id"]):
            raise ValueError("Invalid event order")
        self.events.append(record)
        return record["event_id"]

    def graph(self, plan, version):
        old = set(self.package)
        self.graph_version = version
        self.plan = deepcopy(plan)
        for p in plan["team"]:
            m = p["member"]
            old.discard(m)
            self.current.setdefault(m, self.task["base_tree"])
            prev = self.package.get(m)
            assignment = dict(
                role=p["role"],
                requirements=p["scope"] or list(self.task["requirements"]),
                check=p["check"],
            )
            if plan.get("flow"):
                assignment.update(deliver_to=p["deliver_to"], needs=p["needs"])
            if "angle" in p:
                assignment["angle"] = p["angle"]
            if self.task.get("four_views"):
                assignment["definition"] = self.plan["work"][m]
            if prev and all(self.work[prev][k] == v for k, v in assignment.items()):
                continue
            if prev:
                self.end_work(m, "superseded")
            key = f"P{len(self.work) + 1}"
            self.package[m] = key
            self.work[key] = dict(
                **assignment,
                owner=m,
                expected=plan["work"][m]["expected_output"]
                if "work" in plan
                else OUTPUTS[p["role"]],
                status="assigned",
                tree=self.current[m],
                reports=[],
            )
            if self.task.get("four_views"):
                self.emit(
                    "assigned",
                    m,
                    key,
                    definition=deepcopy(assignment["definition"]),
                    predecessor=prev,
                )
            else:
                self.emit("assigned", m, key)
        for m in sorted(old):
            self.end_work(m, "abandoned" if m in self.closed else "suspended")
        source = "OSA"
        if self.task.get("panel3562") and (
            version > 1
            or self.task["panel3562"] in ("A0", "A1")
            or any(e["event_type"] == "opening_fallback" for e in self.events)
        ):
            source = "controller"
        if (
            self.task.get("sfd")
            and self.events
            and self.events[-1]["event_type"] == "partner_decision"
        ):
            source = "OSA"
        self.emit(
            "organization",
            source,
            plan["integrator"],
            status="active",
            **({"bindings": dict(self.package)} if self.task.get("four_views") else {}),
        )

    def end_work(self, m, status):
        key = self.package[m]
        if self.work[key]["status"] != "closed":
            self.work[key]["status"] = status
            self.emit(status, m, key)
        del self.package[m]

    def step(self, e):
        m = e["member"]
        if self.current[m] != e["before"]:
            raise ValueError("tree discontinuity")
        key = self.package[m]
        w = self.work[key]
        if w["status"] == "assigned":
            w["status"] = "started"
            self.emit("started", m, key)
        self.cost[m].append(e["turn_tokens"])
        for fid, call in e["visible"].items():
            self.seen(fid, m, call)
        self.last_action[m] = self.emit(
            "action",
            m,
            tree=e["after"],
            tools=[a["tool"] for a in e["actions"]],
            status=e["status"],
        )
        if e.get("check"):
            check = e["check"]
            if check["tree"] != e["before"]:
                raise ValueError("foreign check")
            marker = self.emit(
                "check_result",
                m,
                tree=check["tree"],
                source=self.last_action[m],
                status=check["status"],
                runner=check["runner"],
                tests=check["tests"],
                method=check.get("method"),
                **({"test_run":check["test_run"]} if check.get("test_run") else {}),
                test_target=check.get("target"),
                requirement_scope=list(
                    w.get("definition", {}).get("requirement_refs") or w["requirements"]
                ),
                probe_blob=check.get("probe_blob"),
                intended_requirement=check.get("intended_requirement"),
                **({"import_issue": check["import_issue"]} if check.get("import_issue") else {}),
                **({"probe_failure": check["probe_failure"]} if check.get("probe_failure") else {}),
                **({"available": check["available"]} if check.get("available") else {}),
                reference=check.get("reference"),
                **({"load_failure": check["load_failure"]} if check.get("load_failure") else {}),
                errors=check.get("errors"),
                failures=check.get("failures"),
                exit_code=check["exit_code"],
                invocation=check.get("invocation"),
                **({"terminal_busy": True} if check.get("terminal_busy") else {}),
            )
            self.checks[m].append(dict(check, event=marker))
            if check["status"] == "failed" and w["status"] == "verified":
                w["status"] = "check_failed"
        if e["before"] != e["after"]:
            if w["status"] == "closed":
                self.emit("reopened", m, source=self.last_action[m])
            self.current[m] = e["after"]
            w.update(tree=e["after"], status="produced")
            self.products[m, e["after"]] = self.emit("produced", m, source=self.last_action[m])
            for fid, msg in self.messages.items():
                if (
                    msg["recipient"] == m
                    and msg["seen"]
                    and msg["patch"]
                    and msg["tree"] == e["after"]
                ):
                    msg["matched"] = self.emit(
                        "tree_match", m, fid, source=msg["seen"], action=self.last_action[m]
                    )
        if e.get("share_attempts", 0) > e.get("sent", 0):
            self.emit("attempt_not_sent", m, status="rejected")
        if e["status"] == "finished":
            self.closed.add(m)
            self.emit("session_end", m, status="finished")

    def send(self, e):
        fid = e["id"]
        m = e["author"]
        dest = e["recipient"]
        allowed = (m, dest) in edges(self.plan)
        if self.task.get("evidence_arm") and e.get("mode") == "checkpoint" and e.get("patch"):
            from .independence import routes

            allowed = allowed or (m in self.package and dest in routes(self, m, []))
        if self.task.get("pool") and e.get("mode") == "pool_route":
            allowed = m != dest and dest in self.package and m in self.package
        if not allowed or fid in self.messages:
            raise ValueError("Invalid route")
        origin = (
            self.messages[e["origin_finding"]]
            if e.get("mode") == "pool_route" and "origin_finding" in e
            else None
        )
        if origin and (origin["tree"] != e["tree"] or origin["author"] != m):
            raise ValueError("forwarded report origin mismatch")
        key = origin["package"] if origin else self.package[m]
        w = self.work[key]
        details = e.get("details", {})
        ref = details.get("requirement")
        reqs = [ref] if ref in self.task["requirements"] else w["requirements"]
        patch = bool(e.get("digest") and e["tree"] != self.task["base_tree"])
        event = self.emit(
            "send",
            m,
            dest,
            tree=e["tree"],
            at=e["sent_at"],
            source=self.products.get((m, e["tree"])),
            status="pending",
            finding=fid,
        )
        self.messages[fid] = dict(
            author=m,
            recipient=dest,
            tree=e["tree"],
            patch=patch,
            digest=e.get("digest") if patch else None,
            package=key,
            requirements=reqs,
            binding="explicit" if ref in self.task["requirements"] else "assigned_scope_only",
            sent=event,
            seen=None,
            claim=e["message"][:500],
            evidence_claim=str(details.get("evidence", ""))[:300],
            execution=details.get("execution"),
            claimed_version=details.get("claimed_version"),
        )
        if self.task.get("pool"):
            from .stage_prompt import provenance

            link = (
                origin["provenance"]
                if origin
                else provenance(self, m, key, e["tree"], details.get("claimed_version"))
            )
            self.messages[fid]["provenance"] = link
            self.events[event - 1].update(
                provenance=link, origin_finding=e.get("origin_finding"), work_package=key
            )
        if self.task.get("four_views"):
            self.events[event - 1].update(
                claim=e["message"][:500],
                evidence_claim=self.messages[fid]["evidence_claim"],
                **(
                    {"confidence": details.get("confidence"), "requirement_refs": reqs}
                    if self.task.get("structured")
                    else {}
                ),
                has_patch=patch,
            )
            basis = details.get("basis_event")
            if (
                details.get("adjustment")
                and isinstance(basis, int)
                and 0 < basis < event
                and self.events[basis - 1]["actor"] == m
                and self.events[basis - 1]["event_type"]
                in {"action", "check_result", "artifact_review"}
            ):
                self.events[event - 1]["basis_event"] = basis
                self.emit(
                    "adjustment_request",
                    m,
                    dest,
                    source=event,
                    status="proposed",
                    problem=e["message"][:500],
                    request=details["adjustment"],
                    basis=basis,
                )
        if not origin:
            w["reports"].append(fid)
        if self.task.get("flow"):
            self.registry.register(self, fid, e)
            if self.task.get("pool") and (dest != "A" or e.get("mode") == "pool_route"):
                self.emit(
                    "pool_input",
                    dest,
                    fid,
                    source=event,
                    status="dispatched",
                    assignment=self.package[dest],
                    tree=e["tree"],
                )
        if self.task.get("panel3562"):
            from .compact import record_request

            record_request(self, fid, details)
        reply = details.get("reply_to")
        prior = self.messages.get(reply)
        if prior and prior["seen"] and (prior["author"], prior["recipient"]) == (dest, m):
            if self.task.get("flow") and details.get("disposition") == "adopted":
                prior["reported_use"] = event
            self.events[event - 1]["reply_to"] = reply
            self.emit(
                "reported_reply",
                m,
                reply,
                source=prior["seen"],
                status="claim",
                disposition=details.get("disposition"),
            )

    def seen(self, fid, m, request):
        msg = self.messages[fid]
        if not request or msg["recipient"] != m:
            raise ValueError("missing presentation proof")
        if not msg["seen"]:
            msg["seen"] = self.emit(
                "presented", m, fid, tree=msg["tree"], source=msg["sent"], request=request
            )
            if (
                msg["patch"]
                and msg["tree"] == self.work[msg["package"]]["tree"]
                and self.work[msg["package"]]["status"] == "produced"
            ):
                self.work[msg["package"]]["status"] = "delivered"

    def pending(self, m):
        return [
            f
            for f, v in self.messages.items()
            if m in (v["recipient"], v["author"])
            and not v["seen"]
            and not (v.get("file_seen") and not v.get("report"))
        ]

    def unpublished(self, m):
        t = self.current[m]
        return t != self.task["base_tree"] and not any(
            (x["author"] == m or (self.task.get("verification") and x["recipient"] == m))
            and x["patch"]
            and x["tree"] == t
            and x["seen"]
            for x in self.messages.values()
        )

    def close_package(self, m, source):
        e = self.events[source - 1]
        if (
            e["actor"] != m
            or e["event_type"] not in ("verified", "adopted")
            or e["status"] != "current"
            or e["project_version"] != self.current[m]
            or e["work_package"] != self.package[m]
            or self.pending(m)
        ):
            raise ValueError("unresolved package")
        self.work[self.package[m]]["status"] = "closed"
        self.emit("closed", m, source=source)

    def can_pause(self, m):
        return (
            m in self.package
            and m != self.plan["integrator"]
            and not self.pending(m)
            and not self.unpublished(m)
            and not self.handoff
            and m not in self.queue
        )

    def receipts(self, m, tree, source, kind, *, tests=0):
        e = self.events[source - 1]
        if (
            e["actor"] != m
            or e["project_version"] != tree
            or e["event_type"] != "action"
            or e["work_package"] != self.package[m]
        ):
            raise ValueError("not this member's action")
        if kind == "verified":
            if "public_test" in e["tools"]:
                # The registered observation must belong to this exact tool action.
                matched = any(
                    x["event_type"] == "check_result"
                    and x["source_event"] == source
                    and x["actor"] == m
                    and x["project_version"] == tree
                    and x["status"] == "passed"
                    and x["tests"] == tests
                    and x["method"] in ("run", "compare")
                    for x in self.events[source:]
                )
                if not matched:
                    raise ValueError("unmatched structured test")
            elif "terminal" not in e["tools"]:
                raise ValueError("no tests")
            if tests <= 0:
                raise ValueError("no tests")
        elif kind == "adopted":
            if not any(
                msg.get("matched")
                and msg["tree"] == tree
                and msg["recipient"] == m
                and self.events[msg["matched"] - 1].get("action") == source
                for msg in self.messages.values()
            ):
                raise ValueError("no matching receipt")
        else:
            raise ValueError(kind)
        valid = self.current[self.plan["integrator"]] == tree and tree == self.current[m]
        self.emit(
            kind, m, tree=tree, source=source, status="current" if valid else "stale", tests=tests
        )
        if valid:
            failed = any(
                x["status"] == "failed" for x in latest_checks(self.checks.get(m, []), tree)
            )
            self.work[self.package[m]]["status"] = (
                "check_failed" if kind == "verified" and failed else kind
            )
        return valid

    def stage(self, m, dest, fid):
        msg = self.messages[fid]
        key = self.package[m]
        if (
            self.handoff
            or dest not in self.package
            or self.work[self.package[dest]]["status"] == "closed"
            or self.work[key]["status"] == "closed"
            or msg["package"] != key
            or (msg["author"], msg["recipient"], msg["tree"]) != (m, dest, self.current[m])
            or not msg["patch"]
            or dest not in self.package
            or dest in self.closed
        ):
            raise ValueError("no current handoff")
        self.handoff = (
            key,
            m,
            dest,
            fid,
            self.emit("transfer_requested", m, dest, source=msg["sent"], status="pending"),
        )
        self.queue = [dest]

    def activate(self):
        key, m, dest, fid, ref = self.handoff
        msg = self.messages[fid]
        if (
            not msg["seen"]
            or self.current[m] != msg["tree"]
            or dest in self.closed
            or self.package.get(m) != key
            or self.work[key]["status"] == "closed"
        ):
            raise ValueError("handoff not ready")
        if self.unpublished(dest) or self.pending(dest) or self.pending(m):
            raise ValueError("unfinished work in destination or source")
        # Exchange assignments atomically. Contacts and integration authority stay with the slots.
        self.graph_version += 1
        self.package[m], self.package[dest] = self.package[dest], key
        for p in self.plan["team"]:
            a = p["member"]
            if a in (m, dest):
                w = self.work[self.package[a]]
                w.update(owner=a, status="assigned")
                p.update(role=w["role"], check=w["check"], scope=w["requirements"])
        self.emit("transfer_active", m, dest, package=key, source=ref, receipt=msg["seen"])
        self.handoff = None
        self.queue = [dest]

    def turnaround(self, order):
        # Estimate recent request + completion costs. This is a forecast, not a reservation.
        return sum(max(self.cost.get(m, [])[-3:] or [32768]) for m in order)

    def before_finish(self, left, *, record=True):
        lead = self.plan["integrator"]
        checks = []
        for p in self.plan["team"]:
            m = p["member"]
            if m == lead or m in self.closed:
                continue
            for f, r in self.messages.items():
                if (
                    r["author"] == lead
                    and r["recipient"] == m
                    and r["patch"]
                    and r["tree"] == self.current[lead]
                    and (p["check"] != "none" or p["role"] == "verify")
                ):
                    if any(
                        x["status"] == "failed"
                        for x in latest_checks(self.checks.get(m, []), r["tree"])
                    ) or not any(
                        x["event_type"] == "verified"
                        and x["actor"] == m
                        and x["project_version"] == r["tree"]
                        and x["status"] == "current"
                        for x in self.events
                    ):
                        checks.append(m)
        order = list(dict.fromkeys(checks))
        if order or any(r["recipient"] == lead and not r["seen"] for r in self.messages.values()):
            order.append(lead)
            cost = self.turnaround(order)
            if cost > left:
                if record:
                    self.emit(
                        "finish_window", lead, status="abandoned", required=cost, remaining=left
                    )
                return []
            if record:
                self.emit("finish_window", lead, status="reserved", order=order, estimate=cost)
        return order

    def routing(self, m):
        route = view(self.plan, m, self.graph_version, self.task["requirements"], True)
        header, common, body, guidance = route["context"].split("\n", 3)
        state = json.loads(body)
        state.update(
            work_package=self.package[m],
            expected_output=self.work[self.package[m]]["expected"],
            pending_handoffs=[f for f in self.pending(m) if self.messages[f]["recipient"] == m],
            public_versions={
                f: dict(
                    source=x["author"],
                    recipient=x["recipient"],
                    tree=x["tree"],
                    snapshot=x["patch"],
                    presented=bool(x["seen"]),
                )
                for f, x in self.messages.items()
                if x["recipient"] == m or (x["author"] == m and x["recipient"] in self.package)
            },
            next_action=self.queue
            or "Continue current work. Share outstanding products before finishing.",
        )
        route["context"] = "\n".join(
            (
                header,
                common.replace(
                    "exports that checkout immediately",
                    "requests export of its checkout. Pending feedback may allow another turn but a reply is not guaranteed",
                ),
                json.dumps(state),
                guidance,
            )
        )
        replies = {
            f: x["author"]
            for f, x in self.messages.items()
            if x["recipient"] == m and x["seen"] and x["author"] in route["direct"]
        }
        route.update(
            requirements=list(self.task["requirements"]),
            reply_ids=list(replies),
            reply_authors=replies,
            received_patches={
                f: dict(author=x["author"], tree=x["tree"], digest=x["digest"])
                for f, x in self.messages.items()
                if x["recipient"] == m and x["seen"] and x.get("digest")
            },
        )
        if self.task.get("flow"):
            from .contracts import assignment

            contract = assignment(self, m)
            route.update(
                flow=True,
                finish_to=next(p["deliver_to"] for p in self.plan["team"] if p["member"] == m),
                permitted=[
                    f for f, x in self.messages.items() if x["recipient"] == m and x["patch"]
                ],
            )
            if len(self.package) > 1:
                state["output_contract"] = contract
                state["next_action"] = (
                    "Inspect incoming products. Integrate useful changes or return evidence to the named consumers."
                )
                common = common.replace(
                    "Finish queues a note and any new nonempty diff for the integrator, without guaranteeing receipt.",
                    "Source and test snapshots are routed to the specified consumers without modifying their checkouts. Standalone probe scripts need explicit share with attach_patch. Report conclusions via share.",
                )
                if not route["direct"]:
                    common = common.replace(" Report conclusions via share.", "")
                route["context"] = "\n".join((header, common, json.dumps(state), guidance))
        return route
