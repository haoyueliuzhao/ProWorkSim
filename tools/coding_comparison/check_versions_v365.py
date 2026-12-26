"""Offline diagnostics of A's two unmodified late snapshots, after the official export."""

from pathlib import Path
import json
import os
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import audit_loss_v363 as scoring  # noqa: E402


def main(action):
    os.umask(0o077)
    iid = "sympy__sympy-15599"
    scoring.LABEL = "local-v365-snapshot-audit"
    scoring.ROOT = scoring.base.DATA / "runs/local-v365"
    scoring.TESTS = {k: (iid, k) for k in ("V761", "V845")}
    folder = scoring.ROOT / "generation/D" / iid
    assert scoring.read(folder / "terminal.json")["delivery_status"] == "EMPTY_SUBMISSION"
    if action == "summary":
        result = [scoring.diagnostic(k) for k in scoring.TESTS]
        assert all(x["source_sha"] == x["diagnostic_sha"] for x in result)
        (HERE.parents[2] / "artifacts/local-v365/snapshots.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )
        print(result)
    elif action in scoring.TESTS:
        scoring.score(action)
    else:
        raise ValueError(action)


if __name__ == "__main__":
    main(sys.argv[1])
