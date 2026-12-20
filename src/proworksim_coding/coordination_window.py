"""Version-bound coordination at native turn boundaries. Private work stays private."""

from copy import deepcopy
from .windows import execute, selection, validity
from .evidence import latest_checks, summarize_check


def opportunity(t):
    """Reason to reevaluate, not a decision. Excludes ordinary tool steps and graph writes."""
    active = set(t.package)
    return (
        tuple(sorted((a, t.current[a]) for a in active)),
        tuple((f, x["seen"], x.get("matched")) for f, x in t.messages.items()),
        tuple(
            (e["event_id"], e["event_type"])
            for e in t.events
            if e["event_type"] in {"verified", "reported_reply", "session_end", "adopted"}
            or e["status"] == "finish_intent"
            or (e["event_type"] == "check_result" and e["status"] == "failed")
        ),
    )


class Window:
    def __init__(self):
        self.previous = None
        self.proposal = None
        self.affected = set()
        self.present = {}
        self.delivery = {}
        self.target = None
        self.scope = None
        self.order = []
        self.index = 0
        self.version = None
        self.state = None
        self.handled = set()
        self.alerts = {}
        self.new_evidence = []

    def due(self, t, left):
        fresh = opportunity(t)
        if self.previous == fresh or self.state == "TRANSITIONING":
            return False
        if left < t.turnaround([t.plan["integrator"]]):
            return False
        self.previous = fresh
        return True

    def start(self, t, name, left):
        self.index = len(t.events)
        self.previous = opportunity(t)
        if not name or name == "none":
            return
        menu = selection(t, left)
        if name not in menu:
            raise ValueError("stale or unaffordable operation")
        op = menu[name]
        self.proposal = t.emit("proposal", "OSA", status="PROPOSED", option=name)
        self.state = "TRANSITIONING"
        delta = op["delta"]
        self.order = op["order"].copy()
        self.affected = set(self.order)
        if "review" in delta:
            self.target = delta["target"]
            self.scope = (delta["review"], delta["recipient"])
        prior = deepcopy(t.plan)
        dims = execute(t, op, left)
        self.version = t.graph_version
        # A graph write authorizes routing; it is not yet proof of execution.
        for e in t.events[self.proposal :]:
            if e["event_type"] in ("organization", "schedule"):
                e.update(status="TRANSITIONING", effective_time=None, source_event=self.proposal)
        t.emit(
            "transition",
            "controller",
            status="TRANSITIONING",
            source=self.proposal,
            previous_team=[p["member"] for p in prior["team"]],
            structural=dims,
            order=self.order.copy(),
        )
        self.previous = opportunity(t)

    def context(self, t, m, left):
        lead = t.plan["integrator"]
        handovers = {}
        replies = {e["target"] for e in t.events if e["event_type"] == "reported_reply"}
        for fid, x in t.messages.items():
            if (
                not x["patch"]
                or m not in (x["author"], x["recipient"])
                or (m == x["author"] and x["recipient"] not in t.package)
            ):
                continue
            handovers[fid] = dict(
                sender=x["author"],
                recipient=x["recipient"],
                candidate=x["tree"],
                previously_presented=bool(x["seen"]),
                recipient_on_snapshot=t.current[x["recipient"]] == x["tree"],
                author_still_on_snapshot=t.current[x["author"]] == x["tree"],
                reported_reply=fid in replies,
            )
        status = dict(
            integrator=lead,
            remaining_team_tokens=left,
            published_snapshots=handovers,
            convention="Tree equality means identical checkout content only. A claim, a disposition or a clean diff does not prove a test passed. A recorded pass covers only the selected cases. A missing receipt leaves the result unknown. For reviews report the actual target, evidence and limits. Use reply_to only for a message from the recipient.",
        )
        current = t.current[lead]
        status["candidate"] = current
        if t.checks.get(m):
            status["your_last_observation"] = summarize_check(t.checks[m][-1], current)
        # Only aggregates of public runs on a version actually shared with this
        # reviewer may reach the integrator without a voluntary message.
        if m == lead:
            status["candidate_checks"] = {
                a: [
                    check
                    for check in latest_checks(records, current)
                    if check["status"] in ("passed", "failed")
                ]
                for a, records in t.checks.items()
                if a == lead
                or any(
                    x["patch"]
                    and x["author"] == lead
                    and x["recipient"] == a
                    and x["tree"] == current
                    and x["seen"]
                    for x in t.messages.values()
                )
            }
            status["candidate_checks"] = {
                a: rs for a, rs in status["candidate_checks"].items() if rs
            }
            recent = [
                (fid, x)
                for fid, x in t.messages.items()
                if x["recipient"] == m and x.get("execution")
            ]
            status["peer_reports"] = {
                f: dict(
                    author=r["author"],
                    sending_tree=r["tree"],
                    claimed_version=r.get("claimed_version"),
                    evidence=r.get("execution"),
                    sending_tree_matches_candidate=r["tree"] == current,
                )
                for f, r in recent[-4:]
            }
        if m in self.alerts and self.alerts[m]["candidate"] == current:
            status["priority"] = self.alerts[m]
        if self.scope and m in self.scope:
            reviewer, receiver = self.scope
            status["review"] = dict(
                reviewer=reviewer,
                recipient=receiver,
                target=self.target,
                applicable=t.current[receiver] == self.target,
                deadline="before final integration or version change",
                product="Report the version examined and any finding or limitation to the recipient. Producer shares the target if still private.",
            )
        return status

    def record(self, t, m, r):
        call = r.get("graph_request")
        if not call:
            return
        seq = t.emit(
            "assignment_presented",
            m,
            status="available",
            request=call,
            source=self.proposal,
            supplied_version=r["graph_version"],
        )
        if self.state != "TRANSITIONING" or m not in self.affected:
            return
        if self.scope and t.current[self.scope[1]] != self.target:
            self.fail(t, "target superseded")
            return
        if r["graph_version"] != self.version:
            self.fail(t, "graph superseded before exposure")
            return
        if self.order and self.order[0] == m:
            self.order.pop(0)
        self.present.setdefault(m, seq)
        if self.order or self.affected - set(self.present):
            return
        self.state = "ACTIVE"
        t.emit(
            "transition",
            "controller",
            status="ACTIVE",
            source=self.proposal,
            receipts=self.present.copy(),
        )

    def fail(self, t, reason):
        if self.state == "TRANSITIONING":
            self.state = "INCOMPLETE"
            t.emit(
                "transition",
                "controller",
                source=self.proposal,
                status="INCOMPLETE",
                reason=reason,
                outstanding=self.order.copy(),
            )

    def prioritize(self, t, left):
        """One bounded opportunity per actor, candidate and signal. No invented message."""
        lead = t.plan["integrator"]
        current = t.current[lead]
        reserved = []
        for member in t.package:
            if member == lead or not t.checks.get(member):
                continue
            result = t.checks[member][-1]
            kind = result["status"]
            if kind not in (
                "possible_error",
                "failed",
                "runner_error",
                "no_cases",
                "not_run",
                "invalid_target",
                "timeout",
                "unconfirmed",
            ):
                continue
            # Limit private reminders to delivered versions still under review.
            target = next(
                (
                    fid
                    for fid, x in reversed(t.messages.items())
                    if x["patch"]
                    and x["recipient"] == member
                    and x["author"] == lead
                    and x["tree"] == current
                    and x["seen"]
                    and x["seen"] < result["event"]
                ),
                None,
            )
            if not target:
                continue
            if any(
                x["author"] == member and x["recipient"] == lead and x["sent"] > result["event"]
                for x in t.messages.values()
            ):
                continue
            key = (member, current, kind)
            if key in self.handled:
                continue
            self.handled.add(key)
            if t.turnaround([*reserved, member, lead]) > left:
                t.emit(
                    "feedback_priority",
                    member,
                    lead,
                    source=result["event"],
                    status="insufficient_budget",
                )
                continue
            self.alerts[member] = dict(
                candidate=current,
                finding=target,
                action="Share any suspected defect or blocker with the integrator now. Include observed versus expected behavior and the actual checkout. If this was a simulation or setup error, say so. Do not repeat a report without new evidence.",
            )
            reserved.append(member)
            t.emit("feedback_priority", member, lead, source=result["event"], status="scheduled")
        self.new_evidence = reserved
        if reserved:
            # A new finding can advance the feedback round, never drop other work.
            order = reserved + [lead]
            rest = t.queue.copy()
            for member in order:
                if member in rest:
                    rest.remove(member)
            t.queue = order + rest

    def observe(self, t):
        # Reconstruct links with metadata only; actual observation is the model request.
        for e in list(t.events[self.index :]):
            if e["event_type"] == "assignment_presented" and e["actor"] in self.alerts:
                self.alerts.pop(e["actor"])
            if e["event_type"] == "send":
                self.delivery[e["finding"]] = e["event_id"]
            elif e["event_type"] == "reported_reply":
                # The reported reply follows its own send synchronously.
                sent = t.events[e["event_id"] - 2]
                if sent["event_type"] == "send" and sent["actor"] == e["actor"]:
                    sent["reply_to"] = e["target"]
            elif e["event_type"] == "presented":
                sent = t.events[e["source_event"] - 1]
                sent["available_event"] = e["event_id"]
                if sent.get("reply_to"):
                    e["reply_to"] = sent["reply_to"]
            elif e["event_type"] == "verified":
                e["candidate_validity"] = validity(
                    dict(receipt=e["source_event"], tested_tree=e["project_version"]),
                    t.current[t.plan["integrator"]],
                )
        self.index = len(t.events)
        if self.state == "TRANSITIONING" and (set(self.order) - set(t.package)):
            self.fail(t, "member no longer available")

    def finish(self, t, order):
        if self.scope and t.current[self.scope[1]] == self.target:
            reviewer, lead = self.scope
            replied = any(
                e["event_type"] == "presented"
                and e["actor"] == lead
                and e.get("reply_to")
                and t.messages[e["reply_to"]]["tree"] == self.target
                and t.messages[e["reply_to"]]["recipient"] == reviewer
                for e in t.events
            )
            if reviewer in t.package and not replied:
                order = list(dict.fromkeys([reviewer, *order, lead]))
        return order
