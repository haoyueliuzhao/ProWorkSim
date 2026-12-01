"""Cross the two frozen SymPy source changes and test edits without model generation."""

import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
VERSION = "osa-evidence-v254"
DIAG = "osa-sympy-diagnostic-v254"
TASK = "sympy__sympy-11618"
read = lambda p: json.loads(p.read_bytes())


def parts(arm):
    patch = read(RUN / "generation" / VERSION / arm / TASK / "prediction.json")["model_patch"]
    blocks = re.split(r"(?m)(?=^diff --git )", patch)
    files = {}
    for block in blocks:
        if not block.strip():
            continue
        first = block.splitlines()[0]
        match = re.fullmatch(r"diff --git a/(\S+) b/(\S+)", first)
        if not match or match[1] != match[2] or match[1] in files:
            raise ValueError(first)
        files[match[1]] = block
    if set(files) != {"sympy/geometry/point.py", "sympy/geometry/tests/test_point.py"}:
        raise ValueError("Candidate differs outside the two audited files")
    return files


def main():
    candidates = {a: parts(a) for a in ("fixed", "v3")}
    rows = []
    for source, test in (("fixed", "v3"), ("v3", "fixed")):
        method = f"diagnostic-source-{source}-tests-{test}"
        patch = (
            candidates[source]["sympy/geometry/point.py"]
            + candidates[test]["sympy/geometry/tests/test_point.py"]
        )
        dest = RUN / "generation" / DIAG / method / TASK
        dest.mkdir(exist_ok=True, parents=True)
        pred = dest / "prediction.json"
        obj = dict(instance_id=TASK, model_name_or_path=method, model_patch=patch)
        if pred.is_file() and read(pred) != obj:
            raise ValueError("Conflicting diagnostic identity")
        if not pred.exists():
            pred.write_text(json.dumps(obj))
        scores = RUN / "scores" / VERSION / method / TASK
        if not scores.exists():
            subprocess.run(
                [
                    ROOT / ".venv/bin/python",
                    ROOT / "tools/run_offline_scorer_v096.py",
                    Path(__file__).resolve().with_name("score_verified25.py"),
                    TASK,
                    method,
                    VERSION,
                    DIAG,
                ],
                check=True,
            )
        result = read(scores / "score.json")
        reports = list(scores.rglob("report.json"))
        tests = read(reports[0])[TASK].get("tests_status", {}) if len(reports) == 1 else {}
        rows.append(
            dict(
                source=source,
                test=test,
                resolved=result["resolved"],
                sha256=hashlib.sha256(patch.encode()).hexdigest(),
                diagnostic_only=True,
                score_path=str((scores / "score.json").relative_to(ROOT)),
                failed={k: v.get("failure", []) for k, v in tests.items() if v.get("failure")},
            )
        )
    (ROOT / "artifacts" / VERSION / "sympy-source-test-diagnostic.json").write_text(
        json.dumps(rows, indent=2) + "\n"
    )
    print(rows)


if __name__ == "__main__":
    main()
