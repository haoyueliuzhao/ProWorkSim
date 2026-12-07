"""Re-score the locked F patch only if the offline installation passes controls."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_team_value_v303 import old, V, GEN, PLAN, DEST
from score_verified25 import score

iid = "pydata__xarray-6461"
revision = "osa-v303-xarray-offline-grading"
results = {}
for method in ("gold", "empty", "F"):
    receipt = GEN.parents[1] / "scores" / revision / method / iid / "score.json"
    if not receipt.exists():
        score(iid, method, revision, V, frozen_panel=PLAN)
    results[method] = old.read(receipt)
    old.save(DEST / "xarray-offline-scorer.json", results)
    if method in ("gold", "empty") and results[method]["resolved"] is not (method == "gold"):
        raise ValueError("Offline environment control did not match")
target = GEN / "F" / iid / "endpoints.json"
endpoint = old.read(target)
if type(results["F"]["resolved"]) is bool and endpoint["code"]["resolved"] is None:
    old.freeze_file(target.with_name("endpoints-before-offline-grading.json"), endpoint)
    endpoint["code"].update(
        **results["F"],
        receipt=str(receipt.relative_to(old.ROOT)),
        status="official_report_offline_install",
    )
    old.save(target, endpoint)

# The official report can return resolved=false before collection without setting
# patch_successfully_applied. Reconcile only this immutable candidate against
# independent Git application and Python import receipts.
if results["F"]["resolved"] is None and endpoint["code"]["resolved"] is None:
    import hashlib

    logs = receipt.parent / "logs/run_evaluation"
    (report,) = logs.glob("*/*/*/report.json")
    raw = old.read(report)[iid]
    output = report.with_name("test_output.txt").read_text()
    applied = report.with_name("run_instance.log").read_text()
    patch = (GEN / "F" / iid / "locked.patch").read_bytes()
    assert hashlib.sha256(patch).hexdigest() == endpoint["code"]["patch"]
    assert b"\n+>>>>>>> incoming-patch" in patch
    assert "Applied patch xarray/core/computation.py cleanly." in applied
    assert "SyntaxError: invalid syntax (computation.py, line 1849)" in output
    assert (
        ">>>>>>> incoming-patch" in output and "Temporary failure in name resolution" not in output
    )
    assert raw["infra_failure"] is False and raw["resolved"] is False
    old.freeze_file(target.with_name("endpoints-before-offline-grading.json"), endpoint)
    endpoint["code"].update(
        resolved=False,
        reason="Candidate contains an unmerged Python conflict marker; import failed before test collection.",
        receipt=str(report.relative_to(old.ROOT)),
        status="official_unresolved_reconciled_import_error",
    )
    old.save(target, endpoint)
    old.save(DEST / "xarray-candidate-adjudication.json", endpoint["code"])
