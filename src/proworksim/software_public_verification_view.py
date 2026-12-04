"""Present the observed outcomes of the same worker-authored public checks on two versions."""

from . import software_public_regressions as regression

GUIDE = (
    "Choose one behavior explicitly required by the public issue. State what you would observe on the original "
    "and on the candidate, and how you know the observation mechanism works on a positive example. "
    "Check that the instrument actually records the property under test. A matching output can be compatible "
    "with different internal actions. If one check combines several claims or an unrelated failure prevents "
    "the assertion from running, you can create a separate small public test for one claim and run it by name. "
    "Use the public project interfaces and preserve normal warnings and assertions. Choose and execute your own "
    "next action; another person is useful only if they can obtain independent evidence on the relevant version."
)


def observed(outcome, error):
    row = {"outcome": outcome or "not_observed"}
    if outcome in {"failed", "error"}:
        row.update(
            failure_phase=error.get("phase"),
            exception=error.get("exception"),
            location=error.get("project_site"),
            detail=(error.get("detail") or "")[:260],
            assertion_failure_reported=error.get("assertion_observed"),
        )
    return row


def case_view(raw, request, bundle, baseline, reference):
    """Use only a completed, bound public comparison. The reference is the same test overlay."""
    ex = raw.get("execution") or {}
    comp = raw.get("baseline_comparison") or {}
    control = comp.get("test_file_control") or {}
    selected = ex.get("public_test_selection")
    if (
        not ex.get("command_executed")
        or ex.get("timed_out")
        or ex.get("hidden_evaluator")
        or ex.get("input_tree_sha256") != request.get("tree_sha256")
        or ex.get("source_reference") != request.get("source_reference")
        or ex.get("actor_id") != request.get("actor_id")
        or comp.get("candidate_tree") != request.get("tree_sha256")
        or comp.get("baseline_tree") != baseline["tree"]["tree_sha256"]
        or selected != comp.get("selection")
        or selected != request.get("public_test_selection")
        or control.get("status") != "compared"
        or not reference
        or reference.get("source") != "original_code_with_candidate_tests"
        or reference.get("stdout") != control.get("baseline_stdout")
    ):
        return None
    files = bundle["files"]
    names = set()
    for path in control.get("paths", ()):
        if path not in files or not regression.is_test_module(path):
            return None
        old = regression.test_definitions(baseline["files"].get(path, ""))
        for name, source in regression.test_definitions(files[path]).items():
            if old.get(name) != source:
                names.add(path + "::" + name)
    nodes, errors = regression.case_facts(raw, files)
    rows = []
    for node, outcome in nodes.items():
        if node.partition("[")[0] not in names:
            continue
        before = reference["nodes"].get(node)
        if before is None:
            kind = "missing_original_observation"
        elif before == "passed" and outcome == "passed":
            kind = "same_passing_check"
        elif before in {"failed", "error"} and outcome == "passed":
            kind = "candidate_passes_original_fails"
        elif before == "passed" and outcome in {"error", "failed"}:
            kind = "candidate_only_failure"
        else:
            kind = "neither_version_passed"
        rows.append(
            dict(
                node=node,
                relation=kind,
                original=observed(before, reference["errors"].get(node, {})),
                candidate=observed(outcome, errors.get(node, {})),
            )
        )
    if not rows:
        return None
    rows.sort(key=lambda r: (r["relation"] == "same_passing_check", r["node"]))
    return dict(
        source="executed public tests",
        member=ex["actor_id"],
        selection=selected,
        candidate_source=ex["source_reference"],
        candidate_tree=comp["candidate_tree"],
        original_with_same_tests=control["reference_tree"],
        test_files=list(control["paths"]),
        receipt=control["comparison_id"],
        cases=rows[:8],
        additional_cases=len(rows[8:]),
    )


def feedback(card, previous):
    """Compare only named cases from this same member's earlier tests; never carry results onto a newer tree."""
    earlier = {x["node"]: x for x in (previous or {}).get("cases", ())}
    same = []
    if (
        previous
        and previous["member"] == card["member"]
        and previous["candidate_tree"] != card["candidate_tree"]
    ):
        same = [
            x["node"]
            for x in card["cases"]
            if x["node"] in earlier and x["relation"] == earlier[x["node"]]["relation"]
        ]
    unresolved = any(
        r["relation"] not in {"candidate_passes_original_fails"} for r in card["cases"]
    )
    return dict(
        public_verification=card,
        same_named_result_on_previous_tested_tree=same,
        verification_guidance=GUIDE
        if unresolved
        else "Inspect what the original failure reached and what the passing assertion demonstrates. The comparison alone does not establish requirement coverage.",
    )
