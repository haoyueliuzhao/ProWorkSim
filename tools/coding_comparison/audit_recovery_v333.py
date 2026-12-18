"""Compare the eight task identities once, keeping both sets of inference receipts."""

from collections import Counter
from datetime import datetime, timezone
import json
import sys
import time
from unittest.mock import patch

import audit_local_v333 as primary
from run_local_v333r2 import ART, BASE, GEN, WORK, eligible, read


def navigation(task):
    path = GEN / "Q-D" / task / "episode/runtime/experience.jsonl"
    if not path.exists():
        return []
    requests = set()
    receipts = []
    with path.open() as f:
        for line in f:
            if not line.endswith("\n"):
                break
            event = json.loads(line)
            body = event["payload"]
            if event["kind"] == "model_response":
                for choice in body["response"]["choices"]:
                    for call in choice["message"].get("tool_calls") or []:
                        if call["function"]["name"] == "locate_work":
                            requests.add((body["call_id"], call["id"]))
            if (
                event["kind"] != "model_tool_result"
                or (body["call_id"], body["model_tool_call_id"]) not in requests
            ):
                continue
            result = body.get("world_response") or {}
            receipts.append(
                dict(
                    sequence=event["sequence"],
                    member=event["worker_id"],
                    ok=result.get("ok"),
                    call_id=body["call_id"],
                    rejection=((result.get("error") or {}).get("rejection") or {}).get("code"),
                )
            )
    return receipts


def audit():
    protocol = read(BASE)
    rows = []
    selected = []
    for original in primary.audit()["rows"]:
        task = original["task"]
        entry = primary.load(WORK / "admitted" / (task + ".json"))
        row = dict(task=task, original=original, selected="original")
        if entry:
            if entry["original"] != eligible(task) or original["state"] != "technical_unknown":
                raise ValueError("Not eligible for replacement: " + task)
            with patch.object(primary, "GEN", GEN):
                new = primary.inspect(task, protocol)
            row.update(selected="recovery", recovery=new, navigation=navigation(task))
        rows.append(row)
        selected.append(row[row["selected"]])
    graded = [r for r in selected if all(type(r.get(k)) is bool for k in ("code", "delivery"))]
    totals = {
        key: sum(r.get(key, {}).get("physical_tokens", 0) for r in rows)
        for key in ("original", "recovery")
    }
    return dict(
        observed_utc=datetime.now(timezone.utc).isoformat(),
        selection="Use only admitted recoveries of the missing work field. Never choose by grade. Excludes probes and reused openings from new inference.",
        original_states=Counter(r["original"]["state"] for r in rows),
        admitted=sum("recovery" in r for r in rows),
        recovered_with_calls=sum(bool(r.get("recovery", {}).get("calls")) for r in rows),
        recovered_with_navigation=sum(
            any(e["ok"] is True for e in r.get("navigation", [])) for r in rows
        ),
        selected_states=Counter(r["state"] for r in selected),
        inference_tokens=totals,
        combined_inference_tokens=sum(totals.values()),
        graded=len(graded),
        ungraded=len(rows) - len(graded),
        code_pass=sum(r["code"] for r in graded),
        correct_delivery=sum(r["delivery"] for r in graded),
        closed_actions=sum((Counter(r.get("counts", {})) for r in selected), Counter()),
        rows=rows,
    )


def ready():
    return all(
        primary.load(p) is not None for p in (WORK / "summary.json", primary.GEN / "summary.json")
    )


if __name__ == "__main__":
    if "--wait" in sys.argv:
        while not ready():
            time.sleep(60)
    result = audit()
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}))
    for r in result["rows"]:
        current = r[r["selected"]]
        print(
            r["task"],
            r["selected"],
            current["state"],
            current.get("calls"),
            len(r.get("navigation", [])),
            current.get("code"),
            current.get("delivery"),
        )
    if "--save" in sys.argv:
        if not ready():
            raise SystemExit("Final summaries unavailable")
        target = WORK / "paired-v331.json"
        target.with_suffix(".tmp").write_text(json.dumps(result, indent=2) + "\n")
        target.with_suffix(".tmp").replace(target)
    if "--snapshot" in sys.argv:
        if not result["recovered_with_navigation"]:
            raise SystemExit("Awaiting a successful model-selected locate_work")
        with (ART / "online-check.json").open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
