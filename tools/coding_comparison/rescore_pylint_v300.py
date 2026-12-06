"""Reapply the official test overlay after restoring its two baseline-tracked targets."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_verified25 as scoring
from proworksim.software_fixed_organization_clone_v131 import clone_function

BATCH = "osa-common-workflow-v300"
REVISION = BATCH + "-pylint-checkout-r1"
TASK = "pylint-dev__pylint-6528"
BASE = "273a8b25620467c1e5686aa8d2a1dbb8c02c78d0"
NEW_FILE = "tests/regrtest_data/directory/ignored_subdirectory/failing.py"
ARMS = ("K", "O0", "OE")
DEST = scoring.ROOT / "artifacts" / BATCH
SCORES = scoring.RUN / "scores" / REVISION


def revised_spec(row):
    spec = scoring.make_test_spec(row)
    checkout = f"git checkout {BASE} tests/lint/unittest_lint.py {NEW_FILE} tests/test_self.py"
    if (
        row["instance_id"] != TASK
        or row["base_commit"] != BASE
        or spec.eval_script_list.count(checkout) != 2
        or f"--- /dev/null\n+++ b/{NEW_FILE}" not in row["test_patch"]
    ):
        raise ValueError("Scoring overlay does not match the audited new-file fixture")
    replacement = f"git checkout {BASE} -- tests/lint/unittest_lint.py tests/test_self.py || exit 1"
    spec.eval_script_list = [replacement if x == checkout else x for x in spec.eval_script_list]
    return spec


def run():
    grade = clone_function(scoring.score, {**vars(scoring), "make_test_spec": revised_spec})
    record = dict(task=TASK, revision=REVISION, controls={}, candidates={}, new_model_calls=0)
    for method in ("gold", "empty", *ARMS):
        folder = scoring.RUN / "generation" / BATCH / method / TASK
        if method in ARMS:
            old = json.loads((folder / "endpoints.json").read_bytes())["code"]
            patch = json.loads((folder / "prediction.json").read_bytes())["model_patch"].encode()
            if (
                hashlib.sha256(patch).hexdigest() != old["patch"]
                or patch != (folder / "locked.patch").read_bytes()
            ):
                raise ValueError("Locked candidate changed")
        receipt = SCORES / method / TASK / "score.json"
        if not receipt.exists():
            grade(TASK, method, REVISION, BATCH, frozen_panel=DEST / "protocol.json")
        outcome = json.loads(receipt.read_bytes())["resolved"]
        if method not in ARMS:
            if outcome is not (method == "gold"):
                raise RuntimeError(f"{method} environment control returned {outcome}")
            record["controls"][method] = outcome
        else:
            if type(outcome) is not bool:
                raise RuntimeError(f"{method} has no definitive score")
            record["candidates"][method] = dict(
                original=old["resolved"],
                resolved=outcome,
                tree=old["tree"],
                patch=old["patch"],
                receipt=str(receipt.relative_to(scoring.ROOT)),
            )
    (DEST / "pylint-rescore.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    run()
