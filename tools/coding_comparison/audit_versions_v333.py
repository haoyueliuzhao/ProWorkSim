"""Diagnostic only. Reconstruct three observed private versions, never replace any official endpoint."""

import difflib
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "runs/audit-v333-versions"
V = "osa-local-v333r1"
ARM = "Q-D"
GEN = ROOT / "runs/local-v333r2/generation" / V / ARM
FROZEN = ROOT / "artifacts/local-v333r1/protocol.json"
CUTS = {
    "django__django-11179": ("member_002", 82, "v4"),
    "pydata__xarray-7233": ("member_003", 96, "v4"),
    "scikit-learn__scikit-learn-25232": ("member_002", 175, "v10"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(value):
    return sha((json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def restore(iid):
    actor, step, version = CUTS[iid]
    ep = GEN / iid / "episode"
    tree = json.loads((ep / "actor/initial-tree.json").read_bytes())
    base = tree["files"]
    files = base.copy()
    events = json.loads((ep / "boundary.json").read_bytes())["outcomes"][:step]
    audit = []
    for n, e in enumerate(events, 1):
        if e["worker_id"] != actor or not (e.get("response") or {}).get("ok"):
            continue
        act = e.get("decision") or {}
        if act.get("action") not in ("replace_file", "create_file", "delete_file"):
            continue
        k = act["arguments"]
        path = k["path"]
        if act["action"] == "delete_file":
            del files[path]
            del tree["entry_metadata"][path]
        elif act["action"] == "replace_file":
            assert files[path].count(k["old"]) == 1
            files[path] = files[path].replace(k["old"], k["new"])
        else:
            assert path not in files
            files[path] = k["text"]
            tree["entry_metadata"][path] = dict(kind="file", encoding="utf-8", mode="100644")
        audit.append(n)
    proof = events[-1]["response"]["result"]
    assert events[-1]["worker_id"] == actor and proof["source_reference"]["version_id"] == version
    assert identity(files) == proof["files_sha256"]
    assert identity(tree["entry_metadata"]) == proof["entry_metadata_sha256"]
    changes = sorted(k for k in set(files) | set(base) if files.get(k) != base.get(k))
    patch = ""
    for path in changes:
        assert path in files and " " not in path
        patch += f"diff --git a/{path} b/{path}\n"
        if path not in base:
            patch += "new file mode 100644\n"
        for line in difflib.unified_diff(
            base.get(path, "").splitlines(True),
            files[path].splitlines(True),
            "a/" + path if path in base else "/dev/null",
            "b/" + path,
        ):
            patch += line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
    assert patch
    return patch, dict(
        task=iid,
        actor=actor,
        step=step,
        version=version,
        edit_steps=audit,
        paths=changes,
        files_sha256=proof["files_sha256"],
        metadata_sha256=proof["entry_metadata_sha256"],
        patch_sha256=sha(patch.encode()),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        for iid in CUTS:
            raw, audit = restore(iid)
            path = OUT / "generation" / V / ARM / iid
            if path.is_dir():
                assert (
                    json.loads((path / "receipt.json").read_bytes()) == audit
                    and json.loads((path / "prediction.json").read_bytes())["model_patch"] == raw
                )
                continue
            path.mkdir(parents=True, exist_ok=False)
            (path / "prediction.json").write_text(
                json.dumps(dict(instance_id=iid, model_name_or_path=ARM, model_patch=raw))
            )
            (path / "receipt.json").write_text(json.dumps(audit, indent=2))
            print(iid, audit["paths"])
    elif len(sys.argv) == 3 and sys.argv[1] == "score" and sys.argv[2] in CUTS:
        sys.path.insert(0, str(Path(__file__).parent))
        import score_verified25 as scorer

        iid = sys.argv[2]
        path = OUT / "generation" / V / ARM / iid
        record = json.loads((path / "receipt.json").read_bytes())
        assert (
            record["task"] == iid
            and sha(json.loads((path / "prediction.json").read_bytes())["model_patch"].encode())
            == record["patch_sha256"]
        )
        scorer.RUN = OUT
        print(iid, scorer.score(iid, ARM, V, V, frozen_panel=FROZEN))
    else:
        raise SystemExit("prepare | score <registered instance>")
