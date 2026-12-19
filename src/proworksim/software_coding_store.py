"""Private coding-world state. Never install into a running or historical world.

An installation is a journal fact, not three mutable copies of the repository.
The immutable v1 files already contain its exact data, including key order.
Only the physical storage representation changes. Use expanded() to export
the original installation. Transition receipts from the cut use indexed state.
"""

from copy import deepcopy
from collections import OrderedDict
from sys import getsizeof
from .adapters.capabilities import read
from hashlib import file_digest

from .core.journal import validate_committed_prefix
from .software_benchmark_state_cache_v054 import _identity
from .software_benchmark_state_storage_v141 import streamed_digest
from .software_runtime_performance_v217_2 import CachedStore
from .storage import Store, read_json

REF = "installed_source_v1"


def sources(state):
    rows = state.get("interactions", [])
    if not rows or rows[0].get("request_key") != "scenario-install-0":
        raise ValueError("Missing original scenario installation")
    return rows[0]["inputs"]["arguments"]["package"]["objects"]


def source_version(state, obj):
    matches = [
        a
        for a in state["artifacts"].values()
        if a.get("alias") == obj["alias"] and a.get("filename") == obj["filename"]
    ]
    if len(matches) != 1 or obj.get("kind") != "json":
        raise ValueError("Ambiguous installed repository")
    (artifact,) = matches
    ref = dict(
        artifact_id=artifact["artifact_id"],
        version="v1",
        sha256=artifact["versions"]["v1"]["sha256"],
    )
    if REF in obj and (obj[REF] != ref or "data" in obj):
        raise ValueError("Invalid installation reference")
    return artifact, ref


def compact(state):
    """Normalize a detached, locked snapshot once. No changes to the command ledger."""
    objects = sources(state)
    if not objects:
        raise ValueError("Missing repository")
    refs = []
    for obj in objects:
        _, ref = source_version(state, obj)
        if REF not in obj and streamed_digest(obj["data"]) != ref["sha256"]:
            raise ValueError("Original installation differs from committed v1")
        refs.append(ref)
    for obj, ref in zip(objects, refs, strict=True):
        if REF not in obj:
            # Replace the key in place in the original serialization order.
            pairs = [(REF, ref) if k == "data" else (k, v) for k, v in obj.items()]
            obj.clear()
            obj.update(pairs)
    return state


def expanded(store, state):
    """Read-only migration/export path. Do not publish private objects to workers."""
    result = deepcopy(state)
    for obj in sources(result):
        artifact, ref = source_version(result, obj)
        if REF not in obj:
            continue
        data = read_json(store.version_path(artifact, "v1"))
        if streamed_digest(data) != ref["sha256"]:
            raise ValueError("Damaged installation source")
        pairs = [("data", data) if k == REF else (k, v) for k, v in obj.items()]
        obj.clear()
        obj.update(pairs)
    return result


class CodingStore(CachedStore):
    """Recover only changed bytes under the existing single-writer lock.

    Every load still validates the journal and the expected file identities
    during recovery. Never trust a digest supplied by an earlier state when
    its expected digest, inode, size, mtime or ctime changed.
    """

    def __init__(self, root, encoder=None):
        super().__init__(root, encoder)
        self.checked = {}
        self.metrics.update(verified_bytes=0, reused_files=0, fallback_recovery=0)

    def _verified(self, path, expected):
        if path.is_symlink() or not path.is_file():
            return False
        stamp = _identity(path)
        if self.checked.get(path) == (stamp, expected):
            self.metrics["reused_files"] += 1
            return True
        with path.open("rb") as stream:
            actual = file_digest(stream, "sha256").hexdigest()
        self.metrics["verified_bytes"] += stamp[2]
        if actual != expected or _identity(path) != stamp:
            return False
        self.checked[path] = (stamp, expected)
        return True

    def _aligned(self, state):
        artifacts = state["artifacts"]
        version_root = self.control / "versions"
        for folder in version_root.iterdir():
            if not folder.is_dir():
                continue
            versions = artifacts.get(folder.name, {}).get("versions", {})
            if any(d.is_dir() and d.name not in versions for d in folder.iterdir()):
                return False
        mirrors = {self.current_path(a) for a in artifacts.values()}
        for base in (self.workspace, self.control / "role_files"):
            managed = base / "artifacts"
            if managed.is_symlink() or any(
                (p.is_file() or p.is_symlink()) and p not in mirrors for p in managed.rglob("*")
            ):
                return False
        for obj in sources(state):
            source_version(state, obj)
        for a in artifacts.values():
            for vid, version in a["versions"].items():
                if not self._verified(self.version_path(a, vid), version["sha256"]):
                    raise ValueError("Corrupt immutable artifact version")
            current = a["versions"][a["current_version"]]
            if not self._verified(self.current_path(a), current["sha256"]):
                return False
        return True

    def recover(self, state):
        validate_committed_prefix(state)
        if state["runtime_kind"] == "world_core" and self._aligned(state):
            return
        self.checked.clear()
        self.metrics["fallback_recovery"] += 1
        # Retain the original staging quarantine, mirror repair and fault semantics.
        Store.recover(self, state)


def install(world):
    """Called once, after bootstrap and before creating the first worker."""
    old = world.store
    if isinstance(old, CodingStore):
        raise RuntimeError("Coding store already installed")
    store = CodingStore(old.root, old.encoder)
    store.fault_hook = old.fault_hook
    with store.lock():
        current = old.load()
        store.recover(current)
        state = compact(current)
        store.save(state)
        world.store = store
        world.state = state
        world.bundle_cache = VersionCache(world.bundle_cache.limit)
        # Full pre-index snapshots must not stay alive through the old encoder.
        old._state_cache = None
    return world


class VersionCache:
    """Bounded per-world decoded versions. Resolve permissions in World._bundle first.

    Each incoming file is still read from its own immutable version on a miss.
    Identical entries share a private in-memory baseline, never another actor's
    authority. Full canonical files remain available for independent restore.
    """

    def __init__(self, limit):
        self.limit = limit
        self.size = 0
        self.hits = self.misses = 0
        self.items = OrderedDict()
        self.base = None

    @staticmethod
    def cost(value):
        seen = set()

        def size(x):
            if id(x) in seen:
                return 0
            seen.add(id(x))
            n = getsizeof(x)
            if isinstance(x, dict):
                n += sum(size(k) + size(v) for k, v in x.items())
            elif isinstance(x, (list, tuple)):
                n += sum(size(y) for y in x)
            return n

        return size(value)

    def encode(self, value):
        if self.base is None:
            cost = self.cost(value)
            if cost > self.limit:
                return None
            self.base = value
            self.size = cost
        result = {}
        for k, part in value.items():
            if k not in ("files", "entry_metadata"):
                result[k] = part
                continue
            first = self.base[k]
            diff = {p: v for p, v in part.items() if p not in first or first[p] != v}
            order = None if list(first) == list(part) else tuple(part)
            result[k] = (order, diff)
        return result

    def decode(self, row):
        result = {}
        for k, item in row.items():
            if k not in ("files", "entry_metadata"):
                result[k] = item
                continue
            order, diff = item
            if order is None:
                part = self.base[k].copy()
                part.update(diff)
            else:
                part = {p: diff[p] if p in diff else self.base[k][p] for p in order}
            result[k] = part
        return deepcopy(result)

    def get(self, path):
        key = str(path)
        stamp = _identity(path)
        cached = self.items.get(key)
        if cached:
            if cached[0] == stamp:
                value = self.decode(cached[1])
                if _identity(path) == stamp:
                    self.hits += 1
                    self.items.move_to_end(key)
                    return value
            self.size -= self.items.pop(key)[2]
        self.misses += 1
        value = read("json", path.read_bytes())
        if _identity(path) != stamp:
            raise ValueError("Version changed while reading")
        if not all(isinstance(value.get(k), dict) for k in ("files", "entry_metadata")):
            return value
        delta = self.encode(value)
        if delta is None:
            return value
        n = self.cost(delta) + getsizeof(key) + self.cost(stamp)
        while self.items and self.size + n > self.limit:
            self.size -= self.items.popitem(last=False)[1][2]
        if self.size + n <= self.limit:
            self.items[key] = (stamp, delta, n)
            self.size += n
        return deepcopy(value)
