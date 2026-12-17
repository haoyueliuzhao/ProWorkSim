"""One row per original task/arm. Preserve technical stops and physical costs separately."""

import json
from collections import Counter
from hashlib import sha256
import sys
import time

from observe_local_v332 import paired, stream, ART, GEN, ROOT
from report_local_v318 import read, usage

WORK = ROOT / "runs/local-v330r1"
RECOVERY = WORK / "generation/osa-local-v330"
PLAN = read(ART.with_name("local-v330r1") / "plan.json")


def fingerprint(ops):
    return sha256(
        json.dumps(ops, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def audit(final=False):
    repairs = {(j["task"], j["arm"]): j for j in PLAN["jobs"]}
    rows = []
    origins = []
    reviews = []
    all_calls = []
    protocol = read(ART / "protocol.json")
    for task in protocol["pilot"]:
        opening = read(GEN / "openings/Q" / task / "local-calls.json")
        all_calls.extend(opening)
        original_ops = read(GEN / "Q-I" / task / "episode/opening-contract.json")["receipt"][
            "operations"
        ]
        for group in protocol["routes"]:
            src = GEN / group / task
            job = repairs.get((task, group))
            selected = src
            if job:
                original = src / "generation-status.json"
                assert (
                    sha256(original.read_bytes()).hexdigest() == job["original"]
                    and read(original)["status"] == "technical_unknown"
                )
                prior = read(src / "local-calls.json", [])
                assert len(prior) == job["calls_before"]
                all_calls.extend(prior)
                origins.append(
                    dict(
                        task=task, group=group, physical=usage(prior), error=read(original)["error"]
                    )
                )
                selected = RECOVERY / group / task
            calls = read(selected / "local-calls.json", [])
            all_calls.extend(calls)
            status = read(selected / "generation-status.json", {})
            ep = selected / "episode"
            endpoints = read(selected / "endpoints.json", {})
            seed = read(selected / "opening.json")
            active = (selected / "started.json").exists()
            state = status.get("status", "started" if active else "waiting")
            logical = usage(calls + (opening if group in ("Q-I", "Q-D") and seed else []))
            row = dict(
                task=task,
                group=group,
                origin="recovery" if job else "original",
                state=state,
                code=None,
                delivery=None,
                usage=logical,
            )
            if state == "closed":
                assert status["logical_tokens"] == logical["tokens"] <= protocol["team_tokens"]
                for key in ["code", "delivery"]:
                    row[key] = endpoints.get(key, {}).get("resolved")
                if group in ("Q-I", "Q-D"):
                    activated = read(ep / "opening-contract.json")["receipt"]["operations"]
                    assert activated == original_ops
                    row["operations_sha256"] = fingerprint(activated)
                    row["opening_size"] = len(seed["graph"]["members"])
                if final and job:
                    events = stream(selected)
                    # Compare executed operations after the serialized metadata repair.
                    events["original_file_equal"] = events.pop("seed_matches")
                    events["activated_operations_match"] = activated == original_ops
                    reviews.append(events)
            if status.get("error"):
                row["error"] = status["error"]
            rows.append(row)
    groups = {}
    for group in protocol["routes"]:
        subset = [r for r in rows if r["group"] == group]
        graded = [r for r in subset if all(type(r[k]) is bool for k in ("code", "delivery"))]
        groups[group] = dict(
            states=Counter(r["state"] for r in subset),
            graded=len(graded),
            code=sum(r["code"] for r in graded),
            delivery=sum(r["delivery"] for r in graded),
            mean_graded_tokens=round(sum(r["usage"]["tokens"] for r in graded) / len(graded))
            if graded
            else None,
        )
    return dict(
        groups=groups,
        paired=paired(rows),
        physical_including_original_stops=usage(all_calls),
        note="Development results incorporating independent recovery. Original attempts kept separately. No selection on score. Shared openings charged once physically.",
        original_stops=origins,
        rows=rows,
        recovery_review=reviews,
    )


if __name__ == "__main__":
    if "--after-batch" in sys.argv:
        while not all((d / "summary.json").exists() for d in (GEN, WORK)):
            time.sleep(60)
    final = all((d / "summary.json").exists() for d in (GEN, WORK))
    result = audit(final)
    print(
        json.dumps(
            {k: result[k] for k in ("groups", "paired", "physical_including_original_stops")},
            indent=2,
        )
    )
    if final and "--after-batch" in sys.argv:
        with (WORK / "paired-audit.json").open("x") as f:
            json.dump(result, f, indent=2)
