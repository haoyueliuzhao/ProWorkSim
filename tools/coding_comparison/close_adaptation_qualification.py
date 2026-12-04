"""Decide the engineering release from original and explicitly amended, version-bound run evidence."""

from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, digest, read, rel, save
import report_adaptation_admission as base
import qualify_adaptation_helpers as first
import qualify_adaptation_helpers_r2 as second
from proworksim.software_fixed_organization_clone_v131 import clone_function


def assess(module):
    p = read(module.DEST / "protocol.json")
    t = next(iter(p["cases"]))
    f = module.DEST / "live" / (t + ".json")
    if not f.exists():
        return None
    rec = read(f)
    ep = ROOT / rec["episode"]
    if rec["status"] != "closed":
        return dict(
            generation=rec["status"],
            error=rec.get("error"),
            episode=rel(ep),
            accepted=False,
            usage=rec["usage"],
        )
    shim = SimpleNamespace(**{**vars(base.gate), "DEST": module.DEST})
    row = clone_function(base.row, {**vars(base), "gate": shim})(t, p)
    receipts = base.lines(ep / "nested-assertion.jsonl")
    wire = {}
    for q in (ep / "api").glob("*/request.json"):
        v = read(q)["payload"]
        for m in v["wire"]["messages"]:
            text = m.get("content")
            if m["role"] == "user" and isinstance(text, str):
                wire.setdefault((v["member_id"], sha256(text.encode()).hexdigest()), []).append(
                    v["request_id"]
                )
    exposures = [
        dict(
            actor=e["actor"],
            source=e["request"],
            tree=e["tree"],
            wire=wire.get((e["actor"], e["wire_sha256"]), []),
        )
        for e in receipts
    ]
    got = any(x["tree"] == p["cases"][t]["tree"] and x["wire"] for x in exposures)
    verify = row["trace"]
    return dict(
        generation=rec["status"],
        termination=row["termination"],
        episode=rel(ep),
        exposure=got,
        accepted=bool(
            got
            and row["met"]
            and verify["all_paid_bound"]
            and verify["event_replay"]
            and verify["graphs_replay"]
            and not verify["unmatched_tool_origins"]
        ),
        engineering_task_witness=row["met"],
        same_tree_delivery=row["same_tree_legal_submission"],
        usage=rec["usage"],
        routed=exposures,
        test_evidence=row["evidence"],
        final_source=row["source"],
        trace_sha256=verify["index_sha256"],
        source_comparison=digest(f),
    )


def run():
    result = read(ART / "engineering/verdict.json")
    original, result2 = assess(first), assess(second)
    cases = dict(result["cases"])
    case = next(iter(read(first.DEST / "protocol.json")["cases"]))
    if result2:
        cases[case] = result2["accepted"]
    branch_complete = original is not None and result2 is not None
    save(
        ART / "engineering/admission-review.json",
        dict(
            original_cases=result["cases"],
            original_verdict=digest(ART / "engineering/verdict.json"),
            nested_original=original,
            nested_corrected=result2,
            case_sources={
                k: (
                    "targeted R2 extension"
                    if k == case
                    else "initial live qualification; no corresponding helper path"
                )
                for k in cases
            },
            complete=branch_complete,
            cases=cases,
            admitted=bool(
                branch_complete
                and all(cases.values())
                and result["live_stream_controls"]
                and result["complete_replay"]
                and result["sdk"]
            ),
            boundary="R1 zero-exposure is retained even if its member independently succeeds. A real exposure and the intended two public behaviors on the same final product are required for R2; the other two passed engineering cases had no qualifying helper path. These are engineering witnesses, not official task scores.",
        ),
    )


if __name__ == "__main__":
    run()
