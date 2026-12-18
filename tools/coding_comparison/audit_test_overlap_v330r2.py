"""Diagnostic only. Run product-only diffs when a passing patch touches grader test files."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_verified25 as scorer

ROOT = scorer.ROOT
BASE = ROOT / "runs/local-v330r2"
OUT = ROOT / "runs/audit-v330r2-product-only"
PLAN = ROOT / "artifacts/local-v330r2/protocol.json"
VERSION = "osa-local-v330r2"


def read(path):
    return json.loads(path.read_bytes())


def product(diff):
    return "".join(
        block
        for block in re.split("(?m)(?=^diff --git )", diff)
        if block.startswith("diff --git a/django/")
    )


def main():
    scorer.RUN = OUT
    for g, iid in [("Q-S", "django__django-11141"), ("Q-I", "django__django-11179")]:
        base = BASE / "generation" / g / iid
        pred = read(base / "prediction.json")
        raw = pred["model_patch"]
        digest = sha256(raw.encode()).hexdigest()
        ep = read(base / "endpoints.json")["code"]
        assert ep["resolved"] is True and ep["patch"] == digest
        kept = product(raw)
        assert kept and kept != raw and kept.count("diff --git ") == 1
        if g == "Q-S":
            other = read(BASE / "generation/Q-K" / iid / "prediction.json")
            assert product(other["model_patch"]) == kept
        path = OUT / "generation" / VERSION / g / iid
        path.mkdir(parents=True, exist_ok=False)
        (path / "prediction.json").write_text(json.dumps(dict(pred, model_patch=kept)))
        result = scorer.score(iid, g, VERSION, VERSION, frozen_panel=PLAN)
        print(iid, g, digest, sha256(kept.encode()).hexdigest(), result, flush=True)


if __name__ == "__main__":
    main()
