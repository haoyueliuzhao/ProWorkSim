"""Test an issue-sourced example index without selecting a distribution or modifying public execution."""

from pathlib import Path
from types import SimpleNamespace
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim import software_public_example_graph as example
import run_verification_design_v273_3 as parent
import public_example_session as session

V = "osa-issue-example-verification-v273-5"
ART = ROOT / "artifacts" / V
GEN = RUN / "generation" / V
PLAN = ART / "protocol.json"


def lane(arm):
    return V + "-" + arm


def freeze():
    if PLAN.exists():
        return read(PLAN)
    previous = read(parent.PLAN)
    cases = previous["cases"]
    issued = []
    witnesses = []
    nodes_by_task = {}
    for t, spec in cases.items():
        issue = read(spec["row"]["configuration"]["path"])["public_task"]["problem_statement"]
        nodes = example.expression_nodes(issue)
        nodes_by_task[t] = nodes
        if len(nodes) >= 2:
            issued.append(dict(task=t, arm=parent.DESIGN))
        else:
            rec = read(parent.ART / "runs" / parent.DESIGN / (t + ".json"))
            ep = ROOT / rec["episode"]
            if rec["status"] != "closed":
                raise ValueError("Missing completed unchanged-case evidence")
            messages = (
                read(ep / "public-verification-messages.json")
                if (ep / "public-verification-messages.json").is_file()
                else []
            )
            witnesses.append(
                dict(
                    task=t,
                    prior_status=rec["status"],
                    episode=rec["episode"],
                    examples=len(nodes),
                    previous_messages=[q["payload_sha256"] for q in messages],
                    paid_calls=rec["usage"]["settled"]["calls"],
                    unchanged_rule="With fewer than two distinct eligible public examples the native session delegates to the identical previous worker view for the entire task. No extra prompt or action.",
                )
            )
    files = set(previous["frozen_files"]) | {
        str(Path(__file__).resolve().relative_to(ROOT)),
        str(Path(session.__file__).relative_to(ROOT)),
        str(Path(example.__file__).relative_to(ROOT)),
    }
    with sqlite3.connect("file:" + str(ROOT / previous["ledger"]) + "?mode=ro", uri=True) as db:
        spent, held = db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()
    if held:
        raise ValueError("Unreconciled earlier dispatches")
    plan = dict(
        **{
            k: previous[k]
            for k in (
                "model",
                "thinking",
                "team_tokens",
                "ledger",
                "cash_ceiling_nanoyuan",
                "cases",
                "preregistered_success",
            )
        },
        revision=V,
        slots=issued,
        unchanged_witnesses=witnesses,
        previous="osa-verification-design-v273-3/case-view",
        opening_settled_nanoyuan=spent,
        available_at_freeze=previous["cash_ceiling_nanoyuan"] - spent,
        frozen_files={f: parent.file_sha(ROOT / f) for f in files},
        published_examples={
            t: [{k: v for k, v in n.items() if k != "shape"} for n in ns]
            for t, ns in nodes_by_task.items()
        },
        engineering_question="Does an unranked, source-linked list of explicit public issue examples help a worker isolate a named test under the unchanged original environment?",
        scope="Run one prospective branch for each of the original three issues whose public text can activate the new logic. Compare to the frozen same-cut case-view continuation. Reuse the previous receipts only on tasks statically incapable of activating it. This is sequential development, not a randomized estimate.",
        rule="Only literal fenced public expressions/assertions in source order plus optional imports; at most the first 16 displayed, each source-linked. No CPU probe, recommended distribution, hidden fact, post-run error or verified answer in the model input. Links describe source mentions only. Same tool permissions, rights, cash and 3M maximum per engineering continuation.",
        advance="All three engineering criteria must be supported, with reused witnesses and newly executed cases identified separately. If qualified, adapt the common presentation identically in the 12-task three-arm v275 panel. Otherwise keep formal generation gated. One new attempt per affected task.",
    )
    save(PLAN, plan)
    return plan


def control():
    p = read(PLAN)
    previous = read(parent.PLAN)
    baseline = read(parent.ART / "cpu-control.json")
    if any(previous["cases"][t] != p["cases"][t] for t in p["cases"]):
        raise ValueError("Starting worlds differ")
    minimal = "\n".join(
        ["Two public inputs", "```python", "call(4)", "```", "```", "call(8)", "```"]
    )
    nodes = example.expression_nodes(minimal)
    assert len(nodes) == 2 and not example.expression_nodes("An inline statement only.")
    card = dict(
        receipt="public",
        candidate_source={"version_id": "v2"},
        cases=[dict(node="tests/test_case.py::test_item", candidate={"outcome": "failed"})],
    )
    evidence = example.graph(
        nodes, card, {"tests/test_case.py": "def test_item():\n    assert call(4) == 1\n"}
    )
    assert (
        evidence["shown"][0]["exact_expression_in_reported_test_source"]
        == ["tests/test_case.py::test_item"]
        and not evidence["shown"][1]["exact_expression_in_reported_test_source"]
    )
    assert (
        example.graph(nodes[:1], card, {}) is None
        and example.graph(
            nodes, dict(card, cases=[dict(node="x", candidate={"outcome": "passed"})]), {}
        )
        is None
    )
    for row in baseline["rows"]:
        t = row["task"]
        spec = p["cases"][t]
        issue = read(spec["row"]["configuration"]["path"])["public_task"]["problem_statement"]
        selected = example.expression_nodes(issue)
        assert all(n["verbatim"].strip() in issue.replace("\r\n", "\n") for n in selected)
        if len(selected) < 2:
            assert (
                example.extend(
                    row["new_view"], selected, row["new_view"]["public_verification"], {}
                )
                is row["new_view"]
            )
    save(
        ART / "cpu-control.json",
        dict(
            passed=True,
            model_calls=0,
            cases={t: len(v) for t, v in p["published_examples"].items()},
            unchanged_witnesses=p["unchanged_witnesses"],
            checks=[
                "Identical saved worlds and team limits",
                "Published issue text only",
                "Exact syntax link distinguished from a different input",
                "A single example or an already passing receipt adds no extra view",
            ],
        ),
    )


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["freeze"]:
        freeze()
    elif args == ["control"]:
        control()
    else:
        slots = tuple((q["task"], q["arm"]) for q in read(PLAN)["slots"])
        ctx = {
            **vars(parent),
            "V": V,
            "ART": ART,
            "GEN": GEN,
            "PLAN": PLAN,
            "SLOTS": slots,
            "lane": lane,
            "presentation": SimpleNamespace(
                **{**vars(parent.presentation), "with_feedback": session.with_feedback}
            ),
            "__file__": __file__,
        }
        if args == ["run"]:
            clone_function(parent.run, ctx)()
        elif args[:1] == ["worker"]:
            clone_function(parent.worker, ctx)(*args[1:])
