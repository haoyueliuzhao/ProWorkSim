"""Reconstruct an observed pre-merge signer tree. No repair, sampling or score replacement."""

from pathlib import Path
import difflib
import json
import sys
from hashlib import sha256

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proworksim.storage import json_bytes

ROOT = Path(__file__).resolve().parents[2]
IID = "django__django-11179"
VERSION = "osa-local-v330r2"
ARM = "Q-D"
OUT = ROOT / "runs/audit-v330r2-product-only"


def reconstruct():
    ep = ROOT / "runs/local-v330r2/generation" / ARM / IID / "episode"
    tree = json.loads((ep / "actor/initial-tree.json").read_bytes())
    files = tree["files"]
    name = "django/db/models/deletion.py"
    original = files[name]
    events = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
    for seq, e in enumerate(events[:63], 1):
        resp = e.get("response") or {}
        if e["worker_id"] != "member_001" or not resp.get("ok"):
            continue
        action = e["decision"]["action"]
        args = e["decision"]["arguments"]
        if action == "replace_file":
            path = args["path"]
            assert files[path].count(args["old"]) == 1
            files[path] = files[path].replace(args["old"], args["new"])
        elif action == "create_file":
            assert args["path"] not in files
            files[args["path"]] = args["text"]
        elif action == "delete_file":
            del files[args["path"]]
    proof = events[62]["response"]["result"]
    assert proof["source_reference"]["version_id"] == "v6"
    assert sha256(json_bytes(files)).hexdigest() == proof["files_sha256"]
    assert sha256(json_bytes(tree["entry_metadata"])).hexdigest() == proof["entry_metadata_sha256"]
    return f"diff --git a/{name} b/{name}\n" + "".join(
        difflib.unified_diff(
            original.splitlines(True), files[name].splitlines(True), "a/" + name, "b/" + name
        )
    )


if __name__ == "__main__":
    import score_verified25 as scorer

    raw = reconstruct()
    path = OUT / "generation" / VERSION / ARM / IID
    path.mkdir(parents=True, exist_ok=False)
    pred = dict(instance_id=IID, model_name_or_path=ARM, model_patch=raw)
    (path / "prediction.json").write_text(json.dumps(pred))
    scorer.RUN = OUT
    print(
        sha256(raw.encode()).hexdigest(),
        scorer.score(
            IID, ARM, VERSION, VERSION, frozen_panel=ROOT / "artifacts/local-v330r2/protocol.json"
        ),
    )
