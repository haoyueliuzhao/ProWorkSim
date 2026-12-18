"""Isolated grading of two unchanged locked predictions. Never replace historic scores."""

from pathlib import Path
from hashlib import sha256
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_verified25 as scorer
from verified_test_integrity import MARKER

ROOT = scorer.ROOT
VERSION = "osa-local-v330r2"


def main():
    out = ROOT / "runs/audit-v330r2-scoreguard-r1"
    scorer.RUN = out
    evidence = []
    for method, iid, expected in [
        ("Q-S", "django__django-11141", False),
        ("Q-I", "django__django-11179", True),
    ]:
        src = ROOT / "runs/local-v330r2/generation" / method / iid
        dest = out / "generation" / VERSION / method / iid
        dest.mkdir(exist_ok=False, parents=True)
        data = (src / "prediction.json").read_bytes()
        digest = sha256(json.loads(data)["model_patch"].encode()).hexdigest()
        original = json.loads((src / "endpoints.json").read_bytes())["code"]
        assert original["patch"] == digest and original["resolved"] is True
        (dest / "prediction.json").write_bytes(data)
        actual = scorer.score(
            iid,
            method,
            VERSION,
            VERSION,
            frozen_panel=ROOT / "artifacts/local-v330r2/protocol.json",
        )
        folder = out / "scores" / VERSION / method / iid
        log = next(folder.rglob("test_output.txt")).read_text()
        assert MARKER in log and actual is expected
        report = json.loads(next(folder.rglob("report.json")).read_bytes())[iid]["tests_status"]
        evidence.append(
            dict(
                task=iid,
                group=method,
                patch=digest,
                old=True,
                protected=actual,
                tests={
                    name: dict(passed=len(r["success"]), failures=r["failure"])
                    for name, r in report.items()
                    if name in ("FAIL_TO_PASS", "PASS_TO_PASS")
                },
            )
        )
    (ROOT / "artifacts/local-v330r2/scoreguard-r1.json").write_text(
        json.dumps(evidence, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
