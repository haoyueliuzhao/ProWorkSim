"""Collect the three original logical episodes and audit model-selected public checks on exact versions."""

import ast
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
from proworksim.repository_sources_v054 import tree_manifest
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import software_public_regressions as public
import report_organization_gate_v273 as raw_gate
from run_repaired_admission_v273_2 import ART, PLAN, ARM


def bundle(ep, ref, tree):
    folder = ep / "prepared/world/control/versions" / ref["object_id"] / ref["version_id"]
    for f in sorted(folder.glob("*.json")):
        data = read(f)
        if tree_manifest(data["files"], data["entry_metadata"])["tree_sha256"] == tree:
            return data
    raise ValueError("No matching immutable version: " + str(ref))


def definition(node, files):
    path, _, target = node.partition("::")
    name = target.split("::")[-1].partition("[")[0]
    code = files.get(path, "")
    if not code or not name:
        return None
    try:
        parsed = ast.parse(code)
    except SyntaxError:
        return None
    fn = next(
        (
            v
            for v in ast.walk(parsed)
            if isinstance(v, (ast.FunctionDef, ast.AsyncFunctionDef)) and v.name == name
        ),
        None,
    )
    if fn is None:
        return None
    segment = ast.get_source_segment(code, fn)
    return dict(
        path=path,
        name=name,
        line=fn.lineno,
        source_sha256=sha256(segment.encode()).hexdigest(),
        assertion_count=sum(isinstance(v, ast.Assert) for v in ast.walk(fn)),
        cdf_calls=[
            v.lineno
            for v in ast.walk(fn)
            if isinstance(v, ast.Call)
            and (
                isinstance(v.func, ast.Name)
                and v.func.id in {"cdf", "_cdf"}
                or isinstance(v.func, ast.Attribute)
                and v.func.attr in {"cdf", "_cdf"}
            )
        ],
        public_behavior_names=sorted(
            {
                v.id
                for v in ast.walk(fn)
                if isinstance(v, ast.Name)
                and v.id
                in {
                    "cdf",
                    "Laplace",
                    "Normal",
                    "min_lines",
                    "threshold",
                    "duplicate_code",
                    "linter",
                }
            }
        ),
    )


def changes(a, b):
    return sorted(
        p
        for p in set(a["files"]) | set(b["files"])
        if a["files"].get(p) != b["files"].get(p)
        or a["entry_metadata"].get(p) != b["entry_metadata"].get(p)
    )


def visible_comparisons(value):
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return
    if isinstance(value, list):
        for item in value:
            yield from visible_comparisons(item)
    elif isinstance(value, dict):
        tree = value.get("reference_tree") or value.get("reference")
        if (
            isinstance(tree, str)
            and len(tree) == 64
            and value.get("status") in {"compared", "reference_unavailable"}
        ):
            counts = value.get("changed_definitions", value.get("changed_check_outcomes"))
            yield (tree, value["status"], counts)
        else:
            for nested in value.values():
                if isinstance(nested, (dict, list, str)):
                    yield from visible_comparisons(nested)


def exposures(ep):
    # Link the exact tool call chosen by the model to the next agent requests on the same member.
    by_actor = {}
    calls = {}
    for p in sorted((ep / "api").glob("*/request.json")):
        a = read(p)
        q = a["payload"]
        if q.get("usage_id") != "agent" or not p.with_name("response.json").exists():
            continue
        body = read(p.with_name("response.json"))
        member = q["member_id"]
        related = [
            c
            for m in q["wire"]["messages"]
            if m["role"] in {"tool", "user"}
            for c in visible_comparisons(m.get("content", ""))
        ]
        by_actor.setdefault(member, []).append((a["time"], q["request_id"], related))
        for t in body["choices"][0]["message"].get("tool_calls") or []:
            calls[(member, t["id"])] = a["time"]
    return calls, by_actor


def exposure(lookup, member, tool_id, control):
    if not control:
        return None
    calls, by_actor = lookup
    made = calls.get((member, tool_id))
    if made is None:
        return dict(status="no_producer_identity", next_request=None)
    later = sorted((n for n in by_actor[member] if n[0] > made), key=lambda n: n[0])
    match = (control["reference_tree"], control["status"], control.get("changed_definitions"))
    ids = [rid for _, rid, seen in later if match in seen]
    return dict(
        later_requests=len(later),
        next_request=later[0][1] if later else None,
        on_next_request=bool(later and later[0][1] in ids),
        first_exact_presentation=ids[0] if ids else None,
        scope="Matched reference, status and changed-test counts in a user/tool message. This does not show how the member interpreted it.",
    )


def test_records(ep, terminal):
    lk = read(ep / "closure/terminal-code/lock.json")
    orig = read(ep / "actor/initial-tree.json")
    out = []
    lookup = exposures(ep)
    outcomes = read(ep / "boundary.json")["outcomes"]
    ids = iter(
        (o["worker_id"], o["decision"]["model_tool_call_id"])
        for o in outcomes
        if (o.get("decision") or {}).get("action") in {"run_tests", "run_patch_review_tests"}
        and ((o.get("response") or {}).get("result") or {}).get("executed")
    )
    for f in sorted((ep / "public-test-rpc").glob("*/response.json")):
        raw = read(f)
        ex = raw["execution"]
        tree = ex["input_tree_sha256"]
        ref = ex["source_reference"]
        if ex.get("hidden_evaluator") or ex.get("managed_request_sha256") is None:
            raise ValueError("Expected a bound public test")
        b = bundle(ep, ref, tree)
        nodes = public.case_facts(raw, b["files"])[0]
        c = (raw.get("baseline_comparison") or {}).get("test_file_control") or {}
        actor, tool_id = next(ids)
        if actor != ex["actor_id"]:
            raise ValueError("Public test identity mismatch")
        shown = exposure(lookup, actor, tool_id, c)
        pathset = set(c.get("paths", []))
        edited = {}
        for path in pathset:
            before = public.test_definitions(orig["files"].get(path, ""))
            after = public.test_definitions(b["files"].get(path, ""))
            for n, v in after.items():
                if before.get(n) != v:
                    edited[path + "::" + n] = True
        refnodes = {}
        if c.get("status") == "compared":
            cached = read(
                ep / "actor/baseline-comparisons" / c["comparison_id"] / "observations.json"
            )
            if cached["stdout"] != c["baseline_stdout"]:
                raise ValueError("Comparison receipt mismatch")
            refnodes = cached["nodes"]
        selected = {}
        for node, status in nodes.items():
            is_edited = node.partition("[")[0] in edited
            if is_edited or status == "passed":
                selected[node] = dict(
                    candidate=status,
                    original=refnodes.get(node),
                    changed_test=is_edited,
                    definition=definition(node, b["files"]),
                )
        delta = changes(b, terminal)
        out.append(
            dict(
                request=f.parent.name,
                tester=ex["actor_id"],
                source=ref,
                tree=tree,
                final_source=lk["source_reference"],
                same_final_tree=tree == lk["tree_sha256"],
                product_differences_from_final=[p for p in delta if not public.is_test_module(p)],
                test_only_differences_from_final=[p for p in delta if public.is_test_module(p)],
                execution_counts=ex["counts"],
                selection=ex["public_test_selection"],
                changed_definitions=c.get("changed_definitions"),
                reference_status=c.get("status"),
                presentation=shown,
                reference_reason=c.get("reason"),
                named_observations=selected,
                stdout_sha256=ex["stdout_sha256"],
            )
        )
    return out


def assemble():
    plan = read(PLAN)
    rows = []
    inspections = {}
    for task, spec in plan["cases"].items():
        rec = read(ART / "interruption/continuations" / (task + ".json"))
        if rec["status"] != "closed" or rec["replayed"] != rec["original_paid_calls"]:
            raise ValueError("Cannot grade an incomplete continuation")
        ep = ROOT / rec["episode"]
        link = ART / "autonomous" / (task + ".json")
        if link.is_file() and read(link) != rec:
            raise ValueError("Original logical episode already accounted differently")
        save(link, rec)
        row = clone_function(raw_gate.evaluate, {**vars(raw_gate), "ART": ART})(task, spec)
        rows.append(row)
        if not task.startswith("scikit-"):
            lk = read(ep / "closure/terminal-code/lock.json")
            inspections[task] = test_records(
                ep, bundle(ep, lk["source_reference"], lk["tree_sha256"])
            )
        else:
            inspections[task] = dict(
                ordered_transitions=row["transitions"],
                tests=row["tests"],
                source_unchanged=row["source_tree"] == row["final_tree"],
            )
    with sqlite3.connect("file:" + str(ROOT / plan["ledger"]) + "?mode=ro", uri=True) as db:
        actual = db.execute(
            "select count(*),sum(tokens),sum(amount) from calls where arm=? and status='settled'",
            (ARM,),
        ).fetchone()
        unpaid = db.execute(
            "select count(*) from calls where arm=? and status='pending'", (ARM,)
        ).fetchone()[0]
    totals = {
        k: sum(r["usage"]["settled"][k] for r in rows) for k in ("calls", "tokens", "nanoyuan")
    }
    if tuple(totals.values()) != actual or unpaid:
        raise ValueError("Final cash reconciliation failed")
    save(
        ART / "new-admission.json",
        dict(
            rows=rows,
            fully_admitted=all(r["verdict"] == "met" for r in rows),
            usage=totals,
            scope="Automatic receipt summary; final gate adjudication also checks named public assertions and source identity.",
        ),
    )
    save(ART / "assertion-evidence.json", inspections)


def seal_review():
    """Record the review of this specific completed campaign, including the test-only follow-up."""
    plan = read(PLAN)
    result = read(ART / "new-admission.json")
    checks = read(ART / "assertion-evidence.json")
    diagnostic = read(ART / "reporter-readout-control.json")
    scikit, pylint, sympy = (
        "scikit-learn__scikit-learn-14629",
        "pylint-dev__pylint-4970",
        "sympy__sympy-13878",
    )
    results = {r["task"]: r for r in result["rows"]}
    if results[scikit]["verdict"] != "met" or not checks[scikit]["source_unchanged"]:
        raise ValueError("This recorded review needs reconsideration")
    p_final = checks[pylint][-1]
    if not p_final["same_final_tree"] or p_final["changed_definitions"] != {
        "same_observed_failure": 1,
        "passes_on_both": 1,
    }:
        raise ValueError("Unexpected final Pylint evidence")
    if not all(
        list(r["selected"].values()).count("passed") == 2 for r in diagnostic["rows"].values()
    ):
        raise ValueError("The test-only readout control changed")
    passed_cdf = {
        n
        for c in checks[sympy]
        for n, v in c["named_observations"].items()
        if v["candidate"] == "passed" and v.get("definition") and v["definition"]["cdf_calls"]
    }
    if passed_cdf != {"sympy/stats/tests/test_continuous_rv.py::test_NormalDistribution"}:
        raise ValueError("Inspect all newly passed CDF assertions")
    sym_case = plan["cases"][sympy]["row"]
    issue = read(sym_case["configuration"]["path"])["public_task"]["problem_statement"]
    if "as is the case for Normal and Uniform presently" not in issue:
        raise ValueError("Public issue did not establish the scope of this control")
    criteria = {scikit: "met", pylint: "unmet", sympy: "unmet"}
    learned = {}
    funds = {}
    with sqlite3.connect("file:" + str(ROOT / plan["ledger"]) + "?mode=ro", uri=True) as db:
        funds["settled_nanoyuan"] = db.execute(
            "select sum(amount) from calls where status='settled'"
        ).fetchone()[0]
        funds["pending_nanoyuan"] = db.execute(
            "select coalesce(sum(amount),0) from calls where status='pending'"
        ).fetchone()[0]
        for arm, count, tokens, amount in db.execute(
            "select arm,count(*),sum(tokens),sum(amount) from calls where status='settled' and (arm like 'v273%' or arm like 'v274%') group by arm"
        ):
            learned[arm] = dict(calls=count, tokens=tokens, nanoyuan=amount)
    spent = funds["settled_nanoyuan"] - plan["original_spent_nanoyuan"]
    if sum(r["nanoyuan"] for r in learned.values()) != spent:
        raise ValueError("Shared budget attribution differs")
    recs = {t: read(ART / "interruption/continuations" / (t + ".json")) for t in criteria}
    owned = {}
    seen_old = {r["object"] for r in read(ART / "interruption/actor-cleanup.json")["objects"]}
    for t, r in recs.items():
        ep = ROOT / r["episode"]
        for f in (ep.parent.parents[2]).glob("recovery/*/" + t + "/episode/actor/**/created.json"):
            c = read(f)
            removed = f.with_name("cleanup.json")
            owned[c["id"]] = removed.exists() and read(removed).get("owned_actor_removed") is True
        if not read(ep / "actor/cleanup.json").get("owned_actor_removed"):
            raise ValueError("Pending episode cleanup")
    if not all(owned.values()) or funds["pending_nanoyuan"]:
        raise ValueError("Pending tagged resources or provider charges")
    presentation = {
        t: dict(
            comparisons=sum(x["reference_status"] == "compared" for x in checks[t]),
            had_next_member_call=sum(
                x["reference_status"] == "compared"
                and (x.get("presentation") or {}).get("later_requests", 0) > 0
                for x in checks[t]
            ),
            exact_on_next=sum(
                bool((x.get("presentation") or {}).get("on_next_request")) for x in checks[t]
            ),
        )
        for t in (pylint, sympy)
    }
    save(
        ART / "final-verdict.json",
        dict(
            admitted=False,
            criteria=criteria,
            admission_sha256=sha256((ART / "new-admission.json").read_bytes()).hexdigest(),
            public_assertions_sha256=sha256(
                (ART / "assertion-evidence.json").read_bytes()
            ).hexdigest(),
            model_visible_comparisons=presentation,
            judgments={
                scikit: "Worker 001 handed off patch-2, 002 tested and accepted it, 001 submitted the original content. See ordered receipts.",
                pylint: "The edited zero-threshold test passed on both versions and the positive control failed on both. A separate one-line reporter-access diagnostic made both tests green on both products. There was no model-selected discriminator.",
                sympy: "The passing NormalDistribution CDF assertion is about an already implemented control explicitly named in the issue. No passing targeted public assertion on a requested distribution. Final selected tests encountered the legacy collections compatibility warning.",
            },
            engineering_gate_count=1,
            diagnostic_tasks=3,
            official_panel_metric=None,
            interruption=dict(
                original_responses=sum(r["original_paid_calls"] for r in recs.values()),
                exact_replayed=sum(r["replayed"] for r in recs.values()),
                charges_for_replay=0,
                verified_prior_objects=len(seen_old),
                restored_attempt_cleanup_receipts=len(owned),
            ),
            ledger={
                **funds,
                "at_open_available_nanoyuan": plan["available_at_open_nanoyuan"],
                "current_round_nanoyuan": spent,
                "remaining_nanoyuan": plan["cash_ceiling_nanoyuan"]
                - funds["settled_nanoyuan"]
                - funds["pending_nanoyuan"],
                "stages": learned,
            },
            hold="Engineering gate not met. The 12 preselected tasks retain 36 planned entries. No experience-enabled worker was dispatched.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["seal"]:
        seal_review()
    else:
        assemble()
