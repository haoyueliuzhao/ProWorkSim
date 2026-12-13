"""Isolated v317 score overlay: restore preimage test paths before a rename."""

from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import score_verified25 as grader
from proworksim.software_fixed_organization_clone_v131 import clone_function
from run_offline_scorer_v096 import launch_spec

V = "osa-complement-v317"
REV = V + "-rename-r1"
IID = "astropy__astropy-7336"
ART = grader.ROOT / "artifacts" / V
GEN = grader.RUN / "generation" / V
DIR = grader.RUN / "scores" / REV
BASE = "732d89c2940156bdc0e200bb36dc38b5e424bcba"
OLD = "astropy/units/tests/py3_test_quantity_annotations.py"
NEW = "astropy/units/tests/test_quantity_annotations.py"
OTHER = "astropy/units/tests/test_quantity_decorator.py"
ARMS = "ABCD"


def read(path):
    return json.loads(path.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fix(row):
    spec = grader.make_test_spec(row)
    assert row["instance_id"] == IID and row["base_commit"] == BASE
    assert f"rename from {OLD}\nrename to {NEW}\n" in row["test_patch"]
    # Change only the pre/post checkout paths. Leave the test patch and invocation intact.
    original = f"git checkout {BASE} {NEW} {OTHER}"
    assert spec.eval_script_list.count(original) == 2
    spec.eval_script_list[:] = [
        f"git checkout {BASE} -- {OLD} {OTHER} || exit 1" if x == original else x
        for x in spec.eval_script_list
    ]
    return spec


def verify(a):
    folder = GEN / a / IID
    ends = read(folder / "endpoints.json")
    raw = (folder / "locked.patch").read_bytes()
    assert raw == read(folder / "prediction.json")["model_patch"].encode()
    assert raw == read(GEN / (a + "-delivery") / IID / "prediction.json")["model_patch"].encode()
    assert ends["code"]["patch"] == ends["delivery"]["patch"] == sha(raw)
    assert ends["code"]["tree"] == ends["delivery"]["tree"]
    assert ends["code"]["source_reference"] == ends["delivery"]["source_reference"]
    lock = read(folder / "grade-inputs.json")["episode_lock"]
    assert sha(Path(lock["path"]).read_bytes()) == lock["sha256"]
    prod = sorted(set(re.findall(r"^diff --git a/(\S+) b/", raw.decode(), re.M)))
    assert prod and set(prod) <= {"astropy/units/decorators.py", OLD, OTHER}
    return dict(
        patch=sha(raw), tree=ends["code"]["tree"], files=prod, original=ends["code"]["resolved"]
    )


def evidence(a):
    p = DIR / a / IID
    (report,) = p.rglob("report.json")
    outcome = read(report)[IID]
    (log,) = p.rglob("test_output.txt")
    text = log.read_text(errors="replace")
    assert outcome["patch_successfully_applied"] and not outcome.get("infra_failure")
    assert "patch does not apply" not in text and "did not match any file(s)" not in text
    assert "Applied patch " + OLD + " => " + NEW + " cleanly." in text
    assert (
        type(outcome["resolved"]) is bool
        and read(p / "score.json")["resolved"] == outcome["resolved"]
    )
    return dict(
        resolved=outcome["resolved"],
        tests=outcome["tests_status"],
        report=str(report.relative_to(grader.ROOT)),
        log_sha256=sha(log.read_bytes()),
    )


def run(a):
    if not (DIR / a / IID / "score.json").exists():
        cmd, env = launch_spec([str(Path(__file__).resolve()), a])
        subprocess.run(cmd, env=env, cwd=grader.ROOT, check=True)
    rec = evidence(a)
    print(a, rec["resolved"], flush=True)
    return rec


def main():
    if len(sys.argv) > 1:
        a = sys.argv[1]
        assert a in ["gold", "empty", *ARMS]
        if a in ARMS:
            assert evidence("gold")["resolved"] and not evidence("empty")["resolved"]
            verify(a)
        score = clone_function(grader.score, {**vars(grader), "make_test_spec": fix})
        score(IID, a, REV, V, frozen_panel=ART / "protocol.json")
        return
    inputs = {a: verify(a) for a in ARMS}
    with ThreadPoolExecutor(2) as pool:
        gold, empty = pool.map(run, ["gold", "empty"])
        assert gold["resolved"] and not empty["resolved"]
        results = dict(zip(ARMS, pool.map(run, ARMS), strict=True))
    record = dict(
        instance=IID,
        revision=REV,
        base=BASE,
        restore=[OLD, OTHER],
        rename_destination=NEW,
        gold=gold,
        empty=empty,
        locks=inputs,
        results=results,
        model_calls=0,
        delivery="Reuse only matching signed and final trees and byte-identical patches.",
    )
    path = ART / "rename-rescore.json"
    if path.exists():
        assert read(path) == record
    else:
        path.write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
