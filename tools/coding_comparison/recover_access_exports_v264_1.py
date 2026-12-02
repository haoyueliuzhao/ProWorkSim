"""Re-export predeclared endpoints after native closure and grade only uncertain locked candidates."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import fcntl
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_react_access_v264_1 as batch
from proworksim import software_evidence_v262 as contract
from proworksim.repository_sources_v054 import RepositorySources
from proworksim.software_benchmark_candidates_v054 import (
    checked,
    read_episode_candidates,
    reference,
)
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.storage import Store

read, save = batch.read, batch.save


def reclose(task, arm):
    folder = batch.OUT / task / arm
    ep = folder / "episode"
    result = read(ep / "result.json")
    if result["status"] == "closed":
        checked(read(ep / "candidate-lock.json"))
        return ep, result
    boundary = read(ep / "boundary.json")
    deferred = ep / "closure/deferred-export.json"
    disk_failure = "No space left on device" in result.get("error", "")
    marked = (
        deferred.exists()
        and read(deferred)["task"] == task
        and read(deferred)["arm"] == arm
        and "FileExistsError" in result.get("error", "")
    )
    if not (disk_failure or marked):
        raise ValueError(f"Not a confirmed close-only export interruption: {result.get('error')}")
    assert boundary["status"] == "bounded_work_closed" and not boundary.get(
        "execution_integrity_failure"
    )
    assert read(ep / "actor/cleanup.json")["owned_actor_removed"] is True
    assert result["instance_id"] == task and not result.get("cleanup_errors")
    root = folder / "endpoint-recovery"
    root.mkdir(exist_ok=True)
    with (root / "export.lock").open("a") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        recorded = root / "verified.json"
        before = reference(ep / "prepared/world/control/state.json")
        if recorded.is_file():
            entry = read(recorded)
            assert entry["original_world"] == before
            checked(entry["candidate_lock"])
            new = Path(entry["derived_episode"])
            return new, read(new / "result.json")
        new = root / f"attempt-{1 + len(list(root.glob('attempt-*'))):02d}"
        (new / "control").mkdir(parents=True)
        old = Store(ep / "prepared/world")
        w = contract.World.__new__(contract.World)
        w._reads = []
        w._writes = []
        w.bundle_cache = BundleCache()
        w.store = SimpleNamespace(
            load=old.load, lock=old.lock, version_path=old.version_path, control=new / "control"
        )
        prepared = SimpleNamespace(
            world=w,
            case={"case_id": task},
            source_provider=RepositorySources(ep / "actor/source-manifest.json"),
        )
        native = batch.prior.prior.harness.base.repair.first.M.native
        prior_claim = ep / "prepared/world/control/v141-candidate-close.json"
        ref = native.lock_fixed_candidates(prepared, new / "closure", sdk_closed=True)
        locked = read(checked(ref))
        claimed = read(checked(locked["close_claim"]))
        if prior_claim.is_file():
            original = read(prior_claim)
            for key in (
                "task_id",
                "fixed_members",
                "designated_delivery_member",
                "terminal_source_reference",
                "delivery_source_reference",
            ):
                assert original[key] == claimed[key], key
        elif not marked:
            raise ValueError("A failed Git export must have an existing native close claim")
        pair = read_episode_candidates(ref)
        partial = ep / "closure/terminal-code/candidate-bundle.json"
        if partial.is_file():
            assert read(partial) == pair["terminal_code"]
        assert reference(ep / "prepared/world/control/state.json") == before
        assert claimed["designated_delivery_member"] == "member_001"
        with batch.cash.db() as db:
            amounts = db.execute(
                "select status,sum(tokens) from calls where method=? and task=? group by status",
                (batch.V + "/" + arm, task),
            ).fetchall()
        if any(status not in {"settled", "http_error", "released"} for status, _ in amounts):
            raise ValueError("Unsettled provider request at closed boundary")
        new_tokens = sum(n for status, n in amounts if status == "settled")
        osa = sum(
            read(p)["usage"]["total_tokens"] for p in (ep / "osa-api").glob("*/response.json")
        )
        (new / "actor").symlink_to((ep / "actor").resolve(), target_is_directory=True)
        save(new / "candidate-lock.json", ref)
        recovered = dict(
            status="closed",
            instance_id=task,
            arm=result["arm"],
            termination=boundary["termination_class"],
            prefix_tokens=result["prefix_tokens"],
            logical_tokens=result["prefix_tokens"] + new_tokens,
            osa_tokens=osa,
            started=result["started"],
            finished=result["finished"],
            basis="original native closed boundary; offline export of the designated member only",
        )
        save(new / "result.json", recovered)
        save(
            recorded,
            dict(
                raw_result=reference(ep / "result.json"),
                raw_boundary=reference(ep / "boundary.json"),
                original_world=before,
                existing_close_claim=reference(prior_claim) if prior_claim.exists() else None,
                deferred_export=reference(deferred) if marked else None,
                derived_episode=str(new),
                candidate_lock=ref,
                agrees_with_first_partial_bundle=partial.exists(),
                new_model_calls=0,
            ),
        )
        return new, recovered


def official_score(task, arm, kind, c):
    root = batch.OUT / task / arm
    for loc in (root / ("score-" + kind), root / ("retry-" + kind)):
        f = loc / "receipt.json"
        if f.is_file():
            x = read(f)
            if isinstance(x.get("resolved"), bool) and not x.get("cleanup_errors"):
                return x
    ep, _ = reclose(task, arm)
    path = root / ("project-disk-score-" + kind)
    if not (path / "receipt.json").exists():
        if path.exists():
            raise ValueError(f"Unfinished grading directory {path}")
        command, env = batch.prior.launch_spec(
            [str(Path(__file__).resolve()), "score", task, arm, kind, str(ep), str(path)]
        )
        env["TMPDIR"] = str(batch.OUT / "scratch")
        with (root / ("project-disk-" + kind + ".log")).open("ab") as f:
            subprocess.run(command, env=env, stdout=f, stderr=f, check=True)
    return read(path / "receipt.json")


def reconcile(tasks):
    raw = read(batch.ART / "outcomes.json") if (batch.ART / "outcomes.json").exists() else {}
    canonical = {}
    plan = read(batch.PLAN)
    cases = {c["task"]: c for c in plan["cases"]}
    for t in tasks:
        record = read(batch.ART / "blocks" / (t + ".json"))
        if not record.get("admitted"):
            continue
        rows = record["arms"]
        for arm, row in rows.items():
            new, meta = reclose(t, arm)
            if new != batch.OUT / t / arm / "episode":
                row.update(
                    {
                        k: meta[k]
                        for k in (
                            "status",
                            "termination",
                            "prefix_tokens",
                            "logical_tokens",
                            "osa_tokens",
                        )
                    }
                )
                row["raw_export_error"] = row.pop("error", None)
                row["generation_receipt"] = str(
                    (new / "result.json").relative_to(batch.OUT / t / arm)
                )
        # Limit concurrent official containers even when both endpoints of several arms need grading.
        jobs = [(a, k) for a in rows for k in ("code", "delivery")]
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(official_score, t, arm, kind, cases[t]) for arm, kind in jobs]
            for (arm, k), future in zip(jobs, futures):
                r = future.result()
                rows[arm][k] = {
                    n: r.get(n)
                    for n in (
                        "status",
                        "resolved",
                        "candidate_tree_sha256",
                        "error",
                        "cleanup_errors",
                    )
                }
        canonical[t] = record
        save(batch.ART / "canonical" / (t + ".json"), record)
    if raw and all(
        (batch.ART / "canonical" / (t + ".json")).is_file()
        for t, r in raw["rows"].items()
        if r["admitted"]
    ):
        data = {
            t: read(batch.ART / "canonical" / (t + ".json")) if r["admitted"] else r
            for t, r in raw["rows"].items()
        }
        save(batch.ART / "canonical-outcomes.json", {**raw, "rows": data})
    print(
        {
            t: {
                a: (
                    (s.get("code") or {}).get("resolved"),
                    (s.get("delivery") or {}).get("resolved"),
                )
                for a, s in record["arms"].items()
            }
            for t, record in canonical.items()
        },
        flush=True,
    )


if __name__ == "__main__":
    op = sys.argv[1]
    if op == "lock":
        ep, r = reclose(sys.argv[2], sys.argv[3])
        print(ep, r["termination"])
    elif op == "score":
        t, a, k, ep, output = sys.argv[2:]
        c = next(x for x in read(batch.PLAN)["cases"] if x["task"] == t)
        batch.official.main(
            SimpleNamespace(
                index=c["task_row"]["index"], kind=k, episode=Path(ep), output=Path(output)
            ),
            task_row=c["task_row"],
        )
    elif op == "run":
        ts = sys.argv[2:] or [
            t for t, v in read(batch.ART / "outcomes.json")["rows"].items() if v["admitted"]
        ]
        reconcile(ts)
    else:
        raise SystemExit(2)
