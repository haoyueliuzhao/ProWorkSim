"""Frozen opening/response memories and their counterexamples; exclude post-task material from solver inputs."""

from collections import Counter
from copy import deepcopy
import fcntl
import json
import math
import os
from pathlib import Path

from .software_adaptation_memory import features, response_features
from .software_organization_experience import identity

STAGES = {"opening": "OpeningExperience", "response": "ResponseExperience"}
AXES = ("project", "work", "organization", "resources", "anomaly")


def context(stage, state):
    if stage == "opening":
        sig = set(features(state))
        return dict(
            project=sorted(sig - {"confirmed_work_dependency", "three_or_more_public_anchors"}),
            work=sorted(
                {
                    f"obligations:{min(4, len(state['obligations']))}",
                    *(
                        {"confirmed_work_dependency"}
                        if state.get("confirmed_prerequisites")
                        else set()
                    ),
                }
            ),
            organization=["opening_two_workers"],
            resources=["funded_second"] if state["team_tokens"] >= 262144 else [],
            anomaly=[],
        )
    sig = response_features(state)
    graph = state["organization_graph"]
    resources = state.get("resources") or {}
    return dict(
        project=[s for s in sig if s.startswith("receipt:")],
        work=[x for x in sig if x in ("has_dependency", "implementation_started")],
        organization=sorted(
            [
                f"live:{sum(v == 'live' for v in graph['members'].values())}",
                *[x for x in sig if x in ("reviewer_assigned", "peer_finding_recorded")],
            ]
        ),
        resources=(["late_budget"] if "late_budget" in sig else [])
        + (["funded_second"] if resources.get("available_tokens", 0) >= 262144 else []),
        anomaly=[x for x in sig if x.startswith("trigger:")],
    )


def validate(record):
    if (
        record["kind"] not in {*STAGES.values(), "Counterexample"}
        or not record["evidence"]["sources"]
    ):
        raise ValueError("A typed experience needs original evidence")
    if (
        set(record["situation"]) != set(AXES)
        or not record["boundary"]
        or not record["intervention"]
    ):
        raise ValueError("Missing decision conditions, boundary, or action")
    outcome = record["outcome"]
    for k in ("formed", "delivered", "adopted", "verified", "correct_delivery"):
        if outcome[k] is not None and type(outcome[k]) is not bool:
            raise ValueError("Outcomes are observed true/false or unknown")
    if record["kind"] == "Counterexample" and not record.get("against"):
        raise ValueError("Unbound counterexample")
    status = record["effect"]
    if status not in ("Effective", "Ineffective", "Conditional", "Unknown"):
        raise ValueError("Unknown effect classification")
    if status != "Unknown":
        matched = record.get("paired") or []
        target = record.get("expected_product")
        if not target or not matched:
            raise ValueError(
                "An effect label requires a specified objective and a paired comparison"
            )
        for p in matched:
            sides = [p[k] for k in ("control", "treatment")]
            if (
                not p.get("checkpoint")
                or not p.get("metric")
                or len({s.get("source") for s in sides if s.get("source")}) != 2
                or any(
                    s.get("checkpoint") != p["checkpoint"] or type(s.get("value")) is not bool
                    for s in sides
                )
            ):
                raise ValueError(
                    "Comparison lacks distinct source-linked results from one checkpoint"
                )
        contrasts = {int(p["treatment"]["value"]) - int(p["control"]["value"]) for p in matched}
        if status == "Effective" and (
            contrasts != {1} or not (outcome["adopted"] and outcome["verified"])
        ):
            raise ValueError("No matched gain with verified adoption")
        if status == "Ineffective" and (1 in contrasts or outcome["verified"] is None):
            raise ValueError("Unmeasured or favorable effect")
        if status == "Conditional" and (
            1 not in contrasts
            or not contrasts & {0, -1}
            or len({p.get("condition") for p in matched if p.get("condition")}) < 2
        ):
            raise ValueError(
                "Conditional effect needs distinct supported and counterexample contexts"
            )
    return record


def seal(directory, records, parent=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    items = {r["id"]: deepcopy(validate(r)) for r in records}
    if len(items) != len(records) or any(
        r["against"] not in items or items[r["against"]]["kind"] == "Counterexample"
        for r in items.values()
        if r["kind"] == "Counterexample"
    ):
        raise ValueError("Duplicate identity or dangling counterexample")
    body = {"parent": parent, "objects": items}
    revision = identity(body)
    head = directory / "HEAD"
    with (directory / ".lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        tip = head.read_text().strip() if head.exists() else None
        if tip == revision:
            load(directory, revision)
            return revision
        if tip != parent:
            raise ValueError("Stale experience version")
        if parent and not set(load(directory, parent)) <= items.keys():
            raise ValueError("Retain earlier identities; retire or revise by version")
        tmp = directory / (revision + ".tmp")
        tmp.write_text(json.dumps(body, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        os.replace(tmp, directory / (revision + ".json"))
        pointer = directory / "HEAD.tmp"
        pointer.write_text(revision + "\n")
        os.replace(pointer, head)
    return revision


def load(directory, revision):
    if (
        not isinstance(revision, str)
        or len(revision) != 64
        or any(c not in "0123456789abcdef" for c in revision)
    ):
        raise ValueError("Invalid experience version")
    data = json.loads((Path(directory) / (revision + ".json")).read_bytes())
    if identity(data) != revision:
        raise ValueError("Modified historical experience")
    return data["objects"]


def retrieve(records, stage, state, *, limit=2):
    current = context(stage, state)
    observed = {(axis, v) for axis, vals in current.items() for v in vals}
    options = [r for r in records.values() if r["kind"] == STAGES[stage] and r.get("active", True)]
    frequency = Counter(
        (axis, v) for r in options for axis, values in r["situation"].items() for v in values
    )
    menus = [
        {o["operation"] for o in c["operations"]} for c in state.get("candidates", {}).values()
    ]
    ranked = []
    for r in options:
        ops = set(r["intervention"]["operations"]) - {"KEEP"}
        if stage == "response" and ops and not any(ops <= m for m in menus):
            continue
        if any((x["axis"], x["fact"]) not in observed for x in r["required"]) or any(
            (x["axis"], x["fact"]) in observed for x in r["excluded"]
        ):
            continue
        best = None
        for witness in r["contexts"]:
            antecedents = {(axis, v) for axis, vals in witness.items() for v in vals}
            match = observed & antecedents
            if not any(a in ("project", "work", "anomaly") for a, v in match):
                continue
            if stage == "response" and not any(a == "anomaly" for a, v in match):
                continue
            def weight(x):
                return 0.25 + math.log((len(options) + 1) / (1 + frequency.get(x, 0)))
            score = sum(weight(x) for x in sorted(match)) / sum(
                weight(x) for x in sorted(observed | antecedents)
            )
            if best is None or score > best[0]:
                best = (
                    score,
                    sorted(match),
                    sorted(antecedents - observed),
                    sorted(observed - antecedents),
                )
        if best:
            ranked.append((best[0], r["id"], r, best))
    cards = []
    for _, rid, r, (_, match, absent, extra) in sorted(ranked, key=lambda x: (-x[0], x[1]))[
        : min(max(limit, 0), 2)
    ]:
        counters = [
            c for c in records.values() if c["kind"] == "Counterexample" and c["against"] == rid
        ]
        cards.append(
            dict(
                id=rid,
                stage=stage,
                matched=match,
                historical_conditions_missing=absent,
                current_differences=extra,
                action=r["advice"],
                boundary=r["boundary"],
                negative_evidence=[c["boundary"] for c in counters[:1]],
                evidence_level=r["evidence"]["level"],
                effect=r["effect"],
                independent_value_established=r["effect"] in ("Effective", "Conditional"),
            )
        )
    return cards
