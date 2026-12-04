"""Reconcile the native comparisons, on-wire feedback and final candidate of the bounded repair trial."""

import ast
from collections import Counter, defaultdict
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, save
from close_organization_admission_v273_2 import bundle
import report_adaptation_admission as trace
from proworksim import software_repair_verification as repair
from verify_public_repair_probe import ART, TASK
from initial_budget_v266 import usage


def executed_sources(files, node):
    path, _, name = node.partition("::")
    unit = ast.parse(files[path])
    fn = unit
    for part in name.partition("[")[0].split("::"):
        fn = next(
            (
                q
                for q in fn.body
                if isinstance(q, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and q.name == part
            ),
            None,
        )
        if not fn:
            return {}
    functions = {
        q.name: q for q in unit.body if isinstance(q, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    direct = {
        n.func.id
        for n in ast.walk(fn)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in functions
    }
    return dict(
        case=ast.get_source_segment(files[path], fn),
        called_helpers={
            k: ast.get_source_segment(files[path], functions[k]) for k in sorted(direct)
        },
    )


def run(directory=ART):
    rec = read(directory / "live.json")
    path = directory / ("qualification-protocol.json" if directory == ART else "protocol.json")
    p = read(path)
    opening = p["account"] if directory == ART else p["opening_cash"]
    ep = ROOT / rec["episode"]
    ledger = account()
    bill = usage(TASK, rec["arm"], path=ROOT / ledger["ledger"])
    out = dict(
        generation=rec,
        closing_account=ledger,
        spent_nanoyuan=bill.get("settled", {}).get("nanoyuan", 0),
        shared_account_change_nanoyuan=ledger["paid"] - opening["paid"],
        billing_reconciled=bill == rec["usage"],
        official_code_score=None,
    )
    if rec["status"] != "closed":
        save(directory / "result.json", out)
        return
    lock = read(ep / "closure/terminal-code/lock.json")
    legal = ep / "closure/last-legal-delivery/lock.json"
    same = legal.exists() and all(
        read(legal).get(k) == lock[k] for k in ("files_sha256", "entry_metadata_sha256")
    )
    goal = repair.objective(p["case"]["row"])
    rows = []
    proofs = {}
    history = []
    module_cache = {}
    for f in sorted((ep / "public-test-rpc").glob("*/response.json")):
        n = f.parent.name
        reply = read(f)
        req = read(f.with_name("request.json"))
        ex = reply["execution"]
        assert (
            req["tree_sha256"] == ex["input_tree_sha256"]
            and req["actor_id"] == ex["actor_id"]
            and not ex["hidden_evaluator"]
        )
        c = reply.get("baseline_comparison") or {}
        ctl = c.get("test_file_control") or {}
        rows.append(
            dict(
                tree_hash=req["tree_sha256"],
                baseline_comparison=c,
                selection=req["public_test_selection"],
                test_sequence=req["call_index"],
            )
        )
        cases = (ctl.get("repair_verification") or {}).get("cases", [])
        source = req["source_reference"]
        record = dict(
            request=n,
            member=req["actor_id"],
            tree=ex["input_tree_sha256"],
            source=source,
            whole_command=ex["validation_status"],
            selection=req["public_test_selection"],
            comparison=ctl.get("status"),
            cases=cases,
        )
        if cases:
            cache = ep / "actor/baseline-comparisons" / ctl["comparison_id"] / "observations.json"
            orig = read(cache)
            assert orig["stdout"] == ctl["baseline_stdout"]
            record["reference_sha256"] = digest(cache)
            record["original_failures"] = {
                z["node"]: orig["errors"].get(z["node"])
                for z in cases
                if z["original"] in {"failed", "error"}
            }
        history.append(record)
        if req["tree_sha256"] == lock["tree_sha256"]:
            for z in cases:
                if z["evidence"] in {"target_assertion_changed", "positive_control"}:
                    if n not in module_cache:
                        module_cache[n] = bundle(ep, source, ex["input_tree_sha256"])["files"]
                    files = module_cache[n]
                    proofs[z["node"]] = executed_sources(files, z["node"])
    original = read(ep / "actor/initial-tree.json")["tree"]["tree_sha256"]
    final = repair.assess(rows, lock["tree_sha256"], goal, original)
    report = trace.account_trace(rec, ep, {"account": opening["ledger"]})
    result = read(ep / "boundary.json")["outcomes"]
    actions = Counter((o.get("decision") or {}).get("action") or "no_tool" for o in result)
    access = defaultdict(list)
    for q in (ep / "api").glob("*/request.json"):
        v = read(q)["payload"]
        if goal["id"] in json.dumps(v["wire"]["messages"]):
            access[v["member_id"]].append(v["request_id"])
    out.update(
        final_tree=lock["tree_sha256"],
        final_source=lock["source_reference"],
        same_tree_delivery=same,
        qualified_receipt=final,
        checked_sources=proofs,
        public_tests=history,
        worker_actions=actions,
        real_input_counts={k: len(v) for k, v in access.items()},
        replay=dict(
            provider_attempts=report["provider_attempts"],
            all_paid_bound=report["all_paid_bound"],
            action_origins_complete=not report["unmatched_tool_origins"],
            graphs=report["graphs_replay"],
            events=report["event_replay"],
            replay_index=report["replay_index"],
            sha256=report["index_sha256"],
        ),
        actor_removed=read(ep / "actor/cleanup.json")["owned_actor_removed"],
    )
    # The mechanical witness is one endpoint. The report independently inspects what the selected assertions observe.
    save(directory / "result.json", out)


if __name__ == "__main__":
    run(ART / "activity-revision" if sys.argv[1:] == ["activity"] else ART)
