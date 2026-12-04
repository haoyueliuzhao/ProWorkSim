"""Versioned organizational experiences. Worker instructions and task solutions are outside this interface."""

from collections import Counter
from hashlib import sha256
import json

FAMILIES = ("initial_graph", "anomaly_response", "personnel", "handoff", "verification")
SIGNALS = {
    "opening": "The team is choosing its initial organization.",
    "independent_scope": "At least two public work scopes are listed; independence must still be checked.",
    "trigger_failure": "The project graph records a failure.",
    "trigger_stalled": "An expected work product or progress has not arrived.",
    "trigger_workload": "The project graph records a work allocation opportunity.",
    "multi_member": "At least two members are live.",
    "pending_dependency": "A work package has an upstream dependency.",
    "public_test": "There is a public test receipt.",
    "handoff_available": "A versioned patch is available to a potential reviewer or recipient.",
    "open_obligation": "There is an unfinished package.",
}
ADVICE = {
    "keep": (
        "Keep current owners if the outstanding work already has a capable owner and a usable next action.",
        (),
    ),
    "scope": (
        "Consider separating independent work only when both scopes and their integration owner can be identified.",
        ("SPLIT",),
    ),
    "diagnose": (
        "Give a second member a distinct diagnostic question, a recipient and an observable deliverable.",
        ("ROLE", "LINK"),
    ),
    "verify": (
        "Assign a discriminating check on the exact candidate; confirm that the verifier can access that version.",
        ("VERIFY",),
    ),
    "handoff": (
        "Connect the producer and recipient around a named artifact; confirm receipt, adoption and the verified version separately.",
        ("LINK",),
    ),
    "schedule": (
        "Give the member with an executable obligation an action opportunity; check whether an artifact subsequently arrives.",
        ("TURN",),
    ),
    "release": (
        "Consider releasing an idle member only after checking remaining obligations and in-flight artifacts.",
        ("RETIRE",),
    ),
    "add_member": (
        "Consider another member only for a distinct, resourced work scope with a recipient.",
        ("JOIN",),
    ),
}
OBSERVATIONS = {
    "recorded_change",
    "recorded_keep",
    "graph_activated",
    "opportunity_taken",
    "formed",
    "adopted",
    "verified",
    "tracked_no_product",
    "receipt_handoff",
    "reviewed_exact",
    "submitted",
    "settled_without_delivery",
    "retired_after_handoff",
    "proposal_only",
}
KINDS = ("ADD", "EDIT", "UPVOTE", "DOWNVOTE", "CONTRADICT", "DEPRECATE")


def identity(v):
    return sha256(
        json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def context(state, *, opening=False):
    if opening:
        available = [m for m in state.get("member_pool", []) if m.get("available")]
        signals = {"opening"}
        if len(available) >= 2:
            signals.add("multi_member")
        if state.get("obligations"):
            signals.add("open_obligation")
        if len(state.get("obligations", [])) >= 2:
            signals.add("independent_scope")
        return signals
    graph = state["organization_graph"]
    pg = state["project_graph"]
    signal = "trigger_" + str((pg.get("trigger") or {}).get("type", ""))
    signals = {signal} & SIGNALS.keys()
    work = list(graph.get("work", {}).values())
    if sum(s == "live" for s in graph["members"].values()) >= 2:
        signals.add("multi_member")
    if any(not x.get("completed") for x in work):
        signals.add("open_obligation")
    if len({s for x in work for s in x.get("scope", [])}) >= 2:
        signals.add("independent_scope")
    if any(x.get("dependencies") for x in work):
        signals.add("pending_dependency")
    if pg.get("recent_public_test_receipts") or pg.get("test"):
        signals.add("public_test")
    if any(
        v.get("review_patches") or v.get("incoming_patches")
        for v in state.get("execution_access", {}).values()
    ):
        signals.add("handoff_available")
    return signals


def vetted(proposal, sources):
    """An observed antecedent and receipt must co-occur in each cited case. The advice remains a hypothesis."""
    signals = sorted(set(proposal["when"]))
    refs = sorted(set(proposal["sources"]))
    kind, strategy, observation = proposal["family"], proposal["advice"], proposal["observation"]
    if not (
        kind in FAMILIES
        and strategy in ADVICE
        and observation in OBSERVATIONS
        and signals
        and set(signals) <= SIGNALS.keys()
        and refs
    ):
        raise ValueError("Incomplete or unrecognized organization rule")
    for ref in refs:
        case = sources.get(ref)
        if (
            not case
            or case["split"] != "train"
            or kind not in case["families"]
            or not set(signals) <= set(case["signals"])
            or observation not in case["facts"]
        ):
            raise ValueError("Referenced trace does not support the stated observation")
    strength = "E3" if observation == "proposal_only" else "E1"
    key = identity([kind, strategy, signals])[:16]
    return dict(
        id=key,
        family=kind,
        when=signals,
        advice=strategy,
        observation=observation,
        sources=refs,
        observation_strength=strength,
        advice_strength="E3" if strength == "E3" else "E2",
    )


class Library:
    def __init__(self, sources, log=()):
        self.sources = sources
        self.events = []
        self.rules = {}
        for e in log:
            self.apply(e)

    def apply(self, event):
        change = event["change"]
        if change not in KINDS:
            raise ValueError("Unknown mutation")
        rule = vetted(event["rule"], self.sources)
        key = event.get("target", rule["id"])
        refs = set(rule["sources"])
        if event.get("previous", self.digest) != self.digest:
            raise ValueError("Library base changed")
        if change == "ADD":
            if key != rule["id"] or key in self.rules:
                raise ValueError("Duplicate or mismatched rule")
            self.rules[key] = dict(
                rule, active=True, revision=1, support=sorted(refs), counter=[], cautions=[]
            )
        else:
            live = self.rules[key]
            if live["family"] != rule["family"]:
                raise ValueError("Unrelated family")
            if change != "EDIT" and (
                live["advice"] != rule["advice"] or live["when"] != rule["when"]
            ):
                raise ValueError("Evidence is about a different conditional practice")
            if change == "EDIT":
                self.rules[key] = dict(
                    live,
                    **{k: v for k, v in rule.items() if k != "id"},
                    revision=live["revision"] + 1,
                )
            elif change == "DEPRECATE":
                live["active"] = False
            elif change == "UPVOTE":
                live["support"] = sorted(refs | set(live["support"]))
            else:
                field = "counter" if change == "CONTRADICT" else "cautions"
                live[field] = sorted(refs | set(live[field]))
        self.events.append(dict(change=change, target=key, rule=rule, previous=self.digest))

    @property
    def digest(self):
        return identity(self.events)

    def retrieve(self, state, *, opening=False, limit=2, validate_resources=False):
        observed = context(state, opening=opening)
        if (
            state.get("team_tokens", 0)
            if opening
            else state["resources"].get("available_tokens", 0)
        ) <= 0:
            return []
        if opening:
            # Opening decisions have a two-member pool. No mid-task staffing or transfer is realized here.
            options = {"keep", "scope", "diagnose", "verify", "handoff", "schedule"}
        else:
            candidates = [
                {o["operation"] for o in c["operations"]}
                for c in state["candidates"].values()
                if not validate_resources or has_opportunity(state, c)
            ]
            options = {
                key
                for key, (_, ops) in ADVICE.items()
                if not ops or any(set(ops) <= c for c in candidates)
            }
        eligible = [
            r
            for r in self.rules.values()
            if r["active"]
            and r["observation_strength"] == "E1"
            and set(r["when"]) <= observed
            and r["advice"] in options
            and (not opening or "opening" in r["when"])
        ]
        eligible.sort(
            key=lambda r: (
                -len(r["when"]),
                -(len(r["support"]) - len(r["counter"]) - len(r["cautions"])),
                r["id"],
            )
        )
        return [
            dict(
                rule_id=r["id"],
                when=[SIGNALS[k] for k in r["when"]],
                consider=ADVICE[r["advice"]][0],
                evidence="Observed organizational facts; benefit on this task is untested.",
                contrary_cases=len(r["counter"]) + len(r["cautions"]),
            )
            for r in eligible[:limit]
        ]


def has_opportunity(state, candidate):
    graph = state["organization_graph"]
    resources = state["resources"]
    ops = candidate["operations"]
    if not ops:
        return True
    scheduled = set(candidate.get("reserved_worker_actions") or [])
    joining = {o.get("member") for o in ops if o["operation"] in {"JOIN", "RESUME"}}
    live = {m for m, status in graph["members"].items() if status == "live"}
    if not scheduled <= (live | joining):
        return False
    if min(resources.get("remaining_attempts", 0), resources.get("remaining_decisions", 0)) < len(
        scheduled
    ):
        return False
    needed = candidate.get("reserved_tokens", 0)
    if type(needed) in (int, float) and needed > resources["available_tokens"]:
        return False
    producer = candidate.get("producer")
    first = candidate.get("next_action") or {}
    tool = first.get("tool") if isinstance(first, dict) else None
    access = state.get("execution_access", {}).get(producer, {})
    if tool and "native_tools" in access and tool not in access["native_tools"]:
        return False
    return True


def post_task_reflection(rule, exposure, *, closed, matched_facts):
    """Propose separately stored evidence for the next library revision after a real task closes."""
    if not closed or rule["id"] not in exposure.get("shown", []):
        return None
    if not exposure.get("cited") or not exposure.get("direction_matched"):
        return None
    if not exposure.get("decision_receipt") or not matched_facts:
        return None
    if rule["advice"] != "keep" and not exposure.get("activation_receipt"):
        return None
    observed = set(matched_facts)
    if "verified" in observed and "adopted" in observed:
        op = "UPVOTE"
    elif "tracked_no_product" in observed:
        op = "CONTRADICT"
    else:
        return None
    return dict(
        change=op,
        target=rule["id"],
        source=exposure["decision_receipt"],
        observed=sorted(observed),
        causal_effect=None,
        disposition="queue_for_next_version_review",
    )


def lifecycle_counts(cases):
    return dict(Counter(x for c in cases for x in c["facts"]))
