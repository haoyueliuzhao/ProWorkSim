"""Verify immutable tree bytes, detached edits and version cache size using completed tasks."""

from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import json
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_store_v335r1 import ROOT, OUT
from proworksim.software_coding_store import VersionCache
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_benchmark_state_storage_v141 import streamed_digest
from proworksim.storage import atomic_write, json_bytes
from hashlib import file_digest


def sample(task):
    p = ROOT / "runs/local-v335/generation/Q-D" / task
    assert (p / "endpoints.json").exists()
    dirs = (p / "episode/prepared/world/control/versions").iterdir()
    versions = max(
        (sorted(d.glob("v*/*.json"), key=lambda f: int(f.parent.name[1:])) for d in dirs), key=len
    )[:4]
    expected = {}
    for path in versions:
        with path.open("rb") as f:
            expected[path] = file_digest(f, "sha256").hexdigest()

    def exercise(cache):
        for path in versions:
            x = cache.get(path)
            x["files"].clear()
            x["entry_metadata"].clear()
        times = []
        for path in versions:
            start = perf_counter()
            x = cache.get(path)
            times.append(perf_counter() - start)
            assert streamed_digest(x) == expected[path]
            del x
        return dict(
            resident_estimate_bytes=cache.size,
            second_pass_seconds=sum(times),
            hits=cache.hits,
            misses=cache.misses,
        )

    limit = 768 * 1024**2
    return dict(
        task=task,
        versions=len(versions),
        limit=limit,
        old=exercise(BundleCache(limit)),
        new=exercise(VersionCache(limit)),
    )


def mutations():
    with TemporaryDirectory() as tmp:
        base = dict(
            files={"a": "keep", "b": "remove", "c": "before"},
            entry_metadata={"a": {"mode": "file"}},
            included_patch_ids=[],
        )
        after = dict(
            files={"c": "after", "d": "new", "a": "keep"},
            entry_metadata={"d": {"mode": "link"}, "a": {"mode": "file"}},
            included_patch_ids=["patch-1"],
        )
        cache = VersionCache(50000)
        for k, v in [("a", base), ("b", after), ("b", base), ("a", after)]:
            path = Path(tmp) / k
            atomic_write(path, json_bytes(v))
            view = cache.get(path)
            view["files"].clear()
            view["entry_metadata"]["a"]["mode"] = "mutated"
            view["included_patch_ids"].append("unrelated")
            assert json_bytes(cache.get(path)) == json_bytes(v)
            assert cache.size <= cache.limit
        assert VersionCache(1).get(path) == after


if __name__ == "__main__":
    mutations()
    result = [
        sample(task) for task in ("pytest-dev__pytest-5809", "scikit-learn__scikit-learn-25931")
    ]
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "versions.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
