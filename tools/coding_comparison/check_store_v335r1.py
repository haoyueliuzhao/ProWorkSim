"""Compare hot paths in private scratch copies of completed v335 worlds, no worker calls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import json
from time import perf_counter
from tempfile import TemporaryDirectory
from statistics import median
import shutil
from proworksim import software_coding_store as indexed
from proworksim.storage import Store, atomic_write
from proworksim.software_runtime_performance_v217_2 import CachedStore
from proworksim.software_benchmark_state_storage_v141 import streamed_digest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/coding-surface-v335r1"


def measure(store, n):
    times = []
    size = (store.control / "state.json").stat().st_size
    for _ in range(n):
        with store.lock():
            t = perf_counter()
            s = store.load()
            store.recover(s)
            digest = store.encoder.digest(s)
            store.save(s)
            times.append(perf_counter() - t)
    return dict(state_bytes=size, seconds=times, median_seconds=median(times), digest=digest)


def check(task):
    p = ROOT / "runs/local-v335/generation/Q-D" / task
    assert json.loads((p / "generation-status.json").read_bytes())["status"] == "closed"
    original = p / "episode/prepared/world/control"
    with TemporaryDirectory(prefix="pws-compact-") as tmp:
        root = Path(tmp)
        before = CachedStore(root)
        shutil.copytree(original / "versions", before.control / "versions")
        shutil.copyfile(original / "state.json", before.control / "state.json")
        s = before.load()
        # Materialize mirrors only in the disposable copy.
        Store.recover(before, s)
        original_digest = streamed_digest(s)
        old = measure(before, 2)
        assert old["digest"] == before.encoder.digest(s)
        del before
        new = indexed.CodingStore(root)
        t = perf_counter()
        new.recover(s)
        new.save(indexed.compact(s))
        setup = perf_counter() - t
        read0 = new.metrics["verified_bytes"]
        warm = measure(new, 3)
        assert new.metrics["verified_bytes"] == read0
        cold = indexed.CodingStore(root)
        restored = cold.load()
        assert cold.encoder.digest(restored) == warm["digest"]
        assert streamed_digest(indexed.expanded(cold, restored)) == original_digest
        tests = []
        if "pytest" in task:
            # Returned state is detached. The previous view must not affect later reads.
            snap = new.load()
            snap["clock"] += 1
            assert new.load()["clock"] == restored["clock"]
            tests.append("mutable isolation")
            a = next(a for a in s["artifacts"].values() if len(a["versions"]) > 1)
            current = new.current_path(a)
            raw = current.read_bytes()
            atomic_write(current, b"broken")
            new.recover(s)
            assert current.read_bytes() == raw
            tests.append("mirror restored")
            new.recover(s)
            trial = new.load()

            def fail(*_):
                raise InterruptedError("staging")

            new.fault_hook = fail
            try:
                new.put(trial, a["artifact_id"], b"orphan", "member_001")
            except InterruptedError:
                pass
            else:
                raise AssertionError("missed interrupted put")
            new.recover(s)
            assert (
                current.read_bytes() == raw
                and (
                    new.control
                    / "uncommitted"
                    / a["artifact_id"]
                    / trial["artifacts"][a["artifact_id"]]["current_version"]
                ).exists()
            )
            tests.append("orphan quarantined")
            new.recover(s)
            v = new.version_path(a, "v1")
            # Same length, new inode. Even a non-current version must be checked.
            atomic_write(v, b"!" + v.read_bytes()[1:])
            try:
                new.recover(s)
            except ValueError as exc:
                assert "Corrupt" in str(exc)
            else:
                raise AssertionError("missed changed version")
            tests.append("historical byte replacement rejected")
        return dict(
            task=task,
            old=old,
            new=warm,
            install_seconds=setup,
            verified_cold_bytes=read0,
            fresh_hot_version_bytes=0,
            exact_install_roundtrip=True,
            controls=tests,
        )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for task in ["pytest-dev__pytest-5809", "scikit-learn__scikit-learn-25931"]:
        report = check(task)
        print(report, flush=True)
        (OUT / (task + "-storage.json")).write_text(json.dumps(report, indent=2) + "\n")
