"""Replay the general public-test interface on archived receipts; never expose scores to workers."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from prepare_initial_panel_v266 import ROOT, RUN, read, save
import run_managed_coding as managed
from proworksim.software_public_regressions import public_test_design_feedback

ART = ROOT / "artifacts/osa-public-verification-v273-1"
GEN = RUN / "generation/osa-public-verification-v273-1"


def run():
    parent = read(ROOT / "artifacts/osa-organization-v273/gate-results.json")
    cases = {}
    for r in parent["rows"]:
        ep = (ROOT / r["raw_boundary"]).parent
        samples = []
        n = 0
        for o in read(ep / "boundary.json")["outcomes"]:
            d = o.get("decision") or {}
            v = (o.get("response") or {}).get("result") or {}
            if d.get("action") not in {"run_tests", "run_patch_review_tests"} or not v.get(
                "executed"
            ):
                continue
            n += 1
            native = v["versioned_test"]
            guidance = public_test_design_feedback(native)
            if guidance:
                assert guidance["candidate"] == native["tree_hash"]
                wrong = dict(native, tree_hash="a different tree")
                assert not public_test_design_feedback(wrong)
                samples.append(
                    dict(
                        public_test=n,
                        source=native["source_reference"],
                        status=guidance["status"],
                        facts=guidance.get("changed_check_outcomes"),
                        message=guidance.get("next") or guidance.get("meaning"),
                    )
                )
        cases[r["task"]] = dict(
            replayed=samples,
            old_seconds=sum(
                (f.with_name("observations.json").stat().st_mtime - f.stat().st_mtime)
                for f in (ep / "actor/baseline-comparisons").glob("*/attempt.json")
                if f.with_name("observations.json").exists()
            ),
        )
    GEN.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=GEN) as tmp:
        parent = Path(tmp)
        for i in range(4):
            p = parent / str(i)
            save(p / "attempt.json", {})
            save(p / "reference-time.json", dict(wall_seconds=10))
        assert managed.ComparedActor._reference_seconds(parent) == 200
        save(parent / "4" / "attempt.json", {})
        assert managed.ComparedActor._reference_seconds(parent) == 0
        save(parent / "4" / "reference-time.json", dict(wall_seconds=190))
        assert managed.ComparedActor._reference_seconds(parent) == 10
    assert all(
        any(x["status"] == "compared" for x in v["replayed"])
        for k, v in cases.items()
        if not k.startswith("scikit")
    )
    save(
        ART / "cpu-controls.json",
        dict(
            passed=True,
            cases=cases,
            short_comparisons_after_four="allowed",
            interrupted_attempt="charged conservatively",
            wrong_tree="withheld",
            api_calls=0,
        ),
    )


if __name__ == "__main__":
    run()
