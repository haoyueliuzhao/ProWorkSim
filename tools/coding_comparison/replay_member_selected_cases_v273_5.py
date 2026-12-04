"""Check each selected name from the member's split public tests, preserving exact test source."""

import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_public_examples_v273_5 as study
from close_organization_admission_v273_2 import bundle
from prepare_initial_panel_v266 import ROOT, read, save
from proworksim.repository_sources_v054 import tree_manifest
from proworksim import software_public_regressions as public
from run_managed_coding import Actor, runtime

ART = study.ART / "separate-public-cases"
PLAN = ART / "protocol.json"
TASK = study.parent.SYMPY
EP = study.GEN / study.parent.DESIGN / TASK / "episode"
REQUEST = EP / "public-test-rpc/test-0004/request.json"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    q = read(REQUEST)
    sel = q["public_test_selection"]
    (path,) = sel["targets"]
    if sel["kind"] != "sympy" or not public.is_test_module(path):
        raise ValueError("Expected the member's public SymPy module")
    b = bundle(EP, q["source_reference"], q["tree_sha256"])
    names = [f.name for f in ast.parse(b["files"][path]).body if isinstance(f, ast.FunctionDef)]
    picked = sorted(
        n for n in names if n.startswith("test_") and any(k in n for k in sel["keywords"])
    )
    if len(picked) < 2 or any(sum(n in v for v in names) != 1 for n in picked):
        raise ValueError("The individual native keyword must identify exactly one function")
    plan = dict(
        original_request=str(REQUEST.relative_to(ROOT)),
        request_sha256=study.parent.file_sha(REQUEST),
        implementation=study.parent.file_sha(__file__),
        source=q["source_reference"],
        tree=q["tree_sha256"],
        test_path=path,
        member=q["actor_id"],
        selected_names=picked,
        products=["candidate", "original_with_member_test"],
        design="Independently execute every top-level public test named by the model's fourth actual selection, one native keyword at a time. Exact version, stock image, same test source, no new test helpers, no communication to the active member. Isolated original comparison overlays only that test module.",
        limit="Up to two isolated actors concurrently, four minutes per diagnostic cell; unresolved cells stay unknown. No model calls, hidden inputs or changes to the live session. Supplemental result only.",
    )
    save(PLAN, plan)
    return plan


def execute(p, item):
    product, name = item
    dest = ART / (product + "-" + name + ".json")
    if dest.exists():
        return read(dest)
    q = read(REQUEST)
    data = bundle(EP, p["source"], p["tree"])
    path = p["test_path"]
    row = read(study.PLAN)["cases"][TASK]["row"]
    scratch = study.GEN / "scratch"
    scratch.mkdir(exist_ok=True, parents=True)
    record = dict(product=product, test=name, status="technical_unknown")
    with TemporaryDirectory(dir=scratch, prefix="separate-public-") as tmp:
        folder = Path(tmp) / "actor"
        actor = Actor(row, folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=205, hard_seconds=240)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member=p["member"], live_members=lambda: (p["member"],)
            )
            base = actor.baseline
            if product == "candidate":
                files, meta = data["files"], data["entry_metadata"]
            else:
                files = {**base["files"], path: data["files"][path]}
                meta = {**base["entry_metadata"], path: data["entry_metadata"][path]}
            tree = tree_manifest(files, meta)["tree_sha256"]
            sel = dict(kind="sympy", targets=[path], keywords=[name])
            source = (
                p["source"]
                if product == "candidate"
                else dict(object_id="original-product-with-member-test", version_id=tree)
            )
            if product == "candidate" and tree != p["tree"]:
                raise ValueError("Candidate identity mismatch")
            out = actor.test(
                files=files,
                entry_metadata=meta,
                request={
                    **q,
                    "public_test_selection": sel,
                    "call_index": 1,
                    "tree_sha256": tree,
                    "source_reference": source,
                    "hard_deadline_monotonic": deadline.hard_at,
                },
            )
            ex = out["execution"]
            if (
                ex["input_tree_sha256"] != tree
                or ex.get("hidden_evaluator")
                or ex["public_test_selection"] != sel
            ):
                raise ValueError("Wrong comparison source or selection")
            nodes, errors = public.case_facts(out, files)
            identifier = path + "::" + name
            record.update(
                status=nodes[identifier] if set(nodes) == {identifier} else "technical_unknown",
                tree=tree,
                source=source,
                observer=ex["test_evidence"].get("observer_sha256"),
                stdout_sha256=ex["stdout_sha256"],
                wall_seconds=ex["wall_seconds"],
                timeout=ex.get("timed_out", False),
                errors=errors,
                nodes=nodes,
            )
        except Exception as exc:
            record["error"] = repr(exc)[:450]
        finally:
            actor.close()
            receipt = folder / "cleanup.json"
            record["owned_actor_removed"] = (
                receipt.is_file() and read(receipt).get("owned_actor_removed") is True
            )
    save(dest, record)
    return record


def run():
    p = read(PLAN)
    if p["implementation"] != study.parent.file_sha(__file__) or p[
        "request_sha256"
    ] != study.parent.file_sha(REQUEST):
        raise ValueError("Frozen split replay changed")
    items = [(v, n) for n in p["selected_names"] for v in p["products"]]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda x: execute(p, x), items))
    save(
        ART / "results.json",
        dict(
            cases=[
                dict(product=x["product"], test=x["test"], status=x["status"], error=x.get("error"))
                for x in results
            ],
            api_calls=0,
            all_owned_removed=all(x["owned_actor_removed"] for x in results),
            provenance="Independent post-selection research replay. No autonomous task or admission outcome is replaced.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
