"""Stage-specific organizational memory. Facts, hypotheses and comparative effects use different identities."""

from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import PurePosixPath
import re


def key(value):
    return sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def features(packet):
    issue = packet["issue"].lower()
    values = set()
    for name, pattern in {
        "compatibility": r"deprecat|compatib|previous version|regression|used to|backward",
        "exception": r"error:|traceback|raises?\b|exception",
        "public_output": r"output|display|print|render|warning",
        "type_contract": r"dtype|data type|instance of|typeerror|attribute|dataframe",
        "shape_index": r"index|shape|axis|dimension|column",
        "config_path": r"configuration|setting|file path|directory|filesystem",
        "numeric_edge": r"zero|negative|nan\b|infinity|edge case|precision",
        "user_example": r"```|>>>",
    }.items():
        if re.search(pattern, issue, re.I):
            values.add(name)
    code = [
        r
        for r in packet.get("code", [])
        if not r.get("is_test") and "test" not in r.get("path", "").lower()
    ]
    touched = {PurePosixPath(r["path"]).parent.as_posix() for r in code}
    if len(touched) > 1:
        values.add("multiple_source_directories")
    if len(touched) == 1:
        values.add("one_source_directory")
    if any(r.get("path", "") and r["path"] in packet["issue"] for r in code):
        values.add("issue_names_source_file")
    if packet.get("confirmed_prerequisites"):
        values.add("confirmed_work_dependency")
    if packet.get("relations"):
        values.add("static_import_reference")
    if len(packet.get("obligations", [])) >= 3:
        values.add("three_or_more_public_anchors")
    return sorted(values)


class ExperienceStore:
    def __init__(self, stage):
        self.stage = stage
        self.rules = {}
        self.log = []

    def apply(self, op, rid, record):
        if op not in {"ADD", "EDIT", "UPVOTE", "DOWNVOTE", "CONTRADICT", "DEPRECATE"}:
            raise ValueError("Unknown maintenance operation")
        if not record.get("source") or not record.get("conditions"):
            raise ValueError("A trace and applicable conditions are required")
        if record.get("level") == "E3" and not (
            record.get("paired_evidence") and record.get("comparison_endpoint")
        ):
            raise ValueError("Comparative endpoints required for E3")
        if record.get("level") not in ("E1", "E2", "E3"):
            raise ValueError("Unknown evidence scale")
        if op == "ADD":
            if rid in self.rules:
                raise ValueError("Rule already exists")
            self.rules[rid] = dict(
                id=rid,
                stage=self.stage,
                active=True,
                observations=[],
                support=[],
                counterexamples=[],
                contradictions=[],
                revisions=[],
                **record,
            )
        elif rid not in self.rules:
            raise ValueError("Unknown rule")
        r = self.rules[rid]
        if op == "EDIT":
            r["revisions"].append(
                dict(conditions=r["conditions"], advice=r["advice"], level=r["level"])
            )
            r.update(record)
        elif op in {"ADD", "UPVOTE"}:
            r["support"].append(record)
        elif op == "DOWNVOTE":
            r["counterexamples"].append(record)
        elif op == "CONTRADICT":
            r["contradictions"].append(record)
        elif op == "DEPRECATE":
            r["active"] = False
        self.log.append(
            dict(
                op=op,
                target=rid,
                source=record["source"],
                previous=self.log[-1]["digest"] if self.log else None,
            )
        )
        self.log[-1]["digest"] = key([self.log[-1], record])

    def export(self):
        return dict(
            stage=self.stage,
            version=key([self.stage, self.rules, self.log]),
            rules=self.rules,
            events=self.log,
        )


def retrieve(library, observed, *, legal=None, limit=2):
    """Weighted feature overlap, with at least one distinctive live antecedent; do not use outcomes to form a query."""
    observed = set(observed)
    rules = [r for r in library["rules"].values() if r["active"]]
    frequency = Counter(x for r in rules for x in set(r["conditions"]))
    ranked = []
    for r in rules:
        cond = set(r["conditions"])
        match = cond & observed
        if (
            not match
            or legal is not None
            and r.get("operations")
            and not any(set(r["operations"]) <= set(x) for x in legal)
        ):
            continue
        weights = {
            x: math.log((len(rules) + 1) / (1 + frequency.get(x, 0))) + 0.25
            for x in cond | observed
        }
        score = sum(weights[x] for x in match) / sum(weights.values())
        # A lone generic prior incident does not identify an appropriate response.
        if library["stage"] == "response" and not any(
            x.startswith(("trigger:", "pattern:", "receipt:")) for x in match
        ):
            continue
        ranked.append((score, r["id"], r, sorted(match)))
    ranked.sort(key=lambda v: (-v[0], v[1]))
    return [
        dict(
            id=r["id"],
            stage=library["stage"],
            conditions=r["conditions"],
            matched=m,
            advice=r["advice"],
            operations=r.get("operations", []),
            level=r["level"],
            counterexample_count=len(r["counterexamples"]) + len(r["contradictions"]),
            boundary=r.get("boundary", ""),
            score=round(s, 5),
        )
        for s, _, r, m in ranked[:limit]
    ]


def response_features(state):
    g = state["project_graph"]
    t = g.get("trigger") or {}
    o = state["organization_graph"]
    v = ["trigger:" + str(t.get("type", "unknown"))]
    if g.get("recent_public_test_receipts") or g.get("test"):
        v.append("receipt:public_test")
    if t.get("reason"):
        v.append("documented_trigger_reason")
    if any(w.get("dependencies") for w in o["work"].values()):
        v.append("has_dependency")
    if any(w.get("reviewer") for w in o["work"].values()):
        v.append("reviewer_assigned")
    if any(w.get("authors") for w in o["work"].values()):
        v.append("implementation_started")
    if state.get("resources", {}).get("available_tokens", 0) < 1000000:
        v.append("late_budget")
    if g.get("completed_public_cases"):
        v.append("receipt:partial_or_complete_cases")
    if g.get("peer_findings"):
        v.append("peer_finding_recorded")
    return sorted(set(v))
