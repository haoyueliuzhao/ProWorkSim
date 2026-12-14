"""Aggregate only observed public cases. Baseline, private reports and final grading stay distinct."""

from collections import Counter, defaultdict
from hashlib import sha256
import ast
import json
from pathlib import PurePosixPath

from .software_public_test_history import failure_details
from .software_work_test_evidence import node_outcomes

CASE_JOURNAL_REVISION = 2


def key(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def case_facts(reply, files):
    ex = reply["execution"]
    if not ex.get("executed") or not ex.get("source_reference"):
        return {}, {}
    event = dict(
        kind="test",
        executed=ex["executed"],
        source_reference=ex["source_reference"],
        public_execution=reply,
    )
    nodes = node_outcomes(event, files)
    return nodes, failure_details(event, nodes)


def is_test_module(path):
    p = PurePosixPath(path)
    return (
        not p.is_absolute()
        and ".." not in p.parts
        and p.suffix == ".py"
        and (
            "tests" in p.parts
            or p.stem.startswith(("test_", "unittest_"))
            or p.stem.endswith("_test")
        )
    )


def original_with_test_assets(baseline, files, metadata, selected):
    """Compare original product with identical selected tests, supporting fixtures and test data."""

    def asset(name):
        path = PurePosixPath(name)
        return (
            not path.is_absolute()
            and ".." not in path.parts
            and (
                is_test_module(name)
                or path.name == "conftest.py"
                or bool({"test", "tests"}.intersection(path.parts[:-1]))
            )
        )

    base, meta = baseline["files"], baseline["entry_metadata"]
    changed = {
        k
        for k in base.keys() | files.keys()
        if asset(k) and (base.get(k) != files.get(k) or meta.get(k) != metadata.get(k))
    }
    paths = sorted(changed | set(selected))
    if any(
        not asset(k)
        or (k in files and metadata.get(k, {}).get("kind") != "file")
        or (k in base and meta.get(k, {}).get("kind") != "file")
        for k in paths
    ):
        raise ValueError("unsupported_test_asset")
    copied = [k for k in paths if k in files]
    removed = [k for k in paths if k not in files]
    original = dict(base)
    entries = dict(meta)
    for k in copied:
        original[k], entries[k] = files[k], metadata[k]
    for k in removed:
        original.pop(k, None)
        entries.pop(k, None)
    return original, entries, dict(copied=copied, removed=removed)


def test_definitions(text):
    definitions = {}

    def visit(body, prefix):
        for item in body:
            if isinstance(item, ast.ClassDef):
                visit(item.body, prefix + item.name + "::")
            elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                definitions[prefix + item.name] = ast.dump(item)

    try:
        visit(ast.parse(text).body, "")
    except (SyntaxError, ValueError, RecursionError):
        return {}
    return definitions


def test_contrast(candidate, recorded, paths, files, originals):
    groups = defaultdict(list)
    changed = set()
    for path in paths:
        original = test_definitions(originals.get(path, ""))
        changed.update(
            path + "::" + name
            for name, body in test_definitions(files[path]).items()
            if original.get(name) != body
        )
    for node, current in candidate[0].items():
        if node.partition("::")[0] not in paths:
            continue
        before = recorded["nodes"].get(node)
        if before == "passed" and current == "passed":
            outcome = "passes_on_both"
        elif before in {"failed", "error"} and current == "passed":
            outcome = "failure_to_pass"
        elif before == "passed" and current in {"failed", "error"}:
            outcome = "pass_to_failure"
        elif before in {"failed", "error"} and current in {"failed", "error"}:
            old = recorded["errors"].get(node, {})
            same = old.get("signature") and old["signature"] == candidate[1].get(node, {}).get(
                "signature"
            )
            outcome = "same_observed_failure" if same else "both_fail"
        else:
            outcome = "incomparable"
        groups[outcome].append(node)
    edited = {
        k: [n for n in names if n.partition("[")[0] in changed] for k, names in groups.items()
    }
    return dict(
        counts={k: len(v) for k, v in groups.items()},
        changed_definitions={k: len(v) for k, v in edited.items() if v},
        examples={
            k: sorted(v, key=lambda n: (n not in edited[k], n))[:2] for k, v in groups.items()
        },
        interpretation="The same test files were run on original product code. Passing on both does not distinguish the change.",
    )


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


def incomplete_check(counts):
    """A missing case trace alone cannot establish a failed product assertion."""
    if counts.get("tests_run") == 0:
        if (counts.get("errors") or 0) > 0:
            return (
                "test_start_error",
                "No case ran. Inspect the first collection, import or setup error in read_test_result and compare with baseline before retrying. A smaller valid target may isolate the problem.",
            )
        if counts.get("collected") == 0:
            return (
                "no_cases_collected",
                "Zero cases collected. Verify the target, selectors and test discovery rules. A plain script is not a test. Add a discoverable assertion or select an existing test before retrying.",
            )
        return (
            "no_cases_executed",
            "No case ran. Check skips, filters and setup in the report before retrying.",
        )
    return (
        "incomplete_case_evidence",
        "Case evidence is incomplete. Read the report for the failure or interruption before deciding whether to retry.",
    )


def journal(event, receipt, files, *, comparison=None, nodes=None):
    if nodes is None:
        nodes = node_outcomes(event, files)
    public = event.get("public_execution") or {}
    ex = public.get("execution") or {}
    details = failure_details(event, nodes)
    if comparison is None:
        comparison = public.get("baseline_comparison") or {}
    bound = (
        comparison.get("candidate_tree") == receipt["tree_hash"]
        and comparison.get("selection") == receipt["selection"]
    )
    changed = set(comparison.get("changed_test_files", [])) if bound else set()
    tags = (
        comparison.get("failures", {}) if bound and comparison.get("status") == "compared" else {}
    )
    failed = {}
    for node, status in nodes.items():
        if status not in {"failed", "error"}:
            continue
        detail = details.get(node) or {}
        amended = node.partition("::")[0] in changed
        failure_stage = (
            detail.get("phase") if detail.get("phase") in {"setup", "teardown"} else None
        )
        if amended and not failure_stage and detail.get("exception") not in (None, "unclassified"):
            failure_stage = (
                "assertion" if detail.get("assertion_observed") else "exception_in_test_call"
            )
        failed[node] = dict(
            classification="also_on_baseline"
            if receipt["on_baseline_content"]
            else "changed_or_new_test"
            if amended
            else tags.get(node, "uncompared"),
            exception=detail.get("exception", "unclassified"),
            site=detail.get("project_site"),
            detail=detail.get("detail") or status,
            sequence=receipt["test_sequence"],
            report=receipt.get("test_id"),
            failure_stage=failure_stage,
            signature=detail.get("signature"),
        )
    passed = [n for n, v in nodes.items() if v == "passed"]
    selection_marker = "@selection/" + key(receipt["selection"])[:20]
    counts = ex.get("counts") or {}
    if receipt["execution_status"] == "PASSED":
        passed.append(selection_marker)
    elif receipt["execution_status"] == "FAILED" and (
        not failed or len(failed) < ((counts.get("failed") or 0) + (counts.get("errors") or 0))
    ):
        exception, explanation = incomplete_check(counts)
        failed[selection_marker] = dict(
            classification="uncompared",
            exception=exception,
            site=None,
            detail=explanation,
            sequence=receipt["test_sequence"],
            report=receipt.get("test_id"),
        )
    return {"revision": CASE_JOURNAL_REVISION, "passed": passed, "failed": failed}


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
        buckets[
            (info["classification"], info["exception"], info["site"], info.get("failure_stage"))
        ].append((node, info))
    groups = []
    for kind, exc, site, stage in sorted(
        buckets, key=lambda k: (PRIORITY[k[0]], -len(buckets[k]), k[1], k[2] or "", k[3] or "")
    ):
        rows = buckets[(kind, exc, site, stage)]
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
        if node.startswith("@selection/"):
            groups[-1]["record_kind"] = "incomplete_selection_receipt"
        if stage:
            groups[-1]["failure_stage"] = stage
        if kind == "changed_or_new_test":
            groups[-1]["next_check"] = (
                "Inspect the changed test's initialization, arguments and traceback before attributing the exception to product code."
                if stage in {"setup", "teardown", "exception_in_test_call"}
                else "Check whether this assertion distinguishes original and candidate product behavior."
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
    visible = [{k: v for k, v in group.items() if k != "node_sequences"} for group in ordered[:4]]
    for group in visible:
        if group.get("record_kind") == "incomplete_selection_receipt":
            group["selection_receipt_marker"] = group.pop("node")
    # One representative per distinct group before allocating any repeated example.
    return dict(
        counts=dict(counts),
        open_count=sum(g["count"] for g in unresolved),
        total_groups=len(groups),
        groups=visible,
        other_groups=[
            {k: g[k] for k in ("id", "classification", "exception", "project_site", "count")}
            for g in ordered[4:]
        ],
        open_group_ids=[g["id"] for g in unresolved],
    )


def rerun_targets(groups, source, tests=None):
    """Bound a worker-facing batch to the tool's 16 targets; keep original receipts."""
    names = []
    selections = []
    for group in groups:
        if group["disposition"] or group["classification"] == "also_on_baseline":
            continue
        for node, sequence in group["node_sequences"].items():
            if node.startswith("@selection/"):
                row = (tests or {}).get(str(sequence), {})
                selection = row.get("selection")
                record = dict(
                    test_sequence=sequence,
                    group=group["id"],
                    report_id=row.get("test_id"),
                    observed=group.get("exception"),
                )
                if "selection" in row and node == "@selection/" + key(selection)[:20]:
                    record["rerun_arguments"] = (
                        {"selection": selection} if selection is not None else {}
                    )
                selections.append(record)
            else:
                names.append(dict(node=node, last_failure=sequence, group=group["id"]))
    if not names and not selections:
        return None
    return dict(
        source_reference=source,
        named_checks=names[:16],
        incomplete_selections=selections,
        remaining=len(names) - min(len(names), 16),
        action="Rerun named checks with their public frontend. For incomplete selections inspect the receipt first. Correct discovery or setup before retrying. Recorded arguments identify prior checks, not instructions to repeat them.",
    )


def public_test_design_feedback(receipt):
    """Describe what the worker's changed public check observed on the two code trees."""
    comp = receipt.get("baseline_comparison") or {}
    if comp.get("candidate_tree") != receipt.get("tree_hash") or comp.get(
        "selection"
    ) != receipt.get("selection"):
        return None
    c = comp.get("test_file_control") or {}
    if not c:
        return None
    feedback = dict(
        reference=c.get("reference_tree"), candidate=receipt["tree_hash"], status=c["status"]
    )
    if c["status"] != "compared":
        return {
            **feedback,
            "reason": c.get("reason", "reference_unavailable"),
            "meaning": "No result on original code for this exact check.",
        }
    changed = c.get("changed_definitions") or {}
    feedback["changed_check_outcomes"] = changed
    if changed and set(changed) == {"passes_on_both"}:
        feedback["repair_effect"] = "not_demonstrated_by_these_checks"
    feedback["cases"] = {k: c.get("examples", {}).get(k, [])[:1] for k in changed}
    if changed.get("failure_to_pass"):
        feedback["next"] = (
            "Inspect whether the original failure reached the intended behavior; preserve a known-working reference case."
        )
    elif any(changed.get(k) for k in ("same_observed_failure", "both_fail", "pass_to_failure")):
        feedback["next"] = (
            "Establish a working control with the repository's public test setup. Isolate one observable behavior per selectable check "
            "so an earlier exception or approximation cannot mask other findings. Inspect both traces before changing the product."
        )
    elif changed.get("passes_on_both"):
        feedback["next"] = (
            "The original also passes. Reproduce the issue through the entry, configuration and input named in its report. If an operation should stop, observe whether it actually runs; output alone can stay identical. Preserve a separate working control."
        )
    return feedback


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
        history.append((order, row["tree_hash"], journals[seq]))
    failed = {}
    for _, observed_tree, j in sorted(history, key=lambda v: v[0]):
        for node in j["passed"]:
            failed.pop(node, None)
        for node, info in j["failed"].items():
            prior = failed.get(node, {})
            if info["classification"] == "uncompared" and (
                prior.get("classification") == "regression"
                or (
                    prior.get("classification") == "also_on_baseline"
                    and prior["observed_tree"] == observed_tree
                    and info.get("signature")
                    and info["signature"] == prior.get("signature")
                    and info.get("site") == prior.get("site")
                )
            ):
                info = {**info, "classification": prior["classification"]}
            failed[node] = {**info, "observed_tree": observed_tree}
    return summarize(
        failed,
        audit.get("failure_dispositions", {}).get(key(target), {}),
        include_nodes=include_nodes,
    )
