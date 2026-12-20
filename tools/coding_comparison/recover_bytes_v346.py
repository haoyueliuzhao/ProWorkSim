"""Score a locked patch once in a separate output directory after an encoding failure."""

import json
from hashlib import sha256
from pathlib import Path
import os
import sys


def recover(label, arm, iid):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from prepare_v335 import install_scorer

    sc = install_scorer()
    sc.ROOT = Path.cwd()
    sc.RUN = sc.ROOT / "runs/coding-baselines-25-20261130"
    if not label.startswith("local-v") or not label[7:].isdecimal():
        raise ValueError("invalid batch")
    protocol = sc.ROOT / "artifacts" / label / "protocol.json"
    plan = json.loads(protocol.read_bytes())
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("unregistered candidate")
    panel = protocol.with_name("panel.json")
    if sha256(panel.read_bytes()).hexdigest() != plan["files"][str(panel.relative_to(sc.ROOT))]:
        raise ValueError("panel mismatch")
    old = sc.RUN / "scores" / label / arm / iid
    if json.loads((old / "score.json").read_bytes())["resolved"] is not None or not any(
        "UnicodeEncodeError" in f.read_text(errors="replace") for f in old.rglob("run_instance.log")
    ):
        raise ValueError("no eligible encoding failure")
    d = sc.RUN / "generation" / label / arm / iid
    raw = json.loads((d / "prediction.json").read_bytes())["model_patch"].encode(
        "utf-8", "surrogateescape"
    )
    digest = sha256(raw).hexdigest()
    if (
        json.loads((d / "terminal.json").read_bytes())["digest"] != digest
        or (d / "patches" / (digest + ".diff")).read_bytes() != raw
    ):
        raise ValueError("candidate identity mismatch")
    revision = label + "-byte-recovery-v346"
    sc.score(iid, arm, revision, label, frozen_panel=panel)
    dest = sc.RUN / "scores" / revision / arm / iid
    (file,) = dest.rglob("patch.diff")
    if file.read_bytes() != raw:
        raise ValueError("scoring bytes changed")
    out = dict(
        task=iid,
        arm=arm,
        original=label,
        revision=revision,
        digest=digest,
        bytes=len(raw),
        model_calls=0,
        score=json.loads((dest / "score.json").read_bytes()),
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    recover(*sys.argv[1:])
