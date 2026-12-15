"""Read v324 real requests, worker opportunities and official endpoints without any inference."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import A, EDITS, ROOT, RUN, read, workers

ART = ROOT / "artifacts/local-v324"
GEN = RUN / "generation/osa-local-v324"
NOTABLE = EDITS | {
    "submit_integration",
    "complete_work",
    "complete_evidence",
    "handoff_patch",
    "fix_patch",
    "adopt_evidence",
    "run_tests",
}


def handoffs(base, code):
    ep = base / "episode"
    events = workers(base, code["source_reference"])
    by_step = {e["step"]: e for e in events}
    selected = []
    progress = []
    step = 0
    with (ep / "runtime/experience.jsonl").open() as f:
        for line in f:
            if (
                '"fixed_organization_opportunity"' not in line
                and '"handoff_progress_v324"' not in line
            ):
                continue
            record = json.loads(line)
            data = record["payload"]
            if record["kind"] == "fixed_organization_opportunity":
                step += 1
                if data["selection_basis"] in ("correct_handoff", "finish_draft"):
                    ev = by_step[step]
                    assert ev["actor"] == data["member"]
                    selected.append(
                        dict(
                            step=step,
                            member=ev["actor"],
                            reason=data["selection_basis"],
                            action=ev["tool"],
                            ok=ev["ok"],
                        )
                    )
            if record["kind"] == "handoff_progress_v324":
                progress.append(dict(step=step, member=record["worker_id"], **data))
    presentations = []
    calls = [c for c in read(base / "local-calls.json") if c["role"] == "worker"]
    for ev, call in zip(events, calls, strict=True):
        if ev["actor"] != A:
            continue
        wire = read(ep / "api" / call["request"] / "http_request.raw")
        card = json.loads(wire["messages"][-1]["content"])["decision_context"]
        status = card["handoff_status"]
        if status["members"] or ev["tool"] == "submit_integration":
            presentations.append(
                dict(
                    step=ev["step"],
                    action=ev["tool"],
                    state=status["members"],
                    available=[a["id"] for a in card["workspace"]["available"]],
                    included=card["workspace"]["included"],
                )
            )
    judgments = []
    for d in read(ep / "result.json")["decisions"]:
        path = ep / "decisions" / f"{d['opportunity']:04d}" / "assessment.json"
        trace = read(path)[0] if path.exists() else {}
        judgments.append(
            dict(
                step=d["opportunity"],
                status=d["status"],
                deferred=len(trace.get("deferred_for_handoff", [])),
                handoff=trace.get("handoff_status"),
                operations=[
                    {
                        k: o[k]
                        for k in ("dimension", "operation", "member", "task", "role")
                        if k in o
                    }
                    for o in d.get("completed", [])
                ],
            )
        )
    timeline = [
        {
            k: e[k]
            for k in (
                "step",
                "tool",
                "actor",
                "ok",
                "error",
                "patch_id",
                "accepted",
                "executed",
                "cases",
                "passed",
                "final_source",
                "paths_before",
            )
            if k in e
        }
        for e in events
        if e["tool"] in NOTABLE
    ]
    rpc = []
    for request in sorted((ep / "public-test-rpc").glob("*/request.json")):
        q = read(request)
        response = read(request.with_name("response.json"))
        rpc.append(
            dict(
                call=q["call_index"],
                member=q["actor_id"],
                version=q["source_reference"]["version_id"],
                selection=q["public_test_selection"],
                validation=response["validation_status"],
            )
        )
    return dict(
        public_tests=rpc,
        worker_turns=len(events),
        priority_turns=selected,
        progress=progress,
        signer_views=presentations,
        decisions=judgments,
        milestones=timeline,
    )


def audit():
    plan = read(ART / "protocol.json")
    result = read(GEN / "summary.json")
    assert all(
        read(GEN / "Q-I" / task / "opening.json") == read(GEN / "Q-D" / task / "opening.json")
        for task in plan["pilot"]
    )
    prior = read(ART.with_name("local-v323") / "audit.json")
    baseline = {(e["task"], e["arm"]): e for e in prior["records"]}
    rows = []
    for r in result["rows"]:
        base = GEN / r["group"] / r["task"]
        rec = dict(
            task=r["task"],
            arm=r["group"][-1],
            status=r["state"],
            code=r["code"],
            delivery=r["delivery"],
            tokens=r["usage"]["tokens"],
            usage=r["usage"],
            opening_tokens=read(base / "opening.json")["tokens"],
            termination=r["termination"],
        )
        if (base / "endpoints.json").exists():
            end = read(base / "endpoints.json")
            code = end["code"]
            assert hashlib.sha256((base / "locked.patch").read_bytes()).hexdigest() == code["patch"]
            clean = read(base / "episode/actor/cleanup.json")
            assert (
                clean["owned_actor_removed"]
                and not clean["transport_errors"]
                and not clean["other_objects_touched"]
            )
            initial = read(base / "episode/actor/preflight.json")["tree_sha256"]
            old = baseline[(rec["task"], rec["arm"])]
            assert initial == old["initial_tree"]
            rec["initial_tree"] = initial
            rec["v323"] = {k: old[k] for k in ["raw_code", "raw_delivery", "empty", "tokens"]}
            if code.get("receipt") and code["status"] == "official_report":
                folder = (ROOT / code["receipt"]).parent
                (report,) = folder.rglob("report.json")
                verdict = read(report)[rec["task"]]
                assert verdict["resolved"] == code["resolved"] and not verdict["infra_failure"]
                assert (report.parent / "patch.diff").read_bytes() == (
                    base / "locked.patch"
                ).read_bytes()
                rec["official"] = {
                    k: dict(passed=len(v["success"]), failed=v["failure"])
                    for k, v in verdict["tests_status"].items()
                    if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
                }
            rec.update(
                empty=code["empty"],
                code_status=code["status"],
                delivery_status=end["delivery"]["status"],
                tree=code["tree"],
                delivery_tree=end["delivery"]["tree"],
                **handoffs(base, code),
            )
        rows.append(rec)
    assert len(rows) == len(plan["pilot"]) * len(plan["routes"])
    counts = Counter()
    for r in rows:
        for e in r.get("milestones", []):
            counts[e["tool"] + ("/ok" if e["ok"] else "/rejected")] += 1
        for e in r.get("priority_turns", []):
            counts["priority/" + e["reason"]] += 1
        for e in r.get("priority_turns", []):
            if e["reason"] != "finish_draft" or e["action"] != "fix_patch" or not e["ok"]:
                continue
            publication = next(m for m in r["milestones"] if m["step"] == e["step"])
            patch = publication["patch_id"]
            merged = next(
                (
                    m["step"]
                    for m in r["milestones"]
                    if m["step"] > e["step"]
                    and m["actor"] == A
                    and m["tool"] == "integrate_patch"
                    and m["ok"]
                    and m.get("patch_id") == patch
                ),
                None,
            )
            e.update(
                patch=patch,
                signer_merge_step=merged,
                listed_at_submission=any(
                    v["action"] == "submit_integration" and patch in v["included"]
                    for v in r["signer_views"]
                ),
            )
        counts["deferred_menus"] += sum(bool(d["deferred"]) for d in r.get("decisions", []))
    return dict(
        scope="One fresh run per team on repeated development tasks. A displayed draft is not a publication. A merged patch is not proof of a correct contribution.",
        groups=result["groups"],
        physical=result["physical"],
        counts=counts,
        rows=rows,
    )


if __name__ == "__main__":
    data = audit()
    print(data["counts"])
    (ART / "results.json").write_text(json.dumps(data, indent=2) + "\n")
