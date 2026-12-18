"""Read local r5 receipts. No model, scheduler, grading or container operations."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from audit_local_v333 import load
from verify_live_v333 import first_effect

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v333r3"
GEN = ROOT / "runs/local-v333r3/generation"
WATCH = {
    "recover_candidate",
    "resolve_conflict",
    "fix_patch",
    "integrate_patch",
    "submit_integration",
}


def opportunities(ep, calls):
    """Count requests with each option, including unsuccessful or unused opportunities."""
    visible = Counter()
    first = {}
    for c in calls:
        if c["role"] != "worker":
            continue
        wire = load(ep / "api" / c["request"] / "http_request.raw")
        if wire is None:
            visible["missing_request"] += 1
            continue
        options = set()
        for tool in wire.get("tools", []):
            f = tool["function"]
            if f["name"] not in WATCH:
                continue
            if f["name"] == "recover_candidate":
                modes = f["parameters"]["properties"]["mode"].get("enum", [])
                options.update("recover_candidate/" + mode for mode in modes)
            else:
                options.add(f["name"])
        for key in sorted(options):
            visible[key] += 1
            first.setdefault(key, dict(member=c["member"], request=c["request"]))
    return dict(requests=visible, first=first)


def receipts(task, plan, details=False):
    folder = GEN / "Q-D" / task
    ep = folder / "episode"
    calls = load(folder / "local-calls.json", [])
    status = load(folder / "generation-status.json", {})
    end = load(folder / "endpoints.json", {})
    row = dict(
        task=task,
        state=status.get("status", "started" if (folder / "started.json").exists() else "waiting"),
        calls=len(calls),
        physical_tokens=sum(c["total_tokens"] for c in calls),
        termination=status.get("termination"),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
    )
    if not calls:
        return row
    opening = load(folder / "opening.json")
    original = load(ROOT / "runs/local-v330r2/generation/openings/Q" / task / "seed.json")
    row["same_opening"] = opening is not None and opening == original
    row["team_tokens"] = row["physical_tokens"] + (opening or {}).get("tokens", 0)
    model = plan["models"]["Q"]
    row["same_model_thinking"] = all(
        c["model"] == model["repo"]
        and c["revision"] == model["revision"]
        and c["replica"] == plan["task_replica"][task]
        and c["thinking"]
        for c in calls
    )
    first = next((c for c in calls if c["role"] == "worker"), None)
    if first:
        path = ep / "api" / first["request"]
        wire = load(path / "http_request.raw")
        response = load(path / "http_response.raw")
        row["first_worker"] = dict(
            r5_prompt="Protect useful changes before rewriting them"
            in wire["messages"][0]["content"],
            thinking=wire["chat_template_kwargs"]["enable_thinking"],
            reasoning=bool(first.get("reasoning_present") or first.get("reasoning_tokens")),
            usage_matches=response["usage"]["total_tokens"] == first["total_tokens"],
            effect=first_effect(ep),
        )
    first_osa = next((c for c in calls if c["role"] == "osa"), None)
    if first_osa:
        wire = load(ep / "osa-api" / first_osa["request"] / "http_request.raw")
        body = json.loads(wire["messages"][-1]["content"])
        row["first_osa"] = dict(
            r5_prompt="Check candidate_status first" in wire["messages"][0]["content"],
            candidate_status=bool((body.get("decision_state") or {}).get("candidate_status")),
        )
    if details:
        row["options"] = opportunities(ep, calls)
    if row["state"] == "closed":
        row["budget_matches"] = (
            row["team_tokens"] == status["logical_tokens"] <= plan["team_tokens"]
        )
        attempts, successes = Counter(), Counter()
        chain = []
        for step, event in enumerate(load(ep / "boundary.json")["outcomes"], 1):
            d = event.get("decision") or {}
            name = d.get("action")
            if name in WATCH:
                if name == "recover_candidate":
                    name += "/" + str((d.get("arguments") or {}).get("mode"))
                attempts[name] += 1
                if (event.get("response") or {}).get("ok"):
                    successes[name] += 1
                    r = event["response"].get("result") or {}
                    chain.append(
                        dict(
                            step=step,
                            member=event["worker_id"],
                            action=name,
                            source=r.get("source_reference"),
                            patch=r.get("patch_id"),
                            conflicts=r.get("conflict_count"),
                        )
                    )
        row.update(attempts=attempts, successes=successes, chain=chain)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", action="store_true", help="Save the first live observation once"
    )
    parser.add_argument(
        "--details", action="store_true", help="Count tool availability in recorded requests"
    )
    args = parser.parse_args()
    plan = load(ART / "protocol.json")
    if not plan:
        raise SystemExit("Waiting for deployment")
    rows = [receipts(task, plan, args.details) for task in plan["pilot"]]
    totals = dict(
        tasks=len(rows),
        states=Counter(r["state"] for r in rows),
        calls=sum(r["calls"] for r in rows),
        worker_responses=sum("first_worker" in r for r in rows),
        first_effects=sum(bool(r.get("first_worker", {}).get("effect")) for r in rows),
        osa_views=sum(bool(r.get("first_osa", {}).get("candidate_status")) for r in rows),
        graded=sum(type(r["code"]) is bool for r in rows),
        code_pass=sum(r["code"] is True for r in rows),
        correct_delivery=sum(r["delivery"] is True for r in rows),
    )
    data = dict(at=datetime.now(timezone.utc).isoformat(), totals=totals, rows=rows)
    if args.snapshot:
        if not totals["first_effects"]:
            raise SystemExit("No successful live action yet")
        with (ART / "live-start.json").open("x") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
