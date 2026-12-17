"""Read-only v330/331 paired outcomes and natural-event index. Never open grader inputs."""

import json
import sys
import time
from collections import Counter
import report_local_v318 as report

ROOT = report.ROOT
VERSION = "v330r2" if "v330r2" in sys.argv[1:] else "v330"
ART = ROOT / f"artifacts/local-{VERSION}"
GEN = ROOT / f"runs/local-{VERSION}/generation"
read = report.read
ARMS = "SKID"
SECTIONS = {
    "project_state",
    "work_obligations",
    "organization_state",
    "independent_evidence",
    "resource_state",
}


def paired(rows, endpoint="delivery"):
    table = {(x["group"][-1], x["task"]): x for x in rows}
    tasks = sorted({x["task"] for x in rows})
    result = {}
    for left, right in ("KS", "IS", "IK", "DS", "DI", "DK"):
        diffs = Counter()
        for task in tasks:
            x, y = table[left, task], table[right, task]
            a, b = x[endpoint], y[endpoint]
            if type(a) is not bool or type(b) is not bool:
                diffs["unknown"] += 1
            elif a == b:
                diffs["both_pass" if a else "both_fail"] += 1
            else:
                diffs["win" if a else "loss"] += 1
        result[left + "-" + right] = dict(
            diffs,
            delta_pp=None
            if diffs["unknown"]
            else 100 * (diffs["win"] - diffs["loss"]) / len(tasks),
        )
    return result


def stream(base):
    """These are review leads, never labels for novelty, causal adoption, or omission."""
    ep = base / "episode"
    seed = read(base / "opening.json", {})
    group = base.parent.name
    same = None
    if group in ("Q-I", "Q-D") and seed:
        same = seed == read(GEN / "openings/Q" / base.name / "seed.json")
    member_count = len(seed.get("graph", {}).get("members", [])) if group != "Q-S" else 1
    messages = []
    patches = []
    tests = []
    changes = []
    inputs = []
    counters = Counter()
    for step, r in enumerate(read(ep / "boundary.json", {}).get("outcomes", []), 1):
        act = r.get("decision") or {}
        name = act.get("action")
        evidence = r.get("response") or {}
        data = evidence.get("result") or {}
        if not evidence.get("ok") or not isinstance(data, dict):
            continue
        who = r["worker_id"]
        counters[who] += 1
        if data.get("message_sequence") and name == "send_message":
            messages.append(
                dict(
                    step=step,
                    sender=who,
                    recipient=act.get("arguments", {}).get("recipient"),
                    sequence=data["message_sequence"],
                    binding=(data.get("receipt_binding") or {}).get("mode"),
                )
            )
        if name in ("fix_patch", "integrate_patch", "handoff_patch", "adopt_evidence"):
            patches.append(
                dict(
                    step=step,
                    actor=who,
                    tool=name,
                    patch=data.get("patch_id") or act.get("arguments", {}).get("patch_id"),
                    pending=bool(data.get("channel_request")),
                    conflict=data.get("conflict_count"),
                )
            )
        t = data.get("versioned_test")
        if t:
            tests.append(
                dict(
                    step=step,
                    actor=who,
                    sequence=t.get("test_sequence"),
                    source=t.get("source_reference"),
                    cases=t.get("executed_case_count"),
                    execution=t.get("execution_status"),
                    coverage=t.get("semantic_status"),
                )
            )
    for c in read(base / "local-calls.json", []):
        if c["role"] != "osa":
            continue
        wire = read(ep / "osa-api" / c["request"] / "http_request.raw")
        if not wire:
            inputs.append(dict(request=c["request"], missing=True))
            continue
        body = json.loads(wire["messages"][-1]["content"])
        data = body.get("decision_state", {})
        facts = data.get("independent_evidence", {})
        inputs.append(
            dict(
                request=c["request"],
                full=set(data) == SECTIONS,
                repair=(body.get("repair") or {}).get("mode"),
                messages=[m["sequence"] for m in facts.get("findings", [])],
                products=[(p["id"], p["state"]) for p in facts.get("products", [])],
            )
        )
    for path in sorted((ep / "decisions").glob("*/decision.json")):
        record = read(path)
        if not record:
            continue
        st = read(path.with_name("state.json"), {})
        trigger = st.get("project_graph", {}).get("trigger") or {}
        changes.append(
            dict(
                step=record.get("opportunity"),
                observations=trigger.get("possible_gaps"),
                pending=(trigger.get("workload") or {}).get("pending"),
                blocked=(trigger.get("workload") or {}).get("blocked"),
                candidates=len(st.get("candidates", {})),
                result=record.get("status"),
                operations=[
                    {
                        k: o[k]
                        for k in ("dimension", "operation", "task", "member", "peer", "role")
                        if k in o
                    }
                    for o in record.get("completed", [])
                ],
                verification_targets=record.get("verification_targets"),
            )
        )
    shown = {i for frame in inputs for i in frame.get("messages", [])}
    return dict(
        task=base.name,
        group=group,
        opening_size=member_count or None,
        seed_matches=same,
        actions=counters,
        messages=messages,
        products=patches,
        tests=tests,
        osa_requests=inputs,
        decisions=changes,
        messages_in_osa_frames=sorted(shown),
        messages_outside_frames=sorted({m["sequence"] for m in messages} - shown)
        if group == "Q-D"
        else None,
    )


def main():
    report.ART, report.GEN, report.VERSION = ART, GEN, VERSION
    summary = report.report()
    rows = summary["rows"]
    review = [
        stream(GEN / r["group"] / r["task"])
        for r in rows
        if r["state"] == "closed" and r.get("framework") != "OpenHands-Single"
    ]
    for row in rows:
        base = GEN / row["group"] / row["task"]
        started = read(base / "started.json", {}).get("time")
        ended = read(base / "generation-status.json", {}).get("finished")
        row["generation_wall_seconds"] = round(ended - started, 2) if ended and started else None
    for group, total in summary["groups"].items():
        subset = [r for r in rows if r["group"] == group]
        n = sum(r["delivery"] is True for r in subset)
        total["logical_tokens_per_correct_delivery"] = (
            round(sum(r["usage"]["tokens"] for r in subset) / n)
            if n and total["graded"] == len(subset)
            else None
        )
    results = dict(
        groups=summary["groups"],
        physical=summary["physical"],
        pairs=paired(rows, "code")
        if any(r.get("framework") == "OpenHands-Single" for r in rows)
        else paired(rows),
        code_pairs=paired(rows, "code"),
        project_delivery_pairs={k: v for k, v in paired(rows).items() if not k.endswith("-S")},
        shared_opening_mismatches=[r["task"] for r in review if r["seed_matches"] is False],
        review_note="Natural events only. Missing from a default OSA frame is not proof of a missed opportunity. Confirm usefulness, novelty and causal adoption separately.",
        rows=rows,
        review=review,
    )
    print(
        json.dumps(
            {k: v for k, v in results.items() if k not in ("rows", "review")},
            ensure_ascii=False,
            indent=2,
        )
    )
    if "--save" in sys.argv or "--after-batch" in sys.argv:
        if (
            not (GEN / "summary.json").exists()
            or len(rows) != 32
            or any(r["state"] not in ("closed", "technical_unknown") for r in rows)
        ):
            raise RuntimeError("Wait for final batch accounting")
        target = GEN.parent if "--after-batch" in sys.argv else ART
        with (target / "paired-audit.json").open("x") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
            f.write("\n")


if __name__ == "__main__":
    if "--after-batch" in sys.argv:
        while not (GEN / "summary.json").is_file():
            time.sleep(60)
        time.sleep(2)
    main()
