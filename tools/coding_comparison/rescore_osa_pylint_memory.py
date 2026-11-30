"""Serial official controls and unique original predictions, one bounded container at a time."""

import hashlib
import json
import subprocess
from pathlib import Path
from verified25_provider import RUN, ROOT

TASK = "pylint-dev__pylint-4970"
GEN = "osa-coverage-v1"
REV = "osa-coverage-v1-pylint-pytest-as1g"
HERE = Path(__file__).resolve().parent


def load(p):
    return json.loads(p.read_bytes())


def score(method):
    dest = RUN / "scores" / REV / method / TASK / "score.json"
    if not dest.exists():
        subprocess.run(
            [
                ROOT / ".venv/bin/python",
                ROOT / "tools/run_offline_scorer_v096.py",
                HERE / "score_verified25.py",
                TASK,
                method,
                REV,
                GEN,
            ],
            check=True,
        )
    return load(dest)["resolved"]


def patch_id(method):
    pred = load(RUN / "generation" / GEN / method / TASK / "prediction.json")
    assert pred["instance_id"] == TASK
    return hashlib.sha256(pred["model_patch"].encode()).hexdigest()


if __name__ == "__main__":
    if score("gold") is not True or score("empty") is not False:
        raise RuntimeError("Environment controls failed")
    for arm in ("current", "coverage"):
        assert patch_id(arm) == patch_id(arm + "-delivery")
        if type(score(arm)) is not bool:
            raise RuntimeError(f"Indeterminate score for {arm}")
    records = {}
    for method in ("gold", "empty", "current", "coverage"):
        receipt = RUN / "scores" / REV / method / TASK / "score.json"
        output, = receipt.parent.rglob("test_output.txt")
        records[method] = {
            "resolved": load(receipt)["resolved"],
            "receipt": str(receipt.relative_to(ROOT)),
            "test_log": str(output.relative_to(ROOT)),
            "test_log_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        }
    patches = {m: patch_id(m) for m in ("current", "current-delivery", "coverage", "coverage-delivery")}
    evidence = dict(task=TASK, scores=records, patch_sha256=patches, pytest_address_space_kib=1048576)
    dest = ROOT / "artifacts" / GEN / "pylint-memory-rescore.json"
    dest.write_text(json.dumps(evidence, indent=2) + "\n")
