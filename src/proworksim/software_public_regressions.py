"""Aggregate only observed public cases. Baseline, private reports and final grading stay distinct."""

from collections import Counter, defaultdict
from hashlib import sha256
import json

from .software_public_test_history import failure_details
from .software_work_test_evidence import node_outcomes


def key(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def case_facts(reply, files):
    ex = reply["execution"]
    event = dict(
        kind="test",
        executed=ex["executed"],
        source_reference=ex["source_reference"],
        public_execution=reply,
    )
    nodes = node_outcomes(event, files)
    return nodes, failure_details(event, nodes)


def compare(baseline, candidate, files, base_files):
    """Classify a shared node only if the test file and executed command match."""
    old_nodes, old_details = baseline["nodes"], baseline["errors"]
    nodes, details = candidate
    results = {}
    for node, status in nodes.items():
        if status not in {"failed", "error"}:
            continue
        path = node.partition("::")[0]
        if path not in files or path not in base_files or files[path] != base_files[path]:
            results[node] = "changed_or_new_test"
        elif old_nodes.get(node) == "passed":
            results[node] = "regression"
        elif old_nodes.get(node) in {"failed", "error"} and node in details and node in old_details:
            old, new = old_details[node], details[node]
            # Source line numbers can move when code earlier in the file changes.
            unchanged = (
                old["signature"] == new["signature"]
                and (old.get("project_site") or "").split(":")[0]
                == (new.get("project_site") or "").split(":")[0]
            )
            results[node] = "also_on_baseline" if unchanged else "different_failure"
        else:
            results[node] = "uncompared"
    return results


def journal(event, receipt, files):
    nodes = node_outcomes(event, files)
    public = event.get("public_execution") or {}
    ex = public.get("execution") or {}
    details = failure_details(event, nodes)
    comparison = public.get("baseline_comparison") or {}
    matched = (
        comparison.get("candidate_tree") == receipt["tree_hash"]
        and comparison.get("selection") == receipt["selection"]
        and comparison.get("status") == "compared"
    )
    tags = comparison.get("failures", {}) if matched else {}
    failed = {}
    for node, status in nodes.items():
        if status not in {"failed", "error"}:
            continue
        detail = details.get(node) or {}
        failed[node] = dict(
            classification="also_on_baseline"
            if receipt["on_baseline_content"]
            else tags.get(node, "uncompared"),
            exception=detail.get("exception", "unclassified"),
            site=detail.get("project_site"),
            detail=detail.get("detail") or status,
            sequence=receipt["test_sequence"],
            report=receipt.get("test_id"),
        )
    passed = [n for n, v in nodes.items() if v == "passed"]
    selection_marker = "@selection/" + key(receipt["selection"])[:20]
    counts = ex.get("counts") or {}
    if receipt["execution_status"] == "PASSED":
        passed.append(selection_marker)
    elif receipt["execution_status"] == "FAILED" and (
        not failed or len(failed) < (counts.get("failed", 0) + counts.get("errors", 0))
    ):
        failed[selection_marker] = dict(
            classification="uncompared",
            exception="incomplete_case_evidence",
            site=None,
            detail="The command reported failures without a complete named case trace. Rerun this selection.",
            sequence=receipt["test_sequence"],
            report=receipt.get("test_id"),
        )
    return {"passed": passed, "failed": failed}


PRIORITY = {
    "regression": 0,
    "different_failure": 1,
    "changed_or_new_test": 2,
    "uncompared": 3,
    "also_on_baseline": 4,
}


def summarize(failures, dispositions=None, *, include_nodes=False):
    buckets = defaultdict(list)
    for node, info in failures.items():
        buckets[(info["classification"], info["exception"], info["site"])].append((node, info))
    groups = []
    for kind, exc, site in sorted(
        buckets, key=lambda k: (PRIORITY[k[0]], -len(buckets[k]), k[1], k[2] or "")
    ):
        rows = buckets[(kind, exc, site)]
        node, example = rows[0]
        # An explanation never silently covers new/replaced failures or another version.
        group = key([kind, exc, site, sorted((n, v["sequence"]) for n, v in rows)])[:16]
        reason = (dispositions or {}).get(group)
        groups.append(
            dict(
                id=group,
                classification=kind,
                exception=exc,
                project_site=site,
                count=len(rows),
                node=node,
                detail=example["detail"],
                test_sequence=example["sequence"],
                report_id=example["report"],
                disposition=reason,
            )
        )
        if include_nodes:
            groups[-1]["node_sequences"] = {n: v["sequence"] for n, v in rows}
    return groups


def presentation(groups):
    if not groups:
        return {}
    counts = Counter()
    for group in groups:
        counts[group["classification"]] += group["count"]
    unresolved = [
        g for g in groups if g["classification"] != "also_on_baseline" and not g["disposition"]
    ]
    ordered = sorted(
        groups, key=lambda g: (bool(g["disposition"]), PRIORITY[g["classification"]], -g["count"])
    )
    # One representative per distinct group before allocating any repeated example.
    return dict(
        counts=dict(counts),
        open_count=sum(g["count"] for g in unresolved),
        total_groups=len(groups),
        groups=ordered[:4],
        other_groups=[
            {k: g[k] for k in ("id", "classification", "exception", "project_site", "count")}
            for g in ordered[4:]
        ],
        open_group_ids=[g["id"] for g in unresolved],
    )


def owner_feedback(report, summary):
    pages = []
    for group in summary["groups"]:
        detail = group["detail"]
        pos = report["body"].find(json.dumps(detail, ensure_ascii=False)[1:-1])
        if pos < 0:
            pos = report["body"].find(detail)
        page = next((p for p in report["pages"] if p["start"] <= pos < p["end"]), None)
        if page:
            pages.append(
                dict(
                    group=group["id"],
                    tool="read_test_result",
                    report_id=report["report_id"],
                    page_index=page["index"],
                    cursor=page["cursor"],
                )
            )
    return dict(
        public_failure_groups=summary, detail_pages=pages, full_report_sha256=report["body_sha256"]
    )


def pending(world, actor, identity, *, include_nodes=False):
    audit = world.audit_state()
    journals = audit.get("public_case_journals", {})
    if not journals:
        return []
    target = identity["source_reference"]
    tree = world._tree_hash(actor, identity)
    versions = world.state["artifacts"][target["object_id"]]["versions"]
    target_time = versions[target["version_id"]]["logical_time"]
    history = []
    for seq, row in audit["tests"].items():
        if seq not in journals:
            continue
        ref = row["source_reference"]
        if row["tree_hash"] == tree:
            order = (1, 0, row["test_sequence"])
        elif ref["object_id"] == target["object_id"] and ref["version_id"] in versions:
            when = versions[ref["version_id"]]["logical_time"]
            if when >= target_time:
                continue
            order = (0, when, row["test_sequence"])
        else:
            continue
        history.append((order, journals[seq]))
    failed = {}
    for _, j in sorted(history, key=lambda v: v[0]):
        for node in j["passed"]:
            failed.pop(node, None)
        for node, info in j["failed"].items():
            if (
                info["classification"] == "uncompared"
                and node in failed
                and failed[node]["classification"] == "regression"
            ):
                info = {**info, "classification": "regression"}
            failed[node] = info
    return summarize(
        failed,
        audit.get("failure_dispositions", {}).get(key(target), {}),
        include_nodes=include_nodes,
    )
