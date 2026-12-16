"""Audit local organization pilot. Never open grader tests or change a candidate."""

from collections import Counter
import json
import sys
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import product
from review_local_v322_v324 import content
from peer_trial_v326 import folder
from report_local_v318 import read

WORK = folder("v327")
GEN = WORK / "generation"
ART = Path(__file__).resolve().parents[2] / "artifacts/local-v327"
ARMS = "SKID"


def run_data(task, arm):
    d = GEN / ("Q-" + arm) / task
    ep = d / "episode"
    started = read(d / "started.json", {})
    rec = read(d / "generation-status.json", {})
    seed = read(d / "opening.json", {})
    end = read(d / "endpoints.json", {})
    calls = read(d / "local-calls.json", [])
    decisions = [read(f, {}) for f in sorted((ep / "decisions").glob("*/decision.json"))]
    tags = Counter(x.get("status", "unknown") for x in decisions)
    cuts = [read(f) for f in (ep / "natural-boundaries").glob("*.json")]
    item = dict(
        task=task,
        arm=arm,
        status=rec.get("status", "active" if started else "waiting"),
        opening=seed.get("status"),
        opening_size=len((seed.get("graph") or {}).get("members", [])) if arm != "S" else 1,
        shared_charge=seed.get("tokens", 0),
        worker_calls=sum(c["role"] == "worker" for c in calls),
        logical_tokens=sum(c["total_tokens"] for c in calls) + seed.get("tokens", 0),
        technical_error=rec.get("error"),
        decisions=dict(tags),
        cuts=cuts,
        capture_errors=len(list((ep / "natural-boundaries").glob("*/capture-error.json"))),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
    )
    if arm in "ID" and seed:
        item["opening_matches_shared"] = seed == read(GEN / "openings/Q" / task / "seed.json")
    first = next((c for c in calls if c["role"] == "worker"), None)
    if first:
        wire = read(ep / "api" / first["request"] / "http_request.raw")
        view = json.loads(wire["messages"][-1]["content"])
        item["worker_protocol_ok"] = (
            ("independent_work" in view["decision_context"]) == (arm != "S")
            and "independent_evidence" not in view["task_context"]
            and wire["chat_template_kwargs"]["enable_thinking"] is True
        )
    return item


def audit(row):
    from audit_local_v321 import workers
    from review_local_v322_v324 import publications

    d = GEN / ("Q-" + row["arm"]) / row["task"]
    ep = d / "episode"
    endpoint = read(d / "endpoints.json")["code"]
    final = endpoint["source_reference"]
    events = workers(d, final)
    outcomes = read(ep / "boundary.json")["outcomes"]
    calls = [c for c in read(d / "local-calls.json") if c["role"] == "worker"]
    start = read(d / "started.json")["time"]
    checks = []
    messages = []
    edits = []
    for ev, c in zip(events, calls, strict=True):
        if not ev["ok"]:
            continue
        res = outcomes[ev["step"] - 1]["response"].get("result") or {}
        if ev["tool"] == "run_tests":
            diag = res.get("public_diagnostic") or {}
            test = res.get("versioned_test") or {}
            checks.append(
                dict(
                    step=ev["step"],
                    member=ev["actor"],
                    state=diag.get("state"),
                    cases=diag.get("counts", {}).get("tests_run"),
                    same_source=ev["final_source"],
                    same_tree=ev["tested_tree"] == endpoint["tree"],
                    claims=[x.get("requirement_id") for x in test.get("requirement_claims", [])],
                )
            )
        if ev["tool"] == "send_message" and res.get("message_sequence"):
            receipt = res.get("receipt_binding") or {}
            messages.append(
                dict(
                    step=ev["step"],
                    sender=ev["actor"],
                    binding=receipt.get("mode"),
                    test_ids=sorted(set(x["test_sequence"] for x in receipt.get("checks", []))),
                )
            )
        if ev.get("version") and ev["tool"] in {
            "replace_file",
            "create_file",
            "write_file",
            "integrate_patch",
            "rename_file",
            "delete_file",
        }:
            edits.append((ev, c))
    # This timing proxy cannot establish when the entire candidate would first pass.
    first = None
    if row["code"] is True:
        names = {
            line[6:]
            for line in (d / "locked.patch").read_text(errors="replace").splitlines()
            if line.startswith("+++ b/") and product(line[6:])
        }
        if names:
            expected = content(ep, final, names)
            for e, c in edits:
                affected = names.intersection(e["paths"])
                if not affected:
                    continue
                snap = content(ep, e["version"], affected)
                retained = sorted(
                    k for k in affected if snap[k] is not None and snap[k] == expected[k]
                )
                if retained:
                    first = dict(
                        member=e["actor"],
                        step=e["step"],
                        files=retained,
                        seconds_to_model_response=round(c["finished"] - start, 3),
                    )
                    break
    decisions = read(ep / "result.json")["decisions"]
    ops = [op for r in decisions if r["status"] == "CHANGE" for op in r["completed"]]
    return dict(
        checks=checks,
        messages=messages,
        retained_edit_proxy=first,
        publications=publications(ep, events, final),
        operations=ops,
        worker_turns=dict(Counter(e["actor"] for e in events)),
        changed_dimensions=dict(Counter(o.get("dimension", "unlabeled") for o in ops)),
    )


def report(full=False):
    plan = read(ART / "preregistration.json")
    rows = []
    for task in plan["pilot"]:
        for arm in ARMS:
            row = run_data(task, arm)
            if full and row["status"] == "closed" and type(row["code"]) is bool:
                try:
                    row["evidence"] = audit(row)
                except Exception as exc:
                    row["audit_error"] = repr(exc)[:300]
            rows.append(row)
    summary = {}
    for arm in ARMS:
        v = [r for r in rows if r["arm"] == arm]
        closed = [r for r in v if r["status"] == "closed"]
        summary[arm] = dict(
            states=dict(Counter(r["status"] for r in v)),
            calls=sum(r["worker_calls"] for r in v),
            code=sum(r["code"] is True for r in v),
            delivery=sum(r["delivery"] is True for r in v),
            graded=sum(type(r["delivery"]) is bool and type(r["code"]) is bool for r in v),
            mean_tokens=round(sum(r["logical_tokens"] for r in closed) / len(closed))
            if closed
            else None,
            decisions=dict(sum((Counter(r["decisions"]) for r in v), Counter())),
            snapshots=sum(len(r["cuts"]) for r in v),
        )
    return dict(summary=summary, rows=rows)


if __name__ == "__main__":
    full = sys.argv[1:] == ["--on-completion"]
    if full:
        while not read(GEN / "summary.json"):
            time.sleep(60)
    result = report(full)
    if full:
        tmp = WORK / "outcomes.tmp"
        tmp.write_text(json.dumps(result, indent=2) + "\n")
        tmp.replace(WORK / "outcomes.json")
    print(json.dumps(result["summary"], indent=2))
