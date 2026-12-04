"""Recover historical raw comparisons and independently exercise the repaired live write/read path."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from proworksim import software_public_regressions as reg
from proworksim.repository_sources_v054 import tree_manifest
from run_managed_coding import ComparedActor, runtime

ART = ROOT / "artifacts/osa-public-verification-v273-2"
GEN = RUN / "generation/osa-public-verification-v273-2"
OLD = ROOT / "artifacts/osa-public-verification-v273-1"


def bundle(ep, ex):
    ref = ex["source_reference"]
    actor = ex["actor_id"]
    p = (
        ep
        / "prepared/world/control/versions"
        / ref["object_id"]
        / ref["version_id"]
        / (actor + ".json")
    )
    b = read(p)
    if tree_manifest(b["files"], b["entry_metadata"])["tree_sha256"] != ex["input_tree_sha256"]:
        raise ValueError("Archived source content differs from the executed tree")
    return b


def same_execution(a, b):
    return (
        a["argv"] == b["argv"]
        and a["public_test_selection"] == b["public_test_selection"]
        and a["test_evidence"]["observer_sha256"] == b["test_evidence"]["observer_sha256"]
        and a["command_executed"]
        and b["command_executed"]
        and not (a["timed_out"] or b["timed_out"] or a["hidden_evaluator"] or b["hidden_evaluator"])
    )


def recover():
    result = []
    for task, r in read(OLD / "protocol.json")["cases"].items():
        ep = ROOT / read(OLD / "autonomous" / (task + ".json"))["episode"]
        baseline = read(ep / "actor/initial-tree.json")
        rows = []
        for f in sorted((ep / "public-test-rpc").glob("*/response.json")):
            cand = read(f)
            comp = (cand.get("baseline_comparison") or {}).get("test_file_control")
            if not comp:
                continue
            folder = ep / "actor/baseline-comparisons" / comp["comparison_id"]
            replies = [(p, read(p)) for p in sorted((folder / "actor/rpc").glob("*-response.json"))]
            found = [
                (p, z["result"])
                for p, z in replies
                if isinstance(z.get("result"), dict) and "execution" in z["result"]
            ]
            if len(found) != 1:
                raise ValueError("Missing or ambiguous original-code execution")
            path, b = found[0]
            ex = cand["execution"]
            ref = b["execution"]
            if not same_execution(ex, ref) or ref["input_tree_sha256"] != comp["reference_tree"]:
                raise ValueError("Original and candidate refer to different tests")
            files = bundle(ep, ex)["files"]
            overlays = {**baseline["files"], **{p: files[p] for p in comp["paths"]}}
            observed = reg.case_facts(b, overlays)
            control = reg.test_contrast(
                reg.case_facts(cand, files),
                dict(nodes=observed[0], errors=observed[1]),
                comp["paths"],
                files,
                baseline["files"],
            )
            if not all(
                sha256(x["groups"]["public_repository_tests"]["output"].encode()).hexdigest()
                == x["execution"]["stdout_sha256"]
                for x in (b, cand)
            ):
                raise ValueError("Output digest mismatch")
            rows.append(
                dict(
                    test=f.parent.name,
                    actor=ex["actor_id"],
                    source=ex["source_reference"],
                    tree=ex["input_tree_sha256"],
                    passed=cand["passed"],
                    original_tree=ref["input_tree_sha256"],
                    original_stdout=ref["stdout_sha256"],
                    candidate_stdout=ex["stdout_sha256"],
                    raw_original=str(path.relative_to(ROOT)),
                    raw_candidate=str(f.relative_to(ROOT)),
                    model_saw_status=comp["status"],
                    offline_recovered=control,
                )
            )
        result.append(dict(task=task, rows=rows))
    save(ART / "recovered.json", dict(rows=result, model_calls=0, sent_to_workers=False))
    return result


def live(task):
    plan = read(OLD / "protocol.json")
    ep = ROOT / read(OLD / "autonomous" / (task + ".json"))["episode"]
    last = next(x for x in recover() if x["task"] == task)["rows"][-1]
    response = ROOT / last["raw_candidate"]
    recorded = read(response)
    req = read(response.with_name("request.json"))
    ex = recorded["execution"]
    b = bundle(ep, ex)
    GEN.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=GEN) as dest:
        folder = Path(dest) / "actor"
        actor = ComparedActor(plan["cases"][task]["row"], folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=380, hard_seconds=450)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(
                scheduled_member=ex["actor_id"], live_members=lambda: (ex["actor_id"],)
            )
            replies = []
            for n in (1, 2):
                res = actor.test(
                    files=b["files"],
                    entry_metadata=b["entry_metadata"],
                    request={**req, "call_index": n, "hard_deadline_monotonic": deadline.hard_at},
                )
                c = res["baseline_comparison"]["test_file_control"]
                assert (
                    c["status"] == "compared"
                    and c["changed_definitions"] == last["offline_recovered"]["changed_definitions"]
                )
                replies.append(c)
            comps = list((folder / "baseline-comparisons").glob("*/observations.json"))
            assert replies[0]["comparison_id"] == replies[1]["comparison_id"]
            cache = folder / "baseline-comparisons" / replies[0]["comparison_id"]
            assert (cache / "reference-time.json").is_file() and read(cache / "observations.json")[
                "stdout"
            ] == replies[0]["baseline_stdout"]
            assert len(list((cache / "actor/rpc").glob("*-response.json"))) > 0
            result = dict(
                task=task,
                selected=ex["public_test_selection"],
                candidate=ex["input_tree_sha256"],
                reference=replies[0]["reference_tree"],
                same_selection_replayed_twice=True,
                cached_observations=len(comps),
                reference_time=read(cache / "reference-time.json"),
                changed_definitions=replies[0]["changed_definitions"],
                model_calls=0,
            )
        finally:
            actor.close()
        assert read(folder / "cleanup.json")["owned_actor_removed"]
        result["owned_actor_removed"] = True
        save(ART / "real-controls" / (task + ".json"), result)


if __name__ == "__main__":
    if sys.argv[1:] == ["recover"]:
        recover()
    else:
        live(sys.argv[1])
