"""Read-only observation of the G2 runs. Publish feedback only after all 120 grades exist."""

from collections import Counter
from pathlib import Path
import json
import os
import sys
import tempfile
import time
import subprocess

from feedback_v371 import paired
from observe_g2_v371 import ART, observe, read

ARMS = ("S", "D0", "DA", "D9")


def completed(root, jobs):
    rows = []
    for iid, arm in jobs:
        term = read(root / "generation" / arm / iid / "terminal.json")
        grade = read(root / "scores" / arm / iid / "score.json")
        if not term or not grade or type(grade.get("resolved")) is not bool:
            continue
        rows.append(
            dict(
                task=iid,
                arm=arm,
                code=grade["resolved"],
                submitted=term["finished"],
                correct=term["finished"] and grade["resolved"],
                tokens=term["tokens"],
            )
        )
    return rows


def compare(rows):
    shared = {}
    for row in rows:
        block = shared.setdefault(row["task"], {})
        k = row["arm"].split("-")[0]
        if k in block or k not in ARMS:
            raise ValueError("Ambiguous paired record")
        block[k] = row
    full = {k: b for k, b in shared.items() if len(b) == len(ARMS)}
    stats = {}
    for arm in ARMS:
        total = sum(b[arm]["tokens"] for b in full.values())
        correct = sum(b[arm]["correct"] for b in full.values())
        stats[arm] = dict(
            correct=correct,
            code=sum(b[arm]["code"] for b in full.values()),
            submitted=sum(b[arm]["submitted"] for b in full.values()),
            tokens=total,
            per_success=total / correct if correct else None,
        )
    comparisons = {}
    for arm, baseline in (
        ("D0", "S"),
        ("DA", "S"),
        ("D9", "S"),
        ("DA", "D0"),
        ("D9", "D0"),
        ("DA", "D9"),
    ):
        counts = Counter()
        for b in full.values():
            diff = int(b[arm]["correct"]) - int(b[baseline]["correct"])
            counts[{1: "win", 0: "tie", -1: "loss"}[diff]] += 1
        comparisons[arm + "_vs_" + baseline] = dict(counts)
    return dict(graded=len(rows), complete_tasks=list(full), groups=stats, pairs=comparisons)


def export(root, jobs):
    results = read(root / "results.json")
    if results is None or [[r["task"], r["arm"]] for r in results] != jobs:
        raise ValueError("Missing or mismatched final G2 results")
    rows = completed(root, jobs)
    if len(rows) != len(jobs) or any(r.get("unknown") for r in results):
        raise ValueError("Do not promote technical unknowns to learning evidence")
    for row, result in zip(rows, results):
        if any(result[k] != v for k, v in row.items()):
            raise ValueError("Terminal and results disagree")
    observations = observe(root)
    if observations["flags"]:
        raise ValueError("Experience exposure or usage discrepancy")
    pairs = paired(root)
    if len(pairs) != 60:
        raise ValueError("Expected two contrasts per task")
    dest = root / "feedback"
    with tempfile.TemporaryDirectory(dir=root) as temp:
        staging = Path(temp) / "feedback"
        staging.mkdir()
        for name, data in (
            ("summary", compare(rows)),
            ("exposure", observations),
            ("paired-feedback", pairs),
        ):
            (staging / (name + ".json")).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            )
        staging.rename(dest)
    print("G2 paired outcomes exported. Adoption remains unreviewed.")


def main():
    os.umask(0o077)
    root = Path.cwd() / "runs/local-v371g2"
    plan = read(ART / "g2.json")
    jobs = plan["jobs"]
    if not root.is_dir() or len(jobs) != 120 or jobs != read(ART / "sequence.json")["order_g2"]:
        raise ValueError("Expected the G2 data checkout and registered sequence")
    if sys.argv[1:] == ["status"]:
        print(json.dumps(compare(completed(root, jobs)), ensure_ascii=False))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "wait":
        while not (root / "results.json").exists():
            invocation = subprocess.check_output(
                [
                    "systemctl",
                    "--user",
                    "show",
                    "proworksim-native-v371g2.service",
                    "-p",
                    "InvocationID",
                    "--value",
                ],
                text=True,
            ).strip()
            if (root / "PAUSE").exists() or invocation != sys.argv[2]:
                if (root / "results.json").exists():
                    break
                raise SystemExit("G2 paused or exited before results")
            time.sleep(45)
    elif sys.argv[1:] != ["export"]:
        raise SystemExit("use status, export or wait INVOCATION_ID")
    export(root, jobs)


if __name__ == "__main__":
    main()
