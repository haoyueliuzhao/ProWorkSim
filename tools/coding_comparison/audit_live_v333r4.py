"""Measure r6 prompts, response to failures, candidate reviews and locked official results."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse
import json
import time

from audit_local_v333 import load, EDITS
from verify_live_v333 import first_effect

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v333r4"
WORK = ROOT / "runs/local-v333r4"
GEN = WORK / "generation"


def measures(ep):
    events = load(ep / "boundary.json")["outcomes"]
    decisions = load(ep / "result.json")["decisions"]
    roles = Counter(
        op["role"]
        for d in decisions
        for op in d.get("completed") or []
        if op["operation"] == "TURN" and op.get("role")
    )
    counts = Counter()
    first = None
    edits = []
    for n, e in enumerate(events, 1):
        action = e.get("decision") or {}
        name = action.get("action")
        args = action.get("arguments") or {}
        reply = e.get("response") or {}
        if not reply.get("ok"):
            refusal = ((reply.get("error") or {}).get("rejection") or {}).get("code")
            if refusal:
                counts["rejected/" + refusal] += 1
            continue
        v = reply.get("result") or {}
        if name in EDITS:
            counts["edits"] += 1
            if not Path(args["path"]).name.startswith("test_"):
                edits.append(n)
        if name in ("run_tests", "run_patch_review_tests") and v.get("executed"):
            counted = (v.get("counts", {}).get("tests_run") or 0) > 0
            counts["executed"] += 1
            counts["counted"] += int(counted)
            if counted and not v.get("passed") and first is None:
                first = n
        if name in (
            "open_patch_review",
            "run_patch_review_tests",
            "submit_integration",
            "fix_patch",
            "integrate_patch",
        ):
            counts[name] += 1
        if name == "recover_candidate":
            counts[args["mode"]] += 1
        if v.get("structural_choices"):
            counts["structural_resolution"] += 1
    next_edit = next((n for n in edits if first and n > first), None)
    gap = None
    if first:
        stop = next_edit or len(events) + 1
        interval = events[first : stop - 1]
        gap = dict(
            first_failure_member=events[first - 1]["worker_id"],
            next_product_edit=next_edit,
            next_editor=events[next_edit - 1]["worker_id"] if next_edit else None,
            intervening_actions=Counter(
                (e.get("decision") or {}).get("action") or e["status"]
                for e in interval
                if e["status"] not in {"team_budget_exhausted", "model_budget_exhausted"}
            ),
            intervening_changes=sum(
                d["status"] == "CHANGE" and first <= d["opportunity"] < stop for d in decisions
            ),
        )
    return dict(
        after_failure=gap,
        changes=sum(d["status"] == "CHANGE" for d in decisions),
        priority_roles=roles,
        actions=counts,
        implementation_edits=edits,
        first_failure=first,
        product_edit_after_failure=any(n > first for n in edits) if first else None,
    )


def task(iid, plan, *, gen=GEN, inspect_request=None):
    base = gen / "Q-D" / iid
    ep = base / "episode"
    calls = load(base / "local-calls.json", [])
    end = load(base / "endpoints.json", {})
    status = load(base / "generation-status.json", {})
    state = status.get("status", "started" if (base / "started.json").is_file() else "waiting")
    r = dict(
        task=iid,
        state=state,
        termination=status.get("termination"),
        calls=len(calls),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
    )
    if not calls:
        return r
    seed = load(base / "opening.json")
    original = load(ROOT / "runs/local-v330r2/generation/openings/Q" / iid / "seed.json")
    model = plan["models"]["Q"]
    r.update(
        same_opening=bool(seed) and seed == original,
        team_tokens=sum(c["total_tokens"] for c in calls) + seed["tokens"],
        model_thinking=all(
            c["model"] == model["repo"]
            and c["revision"] == model["revision"]
            and c["thinking"]
            and c["replica"] == plan["task_replica"][iid]
            for c in calls
        ),
    )
    signal_counts = Counter()
    for c in calls:
        if c["role"] not in {"worker", "osa"}:
            continue
        worker = c["role"] == "worker"
        path = ep / ("api" if worker else "osa-api") / c["request"]
        wire = load(path / "http_request.raw")
        body = json.loads(wire["messages"][-1]["content"])
        if inspect_request:
            inspect_request(r,worker,wire,body)
        if worker and "worker_prompt" not in r:
            r.update(
                worker_prompt="A reproduction alone" in wire["messages"][0]["content"],
                reasoning=bool(c.get("reasoning_present") or c.get("reasoning_tokens")),
                first_usage=load(path / "http_response.raw")["usage"]["total_tokens"]
                == c["total_tokens"],
                effect=first_effect(ep),
            )
        if worker:
            ctx = body.get("decision_context", {})
            for k in ("repair_status", "priority_work", "independent_check", "public_selectors"):
                if ctx.get(k):
                    signal_counts[k] += 1
            for f in wire.get("tools", []):
                if f["function"]["name"] in ("open_patch_review", "run_patch_review_tests"):
                    signal_counts["visible_" + f["function"]["name"]] += 1
        elif "decision_state" in body:
            signal = body["decision_state"].get("repair_status")
            r["osa_prompt"] = "Compare repair_status.failures" in wire["messages"][0][
                "content"
            ] and bool(signal)
            roles = {
                o.get("role")
                for choice in body.get("choices", {}).values()
                for o in choice["operations"]
            }
            for role in ("repair_candidate", "check_publication", "release_candidate"):
                if role in roles:
                    signal_counts["offered_" + role] += 1
    r["observed_requests"] = signal_counts
    if state == "closed":
        r["budget_matches"] = status["logical_tokens"] == r["team_tokens"] <= plan["team_tokens"]
        if end:
            r["grade_matches"] = (
                sha256((base / "locked.patch").read_bytes()).hexdigest() == end["code"]["patch"]
            )
        r.update(measures(ep))
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--final", action="store_true")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Wait for the queue summary, then save the comparison inside the run folder",
    )
    args = parser.parse_args()
    if args.watch:
        while not load(GEN / "summary.json"):
            time.sleep(60)
    plan = load(ART / "protocol.json")
    if not plan:
        raise SystemExit("Deployment pending")
    assert plan["managed_interface"] == "coding-surface-r6"
    rows = []
    for t in plan["pilot"]:
        try:
            row = task(t, plan)
        except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
            row = dict(
                task=t, state="audit_error", error=str(exc)[:250], calls=0, code=None, delivery=None
            )
        if args.watch or args.final:
            before = ROOT / "runs/local-v333r3/generation/Q-D" / t
            historical = measures(before / "episode")
            end = load(before / "endpoints.json")
            row["r5"] = dict(
                **historical,
                code=end["code"]["resolved"],
                delivery=end["delivery"]["resolved"],
                tokens=load(before / "generation-status.json")["logical_tokens"],
            )
        rows.append(row)
    totals = dict(
        states=Counter(r["state"] for r in rows),
        calls=sum(r["calls"] for r in rows),
        workers=sum(r.get("worker_prompt") is True for r in rows),
        actions=sum(bool(r.get("effect")) for r in rows),
        osa_views=sum(r.get("osa_prompt") is True for r in rows),
        graded=sum(type(r["code"]) is bool for r in rows),
        correct_code=sum(r["code"] is True for r in rows),
        correct_delivery=sum(r["delivery"] is True for r in rows),
        offers=sum((Counter(r.get("observed_requests", {})) for r in rows), Counter()),
        failures=sum(bool(r.get("first_failure")) for r in rows),
        repaired_after_failure=sum(r.get("product_edit_after_failure") is True for r in rows),
    )
    data = dict(time=datetime.now(timezone.utc).isoformat(), totals=totals, rows=rows)
    if args.watch:
        with (WORK / "paired-audit.json").open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        print(json.dumps(totals))
        return
    if args.snapshot or args.final:
        if args.final:
            assert (GEN / "summary.json").is_file()
        else:
            assert totals["actions"]
        out = ART / ("outcomes.json" if args.final else "live-start.json")
        with out.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
