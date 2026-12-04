"""Isolate the legacy Python 3.9 Iterable lookup using unchanged worker-authored public tests."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from proworksim.repository_sources_v054 import tree_manifest
from proworksim import software_public_regressions as public
from close_organization_admission_v273_2 import bundle
from run_managed_coding import Actor, runtime
import run_verification_design_v273_3 as parent

V = "osa-sympy-public-runtime-v273-4"
ART = ROOT / "artifacts" / V
GEN = RUN / "generation" / V
PLAN = ART / "protocol.json"
PROBE = "sympy/stats/tests/test_pws_diagnostic_abc.py"
CONTROL = """import collections
import warnings
from collections.abc import Iterable


def test_reference_identity():
    assert vars(collections).get("Iterable") is Iterable


def test_other_deprecation_is_reported():
    warnings.warn_explicit("Independent diagnostic deprecation", DeprecationWarning,
                           "sympy/core/function.py", 1, module="sympy.core.function")


def test_wrong_assertion_is_reported():
    assert 2 + 2 == 5
"""
# Only a Python 3.9 legacy name with the exact existing ABC is provided. Do not modify warning rules,
# SymPy's test functions, its assumptions or any implementation of CDF or differentiation.
ADAPTER = b"""
import sys as _pws_abc_sys
if _pws_abc_sys.version_info[:2] == (3, 9):
    import collections as _pws_old_collection
    from collections.abc import Iterable as _pws_iterable
    if "Iterable" not in vars(_pws_old_collection):
        _pws_old_collection.Iterable = _pws_iterable
"""


class CompatibilityActor(Actor):
    @staticmethod
    def public_unittest_observer(base):
        return Actor.public_unittest_observer(base) + ADAPTER


def freeze():
    if PLAN.exists():
        return read(PLAN)
    cases = {}
    task = parent.SYMPY
    for arm in (parent.CURRENT, parent.DESIGN):
        rec = read(parent.ART / "runs" / arm / (task + ".json"))
        ep = ROOT / rec["episode"]
        lock = read(ep / "closure/terminal-code/lock.json")
        for reply in reversed(sorted((ep / "public-test-rpc").glob("*/response.json"))):
            raw = read(reply)
            ex = raw["execution"]
            comp = (raw.get("baseline_comparison") or {}).get("test_file_control") or {}
            if (
                ex["actor_id"] != "member_001"
                or ex["input_tree_sha256"] != lock["tree_sha256"]
                or comp.get("status") != "compared"
            ):
                continue
            cases[arm] = dict(
                source=str(reply.relative_to(ROOT)),
                episode=str(ep.relative_to(ROOT)),
                selection=ex["public_test_selection"],
                public_arg_vector=ex["argv"],
                source_ref=ex["source_reference"],
                candidate_tree=ex["input_tree_sha256"],
                original_with_tests=comp["reference_tree"],
                paths=comp["paths"],
                original_observer=ex["test_evidence"]["observer_sha256"],
                input_sha=parent.file_sha(reply.with_name("request.json")),
                output_sha=parent.file_sha(reply),
            )
            break
    if len(cases) != 2:
        raise ValueError("No matching tests on both final versions")
    slots = [
        (a, product, env)
        for a in cases
        for product in ("original", "candidate")
        for env in ("stock", "alias")
    ]
    slots.extend([("controls", "baseline", e) for e in ("stock", "alias")])
    p = dict(
        task=task,
        cases=cases,
        slots=slots,
        adapter_sha256=sha256(ADAPTER).hexdigest(),
        control_tests_sha256=sha256(CONTROL.encode()).hexdigest(),
        implementation_sha256=parent.file_sha(__file__),
        model_calls=0,
        parallel=2,
        per_actor_soft_seconds=150,
        per_actor_hard_seconds=175,
        design="Last actually executed member_001 selection on the exact final tree in each v273.3 SymPy arm. Replay the same unchanged test files/command on original and candidate, in the fixed image and in a separate Python-3.9 child interpreter with only collections.Iterable bound to its standard collections.abc object. No change to warning filters or scoring.",
        interpretation="Diagnostic only. Removing the named exception without a relevant passing assertion is not a successful public verification. Leave both autonomous gate verdicts unchanged, even if the isolated execution succeeds.",
    )
    save(PLAN, p)
    return p


def execute(slot, plan):
    arm, product, env = slot
    name = "-".join(slot)
    dest = ART / "receipts" / (name + ".json")
    if dest.exists():
        return read(dest)
    rec = dict(arm=arm, product=product, environment=env, status="technical_unknown", model_calls=0)
    s = plan["cases"][parent.DESIGN if arm == "controls" else arm]
    ep = ROOT / s["episode"]
    p = ROOT / s["source"]
    if (
        parent.file_sha(p) != s["output_sha"]
        or parent.file_sha(p.with_name("request.json")) != s["input_sha"]
    ):
        raise ValueError("Frozen test changed")
    old_request = read(p.with_name("request.json"))
    row = read(parent.PLAN)["cases"][plan["task"]]["row"]
    GEN.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=name + "-", dir=GEN) as tmp:
        folder = Path(tmp) / "actor"
        actor = (CompatibilityActor if env == "alias" else Actor)(row, folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(
                soft_seconds=plan["per_actor_soft_seconds"],
                hard_seconds=plan["per_actor_hard_seconds"],
            )
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member="member_001", live_members=lambda: ("member_001",)
            )
            base = actor.baseline
            if arm == "controls":
                if PROBE in base["files"]:
                    raise ValueError("Control path collision")
                files = {**base["files"], PROBE: CONTROL}
                md = {
                    **base["entry_metadata"],
                    PROBE: dict(kind="file", encoding="utf-8", mode="100644"),
                }
                selection = {"kind": "sympy", "targets": [PROBE]}
            else:
                candidate = bundle(ep, s["source_ref"], s["candidate_tree"])
                if product == "original":
                    files = {**base["files"], **{k: candidate["files"][k] for k in s["paths"]}}
                    md = {
                        **base["entry_metadata"],
                        **{k: candidate["entry_metadata"][k] for k in s["paths"]},
                    }
                else:
                    files, md = candidate["files"], candidate["entry_metadata"]
                selection = s["selection"]
            tree = tree_manifest(files, md)["tree_sha256"]
            if (
                arm != "controls"
                and tree != s["candidate_tree" if product == "candidate" else "original_with_tests"]
            ):
                raise ValueError("Product or tests changed")
            reply = actor.test(
                files=files,
                entry_metadata=md,
                request={
                    **old_request,
                    "call_index": 1,
                    "actor_id": "member_001",
                    "tree_sha256": tree,
                    "source_reference": {
                        "object_id": "v2734-public-diagnostic",
                        "version_id": tree,
                    },
                    "hard_deadline_monotonic": deadline.hard_at,
                    "public_test_selection": selection,
                },
            )
            ex = reply["execution"]
            if (
                ex["input_tree_sha256"] != tree
                or ex.get("hidden_evaluator")
                or ex["public_test_selection"] != selection
            ):
                raise ValueError("Wrong executed source")
            if arm != "controls" and ex["argv"] != s["public_arg_vector"]:
                raise ValueError("Frozen public test command changed")
            nodes, details = public.case_facts(reply, files)
            rec.update(
                status="timeouts"
                if ex.get("timed_out")
                else "executed"
                if ex["command_executed"] and nodes
                else "technical_unknown",
                tree=tree,
                nodes=nodes,
                details=details,
                counts=ex["counts"],
                selection=selection,
                command=ex["argv"],
                wall_seconds=ex["wall_seconds"],
                observer=ex["test_evidence"].get("observer_sha256"),
                stdout_sha256=ex["stdout_sha256"],
                returncode=ex["returncode"],
            )
        except Exception as exc:
            rec["error"] = repr(exc)[:500]
        finally:
            actor.close()
            cleanup = folder / "cleanup.json"
            rec["owned_actor_removed"] = (
                cleanup.is_file() and read(cleanup).get("owned_actor_removed") is True
            )
        save(dest, rec)
    return rec


def run():
    p = read(PLAN)
    if parent.file_sha(__file__) != p["implementation_sha256"]:
        raise ValueError("Frozen diagnostic changed")
    with ThreadPoolExecutor(2) as pool:
        jobs = {pool.submit(execute, s, p): s for s in p["slots"]}
        rows = []
        for f in as_completed(jobs):
            rows.append(f.result())
    records = {(r["arm"], r["product"], r["environment"]): r for r in rows}
    pairs = []
    for arm in p["cases"]:
        for product in ("original", "candidate"):
            a, b = [records[arm, product, e] for e in ("stock", "alias")]
            if all(r["status"] == "executed" for r in (a, b)):
                assert (
                    a["tree"] == b["tree"]
                    and a["command"] == b["command"]
                    and a["observer"] != b["observer"]
                )
            pairs.append(
                dict(
                    arm=arm,
                    product=product,
                    stock=a["status"],
                    alias=b["status"],
                    nodes=[
                        dict(
                            node=n,
                            stock=a.get("nodes", {}).get(n),
                            alias=b.get("nodes", {}).get(n),
                            stock_error=a.get("details", {}).get(n, {}).get("exception"),
                            alias_error=b.get("details", {}).get(n, {}).get("exception"),
                        )
                        for n in sorted(a.get("nodes", {}).keys() | b.get("nodes", {}).keys())
                    ],
                )
            )
    cs = [records["controls", "baseline", e] for e in ("stock", "alias")]
    healthy = (
        all(
            v["status"] == "executed"
            and v["nodes"].get(PROBE + "::test_other_deprecation_is_reported") == "error"
            and v["nodes"].get(PROBE + "::test_wrong_assertion_is_reported") == "failed"
            for v in cs
        )
        and cs[1]["nodes"].get(PROBE + "::test_reference_identity") == "passed"
    )
    save(
        ART / "results.json",
        dict(
            pairs=pairs,
            controls_valid=healthy,
            all_owned_actors_removed=all(r["owned_actor_removed"] for r in rows),
            executed=sum(r["status"] == "executed" for r in rows),
            total=len(rows),
            api_calls=0,
            changes_solver_or_official_result=False,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
