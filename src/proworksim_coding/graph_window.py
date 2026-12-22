"""Adaptive team coordinator. No separate specialist policy or technical advice."""

from .validation_window import ValidationWindow
from .organization import (
    decide,
    monitor,
    contribution,
    dependencies,
    recent,
    checkpoint,
    gap_evidence,
)
from .coordination import fixed, edges


def single():
    return dict(
        team=[dict(member="A", role="implement", scope=[], contacts=[], check="none")],
        integrator="A",
    )


def initialize(t, model, arm):
    decision = None
    if arm == "O" and t.task.get("adaptive"):
        from .adaptive import decide as build

        decision = build(
            t,
            model,
            dict(
                issue=t.task["issue"],
                anchors=t.task["requirements"],
                repository=t.task.get("repo", []),
                organization=None,
                recent=[],
            ),
        )
    elif arm == "O":
        decision = decide(t, model, monitor(t, model.remaining))
    if decision:
        plan = decision["plan"]
    else:
        plan = single() if arm == "S" else fixed()
        if arm == "O":
            t.emit("opening_fallback", "controller", status="fixed_pair")
    if t.task.get("panel3562") and not decision:
        from .compact import fixed_work

        plan = fixed_work(t.task["requirements"], arm != "S")
    if t.task.get("flow") and not plan.get("flow"):
        from .contracts import compile_graph

        if arm != "S":
            plan["team"][1]["needs"] = [dict(producer="A", kind="patch", wait="soft")]
        plan = compile_graph(
            plan["team"], plan["integrator"], t.task["requirements"], set("ABCD"), "coverage"
        )
    if t.task.get("adaptive"):
        from .adaptive import purpose

        for p in plan["team"]:
            p.setdefault("angle", purpose(p))
    t.graph(plan, 1)
    t.queue = decision["order"].copy() if decision else []
    t.emit(
        "opening",
        "controller",
        arm,
        graph=plan,
        order=t.queue.copy(),
        status="built" if decision else "fixed",
    )
    return plan


class GraphWindow(ValidationWindow):
    def __init__(self, arm, folder):
        super().__init__(True, arm == "O")
        self.folder = folder
        self.focal = {}
        self.last_steps = 0
        self.last_signal = None
        self.attempted_save = False
        self.transition = None

    def start(self, t, name, left):
        self.started = t.clock
        self.index = len(t.events)
        if name:
            self.apply(t, name)

    def apply(self, t, d):
        if t.task.get("reliable") and d["action"] != "ABSTAIN":
            from .reliability import commit

            return commit(self, t, d)
        return self._apply(t, d)

    def _apply(self, t, d):
        if d["action"] == "ABSTAIN":
            return
        old = set(t.package)
        plan = d["plan"]
        target = plan["integrator"]
        change = d["action"] == "CHANGE"
        self.proposal = t.emit(
            "proposal",
            "OSA",
            target,
            status="PROPOSED",
            mode=d.get("mode"),
            structural=d["dims"],
            graph=plan,
            order=d["order"],
        )
        if change:
            t.graph(plan, t.graph_version + 1)
            t.suspended.update(old - set(t.package))
            t.suspended.difference_update(t.package)
            t.events[-1].update(
                status="TRANSITIONING", effective_time=None, source_event=self.proposal
            )
        t.queue = d["order"].copy()
        self.order = t.queue.copy()
        self.affected = set(t.package) if change else set(t.queue)
        self.present = {}
        self.version = t.graph_version
        self.state = "TRANSITIONING" if self.affected else "ACTIVE"
        self.transition = t.emit(
            "transition",
            "controller",
            target,
            status=self.state,
            source=self.proposal,
            structural=d["dims"],
            order=t.queue.copy(),
        )
        receiver = t.queue[0] if t.queue else target
        self.focal = {receiver: d["focus_events"]} if d["focus_events"] else {}
        # Scope cannot survive an assignment change. All handoffs remain in the ledger.
        self.scope = self.target = None

    def assess(self, t, model):
        if t.task.get("sfd"):
            from .partner_policy import assess

            return assess(self, t, model)
        if t.task.get("adaptive"):
            from .adaptive import assess

            return assess(self, t, model)
        if not self.dynamic or not t.last_action:
            return
        if self.state == "TRANSITIONING":
            from .contracts import ready

            blocked = any(
                not ready(t, m) for m in self.affected - set(self.present) if m in t.package
            )
            if not t.task.get("flow") or not blocked:
                return
        steps = sum(map(len, t.cost.values()))
        lead = t.plan["integrator"]
        if model.remaining < t.turnaround([lead, lead]) + 16384:
            return
        # Trigger on external facts only. Batch redundant edits and repeated identical checks.
        signal = (
            tuple(sorted((m, t.current[m]) for m in t.package)),
            tuple((x["sent"], x["seen"], x.get("matched")) for x in t.messages.values()),
            frozenset(
                (m, x["tree"], x.get("target"), x["status"])
                for m, rows in t.checks.items()
                for x in rows
                if x["runner"] != "probe"
            ),
            tuple(sorted(t.closed)),
        )
        if t.task.get("flow"):
            # Buckets and actual productive states only. A graph write or a quiet turn
            # is not a new checkpoint. Do not consume a change while throttled.
            signal = (
                *signal,
                sum(c["kind"] != "tested" for c in t.registry["checkpoints"]),
                sum(model.remaining <= limit for limit in (2500000, 1000000, 500000)),
            )
            if not self.last_signal and not (
                t.registry["checkpoints"] or t.messages or t.closed or signal[2] or signal[-1]
            ):
                return
            if signal == self.last_signal:
                return
        elif signal == self.last_signal and steps - self.last_steps < 12:
            return
        if (
            not t.task.get("flow")
            and steps - self.last_steps < max(2, len(t.package))
            and not any(t.pending(m) for m in t.package)
        ):
            return
        if self.state == "TRANSITIONING":
            self.fail(t, "upstream blocked at new checkpoint")
        self.last_steps, self.last_signal = steps, signal
        info = monitor(t, model.remaining)
        d = decide(t, model, info)
        if not d or d["action"] == "ABSTAIN":
            return
        if d["action"] == "CHANGE" and not self.attempted_save and model.remaining >= 250000:
            gaps = gap_evidence(t)
            if gaps:
                self.attempted_save = True
                try:
                    actors, inbox, notices, windows = self.runtime
                    checkpoint(
                        t, actors, inbox, notices, windows, model, d, self.folder, gaps, self.focal
                    )
                    t.emit(
                        "checkpoint",
                        "controller",
                        status="saved",
                        signals=gaps,
                        remaining=model.remaining,
                    )
                except (ValueError, OSError, TypeError) as err:
                    t.emit("checkpoint", "controller", status="unavailable", reason=str(err)[:140])
        self.apply(t, d)
        # A graph write alone must not trigger a new call.
        self.last_signal = (tuple(sorted((m, t.current[m]) for m in t.package)), *signal[1:])

    def context(self, t, m, left):
        ctx = super().context(t, m, left)
        lead = t.plan["integrator"]
        refs = self.focal.get(m, [])
        peers = {v for a, v in edges(t.plan) if a == m} | {a for a, v in edges(t.plan) if v == m}
        history = recent(t)
        ctx["relevant_events"] = [x for x in history if x["member"] in peers | {m}][-5:]
        ctx["selected_events"] = [
            x
            for x in history
            if x["id"] in refs and (not t.task.get("flow") or x["member"] in peers | {m})
        ]
        ctx["dependencies"] = [
            {k: v for k, v in r.items() if k not in ("findings",)}
            for r in dependencies(t)
            if m in (r["recipient"], r["sender"]) and not r["resolved"]
        ][-4:]
        ctx["published_snapshots"] = dict(list(ctx["published_snapshots"].items())[-5:])
        if m != lead:
            current = t.current[lead]
            ids = [
                f
                for f, x in t.messages.items()
                if x["patch"]
                and x["tree"] == current
                and x["recipient"] == m
                and x["author"] == lead
            ]
            ctx["verification_target"] = dict(
                tree=current,
                already_local=t.current[m] == current,
                available=ids[-1:] or [],
                superseded_checks=sum(r["tree"] != current for r in t.checks.get(m, [])),
            )
            ctx["reporting"] = (
                "Report independent evidence or limits early. Check the current candidate and available patch before repeating old tests. If a new version is unavailable, request it or work independently on an uncovered behavior. Do not repeat a superseded result as current."
            )
        elif len(t.package) == 1:
            ctx.pop("interpretation", None)
        if t.task.get("flow") and len(t.package) > 1:
            ctx["activity"] = t.registry.view(t, m)
            ctx["reporting"] = (
                "Use the named consumers for reports. A draft is not verified. A published patch does not change your checkout."
            )
        return ctx

    def record(self, t, m, r):
        super().record(t, m, r)
        if r.get("graph_request"):
            if r.get("phase") != "independent":
                self.focal.pop(m, None)
            if r.get("shown_checks"):
                t.emit(
                    "evidence_presented",
                    m,
                    status="available",
                    sources=r["shown_checks"],
                    request=r["graph_request"],
                )

    def observe(self, t):
        super().observe(t)
        if self.state == "TRANSITIONING" and (
            self.affected - set(t.package) or t.graph_version != self.version
        ):
            self.fail(t, "assignment superseded")

    def prioritize(self, t, left):
        # No controller-selected reorganization or implicit extra turns.
        self.new_evidence = []

    def final(self, t):
        if t.task.get("adaptive"):
            from .adaptive import observe

            observe(t, 0)
        return dict(
            **(dict(open_gaps=t.open_gaps) if t.task.get("adaptive") else {}),
            **(dict(registry=t.registry.final(t)) if t.task.get("flow") else {}),
            graph=t.plan,
            contributions=contribution(t),
            dependencies=dependencies(t),
            gaps=gap_evidence(t),
        )
