"""Version-bound coordination at native turn boundaries. Private work stays private."""

from copy import deepcopy
from .windows import execute, selection, validity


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
            if not x["patch"] or m not in (x["author"], x["recipient"]):
                continue
            handovers[fid] = dict(
                sender=x["author"],
                recipient=x["recipient"],
                candidate=x["tree"],
                in_request=bool(x["seen"]),
                recipient_on_snapshot=t.current[x["recipient"]] == x["tree"],
                author_still_on_snapshot=t.current[x["author"]] == x["tree"],
                reported_reply=fid in replies,
            )
        status = dict(
            integrator=lead,
            remaining_team_tokens=left,
            published_snapshots=handovers,
            convention="A snapshot is a separate diff. Seeing it never changes your checkout. For a review, return evidence or a limitation to the integrator with reply_to and the version actually examined. Integrators consider replies on the current candidate before finishing. Do not represent another checkout as your own.",
        )
        if self.scope and m in self.scope:
            reviewer, receiver = self.scope
            status["review"] = dict(
                reviewer=reviewer,
                recipient=receiver,
                target=self.target,
                applicable=t.current[receiver] == self.target,
                deadline="before final integration or version change",
                product="versioned finding or limitation; notify the recipient. Producer shares the target if still private.",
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

    def observe(self, t):
        # Reconstruct links with metadata only; actual observation is the model request.
        for e in list(t.events[self.index :]):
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
