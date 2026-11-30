"""Post-hoc file coverage, execution and export checks; never pass reference patches to solvers."""

import ast
import json
import re
import subprocess
import tempfile
from pathlib import Path
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
OUT = ROOT / "artifacts/coding-baselines-25-20261130"


def load(p):
    return json.loads(p.read_text())


def paths(patch):
    return [
        line.split(" b/", 1)[1]
        for line in patch.splitlines()
        if line.startswith("diff --git ") and " b/" in line
    ]


def missing(node, prefix=""):
    if set(node) == {"text", "classes", "functions"} and not isinstance(node["text"], dict):
        return [prefix] if node["text"] == "" else []
    return [
        f
        for key, value in node.items()
        if isinstance(value, dict)
        for f in missing(value, (prefix + "/" + key).lstrip("/"))
    ]


def main():
    table = next(
        (ROOT / "runs/benchmark-intake-20261130/datasets/SWE-bench_Verified").rglob("*.parquet")
    )
    ref = {
        r["instance_id"]: paths(r["patch"])
        for r in pq.read_table(table, columns=["instance_id", "patch"]).to_pylist()
    }
    rows = []
    for r in load(OUT / "results.json")["rows"]:
        m, i = r["method"], r["instance"]
        if m == "OpenHands-Single":
            continue
        d = RUN / "generation/r1" / m / i
        log = (d / "worker.log").read_text(errors="replace")
        patch = load(d / "prediction.json")["model_patch"]
        rec = dict(
            instance=i,
            method=m,
            passed=r["resolved"],
            raw=r["raw_r1"],
            score_revision=r["score_revision"],
            empty=not patch.strip(),
            files=paths(patch),
            tokens=r["settled"]["input"] + r["settled"]["output"],
        )
        if m == "Agentless":
            loc = load(RUN / "Agentless" / i / "loc/loc_outputs.jsonl")["found_files"][:3]
            blank = set(missing(load(RUN / "structures" / (i + ".json"))["structure"]))
            gold = set(ref[i])
            rec.update(
                top3=loc,
                reference_files=sorted(gold),
                hit=bool(gold.intersection(loc)),
                all_hit=gold.issubset(loc),
                unparsed=len(blank),
                unparsed_in_top3=sorted(blank.intersection(loc)),
                unparsed_reference=sorted(blank.intersection(gold)),
                votes=sorted(
                    int(n)
                    for n in re.findall(
                        r"Loaded 1 patches from .*?output_(\d+)_normalized\.jsonl", log
                    )
                ),
                no_raw_valid="No raw patches valid" in log,
            )
        else:
            match = re.search(
                r"^custodian\.py - [^\n]+Correlation analysis result: (.*)$", log, re.M
            )
            if match:
                analysis = ast.literal_eval(match[1])
                considered = {k for req in analysis.values() for k in req}
                selected = {k for req in analysis.values() for k, v in req.items() if v == 1}
                rec.update(
                    retrieved_hit=bool(considered.intersection(ref[i])),
                    selected_hit=bool(selected.intersection(ref[i])),
                    selected_files=sorted(selected),
                )
            rec.update(
                write_errors=len(
                    re.findall(
                        r"^member\.py - .*? - ERROR - member - +Nothing changed\.", log, re.M
                    )
                ),
                order_error=bool(
                    re.search(
                        r"^manager\.py - .*? - ERROR - manager - +1st Try, Implement error:",
                        log,
                        re.M,
                    )
                ),
                review_verdicts=len(
                    re.findall(r"^member\.py - .*? time\(s\) code review", log, re.M)
                ),
            )
        rows.append(rec)
    with tempfile.TemporaryDirectory() as t:

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=t)

        git("init", "-q")
        (Path(t) / "new.py").write_text("value = 1\n")
        git("add", "new.py")
        probe = dict(
            unstaged_diff_bytes=len(git("diff", "new.py")),
            staged_diff_bytes=len(git("diff", "--cached", "--", "new.py")),
        )
    print(json.dumps(dict(rows=rows, magis_staged_new_file_control=probe), indent=2))


if __name__ == "__main__":
    main()
