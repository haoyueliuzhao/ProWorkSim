"""Project availability and version-aware coordination for the local organization trials."""

from copy import deepcopy
from types import SimpleNamespace
import json

from . import software_team_v324 as prior
from . import software_team_v316 as evidence
from . import software_peer_integrity as integrity
from .software_coding_policy import protects_turn
from .software_context_builder_v230 import compact, identity

mid = prior.mid
PROJECT = prior.PROJECT
public_progress = prior.public_progress
SIGNER = prior.SIGNER
GUIDE = """Evaluate the existing assignment first. Keep it if it can already deliver the same product.
Abstain if evidence cannot distinguish the options. Consider the following combinations only when useful.
New capacity D0/D1/D2/D3/D7 needs distinct work, a recipient and a turn.
Reassignment D1/D2/D3/D7 preserves prior work and access. Support alone does not transfer ownership.
Blockage D2/D3/D4/D6 requires an available upstream product and recipient.
Independent verification D1/D3/D5/D7 needs an exact accessible version and a new question.
Integration D1/D2/D3/D6/D7 requires a published source and an accountable signer.
Reuse existing relations. These are considerations, not required bundles. Choose organization only.
Use member_lifecycle for availability. PAUSED members require RESUME, EXITED cannot return."""


def lifecycle(members, available):
    result = {}
    for m, status in members.items():
        if status == "paused":
            result[m] = "PAUSED"
        elif status in {"retired", "exited"}:
            result[m] = "EXITED"
        else:
            result[m] = "ACTIVE" if status == "live" and m in available else "UNAVAILABLE"
    return result


def feasible(candidate, states, trigger):
    active = {m for m, s in states.items() if s == "ACTIVE"}
    waiting = trigger.get("awaiting_first_turn", {})
    if waiting and protects_turn(candidate["operations"], waiting, active):
        return False
    for op in candidate["operations"]:
        m = op.get("member")
        action = op["operation"]
        if action == "JOIN":
            if m in states or m in active:
                return False
            active.add(m)
        elif action == "RESUME":
            if states.get(m) != "PAUSED" or m in active:
                return False
            active.add(m)
        elif m and m not in active:
            return False
        if any(op.get(k) and op[k] not in active for k in ("peer", "successor")):
            return False
        if action in {"RETIRE", "PAUSE"}:
            active.discard(m)
        if (action == "OWNER" and op.get("role") != "resume_implementation"
            and trigger.get("unchanged_predecessors", {}).get(op.get("task")) == m):
            return False
    return {candidate["producer"], candidate["consumer"]} <= active


def project_state(state):
    if "member_lifecycle" in state:
        return state
    graph = state["organization_graph"]
    life = lifecycle(graph["members"], state["execution_access"])
    trigger = state["project_graph"].get("trigger") or {}
    choices = {k: c for k, c in state["candidates"].items() if feasible(c, life, trigger)}
    # Preserve the signed native graph and base hash for activation.
    return dict(
        state,
        member_lifecycle=life,
        candidates=choices,
        decision_key=identity([state["decision_key"], life, sorted(choices)]),
    )


def finalize_decision(rec, trace, physical):
    row = dict(rec)
    row["attempts"] = len(physical)
    if trace and trace[0].get("phase") == "no_feasible_change":
        if physical:
            raise ValueError("An empty menu must not dispatch a request")
        row.update(
            status="NO_FEASIBLE_CHANGE", initial_choice=None, disposition_source="controller"
        )
    elif row["status"] in ("unassessed_budget", "NOT_EVALUATED"):
        row.update(status="NOT_EVALUATED", disposition_source="budget", initial_choice=None)
    elif row["status"] in ("rejected", "invalid_decision", "INVALID"):
        row.update(status="INVALID", disposition_source="validation", raw_status=rec["status"])
    elif row["status"] in {"CHANGE", "KEEP", "ABSTAIN"}:
        if not physical or not trace or not trace[0].get("menu", {}).get("available"):
            raise ValueError("No evidence for a model choice")
        if row["status"] == "CHANGE" and (
            not row.get("completed") or row["version_after"] == row["version_before"]
        ):
            row.update(status="INVALID", disposition_source="activation")
        else:
            row.update(disposition_source="model")
    else:
        raise ValueError("Unknown decision outcome")
    return row


class Strategy(prior.Strategy):
    def assess(self, state, ask):
        live = project_state(state)

        def send(wire, phase):
            wire = deepcopy(wire)
            wire["messages"][0]["content"] += "\n" + GUIDE
            body = json.loads(wire["messages"][-1]["content"])
            body["member_lifecycle"] = live["member_lifecycle"]
            if "organization" in body:
                body["organization"]["members"] = live["member_lifecycle"]
                body["organization"]["priority"] = [
                    m
                    for m in body["organization"].get("priority", [])
                    if live["member_lifecycle"].get(m) == "ACTIVE"
                ]
            wire["messages"][-1]["content"] = compact(body)
            return ask(wire, phase)

        proposal, trace = super().assess(live, send)
        trace[0]["member_lifecycle"] = live["member_lifecycle"]
        if trace[0]["phase"] == "no_feasible_change":
            trace[0].pop("reply", None)
            proposal = {"choice": "NO_FEASIBLE_CHANGE"}
        return proposal, trace

    def apply(self, w, rt, state, decision):
        if decision["choice"] == "NO_FEASIBLE_CHANGE":
            v = w.control()["version"]
            return dict(
                status="NO_FEASIBLE_CHANGE", version_before=v, version_after=v, completed=[]
            )
        live = project_state(state)
        if decision["choice"] in state["candidates"]:
            actors = set(w.organization_active_members()) - set(rt.stopped) - set(rt.work_ended)
            if (
                lifecycle(state["organization_graph"]["members"], actors)
                != live["member_lifecycle"]
            ):
                raise ValueError("Availability changed before activation")
            if decision["choice"] not in live["candidates"]:
                raise ValueError("Unavailable assignment")
        return super().apply(w, rt, live, decision)


class Fit(prior.Fit):
    """Prevent an immediate ownership reversal based only on the assignment itself."""

    def __init__(self):
        super().__init__()
        self.owners = {}
        self.predecessors = {}

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        self.owners = {k: v["owner"] for k, v in graph["work"].items()}
        res = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if not res:
            return None
        load = res["workload"]
        if res.get("public_signal"):
            self.last_public_signal = res["public_signal"]
        stamp = identity(
            [
                sorted(graph["members"].items()),
                load["pending"],
                load["blocked"],
                load["findings"],
                load["receipts"],
                getattr(self, "last_public_signal", None),
                getattr(self, "closing", False),
            ]
        )
        self.stamp = stamp
        res["unchanged_predecessors"] = {
            t: m for t, (m, h) in self.predecessors.items() if h == stamp
        }
        return res

    def feedback(self, proposal, rec):
        super().feedback(proposal, rec)
        if rec.get("status") == "CHANGE":
            for op in rec["completed"]:
                if op["operation"] == "OWNER" and op["task"] in self.owners:
                    self.predecessors[op["task"]] = (self.owners[op["task"]], self.stamp)


def recent_checks(tests, ref):
    # A failing run is a signal, not proof of a requirement failure.
    latest = {}
    for t in sorted(tests, key=lambda x: x["test_sequence"]):
        selection = t.get("selection") or t.get("test_command")
        tag = identity([selection, t["source_reference"]])
        latest[tag] = dict(
            sequence=t["test_sequence"],
            version=t["source_reference"]["version_id"],
            current=t["source_reference"] == ref,
            status=t["execution_status"],
            cases=t.get("executed_case_count"),
            selection=selection,
        )
    return sorted(latest.values(), key=lambda x: (x["current"], x["sequence"]), reverse=True)


def view_card(shown, actor, w, rt, spec, extra, independent=False):
    msg = shown["messages"][-1]
    body = json.loads(msg["content"])
    org = body["organization_context"]
    active = set(w.organization_active_members()) - set(rt.stopped) - set(rt.work_ended)
    org["member_lifecycle"] = lifecycle(org["members"], active)
    org["members"] = {m: s.lower() for m, s in org["member_lifecycle"].items()}
    names = {t["function"]["name"] for t in shown["tools"]}
    for a in org["assignments"]:
        own = a["member_assignment"]
        own.update(
            package_id=a["package"]["id"],
            permissions=sorted(
                names
                & {
                    "read_file",
                    "replace_file",
                    "create_file",
                    "run_tests",
                    "fix_patch",
                    "integrate_patch",
                    "send_message",
                    "submit_integration",
                }
            ),
        )
    org["permission_rule"] = (
        "These are callable tools. Package ownership, access and source preconditions still apply. Do not assume another member's duties."
    )
    ctx = body["decision_context"]
    task = body["task_context"]
    ref = ctx["workspace"]["version"]
    tests = [t for t in w.audit_state()["tests"].values() if t["worker_id"] == actor]
    checks = recent_checks(tests, ref)
    ctx["verification_review"] = dict(
        current_failures=[c for c in checks if c["current"] and c["status"] == "FAILED"][:3],
        inconclusive=[c for c in checks if not c["cases"]][:2],
        rule="Use actual repository targets. Prefer a focused public check before a full suite. A previous timeout, zero cases or a stale run gives no validation. Inspect unresolved contrary evidence before signing. Tests remain advisory.",
    )
    if not ctx["workspace"]["changed_count"]:
        ctx["publication_state"] = (
            "No changes in this workspace to publish. A message can convey evidence without a patch."
        )
    if extra:
        v = task["validation_scope"]
        peer = task["evidence_view"]["delivered_peer_references"]
        task["independent_evidence"] = dict(
            own_latest=checks[:3],
            unresolved=[
                rid
                for rid, r in v["behavior_status"].items()
                if r["status"] != "DISCRIMINATING_PASS"
            ],
            addressed_checks=[
                dict(sender=p["sender"], sequence=p["sequence"], checks=p["cited_checks"])
                for p in peer
                if p["cited_checks"]
            ],
            readable_patches=[p["id"] for p in ctx["workspace"]["available"]],
            included=ctx["workspace"]["included"],
            rule="Distinguish a firsthand result from a received claim or repeat. Unknown coverage does not establish failure. Use a peer's published source only with the authorized route.",
        )
    integrity.enrich(body, actor, w, rt, tests, independent)
    for row in shown["tools"]:
        fn = row["function"]
        if fn["name"] == "submit_integration":
            fn["description"] += (
                " Resolve recorded merge markers first. Test outcomes remain advisory."
            )
        if fn["name"] == "integrate_patch":
            fn["description"] += (
                " Inspect changed files first with read_file(path, patch_id). Skip redundant work. Never reapply a superseded patch."
            )
    msg["content"] = compact(body)


def workflow(strategy, spec, arm, limit):
    if arm not in ("A", "B", "C", "D", "S"):
        raise ValueError(arm)
    stack = prior.workflow(strategy, spec, arm, limit)

    def install(prepared, owner):
        world = stack.install(prepared, owner)
        world.__class__ = integrity.World

        class Profile(type(owner.membership_profile)):
            runtime_type = integrity.Runtime

        owner.membership_profile = Profile(True)
        return world

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            view_card(shown, actor, w, rt, spec, arm in ("C", "D"), arm in ("B", "D"))
            shown["messages"][0]["content"] += """
A test error can be in the test itself. Separate collection, setup and preconditions from the requested behavior. Inspect the first failure before changing product code. Check that the expected result follows from the public issue. A green run alone cannot prove a fix.
For a new scratch test, choose a distinct member-specific filename. Inspect published changes before integrating. A same-author update can supersede an unchanged earlier copy. Resolve recorded conflict markers before publishing or submitting."""
            if arm in ("B", "D"):
                shown["messages"][0]["content"] += """
First explore independently. Before exchange, use public evidence to identify a hypothesis and a check that could disprove it. Use a private work_note or your own concrete test. Acknowledge prior exposure.
If a peer check would change your decision, share your published version and the uncertainty with that peer. When useful record your disposition with work_note key peer_use, peer_challenge or peer_skip and cite the source and reason. Notes are private. Use send_message to notify a peer.
Then exchange evidence with your recipient. Distinguish new findings, new implementation, independent reproduction, confirmation and repeat. State the source and version. If adopting a finding, cite the message or patch and what it changed. Do not delay urgent corrections or handoff to fill a form."""
            msgs = shown["messages"]
            meta.update(
                **evidence.stamps(
                    msgs, json.loads(msgs[-1]["content"])["organization_context"], role
                ),
                shown_wire=identity(shown),
                context_version="v326.1",
            )
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(msgs[i])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "view": view, "Execution": Execution}
    )
