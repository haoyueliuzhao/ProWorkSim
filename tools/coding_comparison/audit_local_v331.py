"""Read both dynamic panels without querying a model, scorer or running actor."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_teams_v330r2 as original

ROOT = original.ROOT
ART = ROOT / "artifacts/local-v331"
WORK = ROOT / "runs/local-v331"
ARM = "Q-D"


def get(path, default=None):
    try:
        return original.read(path)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def inspect_window(ep, calls):
    counts = Counter()
    evidence = []
    lookup = {c["request"]: c for c in calls}
    for path in sorted((ep / "decisions").glob("*/decision.json")):
        decision = get(path)
        if not decision:
            continue
        counts[decision["status"]] += 1
        ops = decision.get("completed", [])
        counts["joins"] += sum(o["operation"] == "JOIN" for o in ops)
        counts["fourth_turns"] += sum(
            o["operation"] == "TURN" and o["member"] == "member_004" for o in ops
        )
    for key, c in lookup.items():
        if c["role"] != "osa":
            continue
        req = original.read(ep / "osa-api" / key / "http_request.raw")
        body = json.loads(req["messages"][-1]["content"])
        repair = body.get("repair") or {}
        counts["osa_calls"] += 1
        counts["length_only"] += int(c["finish_reason"] == "length" and c["reasoning_only"])
        counts["osa_tokens"] += c["total_tokens"]
        if req["max_tokens"] == 8192:
            counts["extended"] += 1
            counts["extended_tools"] += int(c["finish_reason"] == "tool_calls")
            counts["extended_truncated"] += int(c["finish_reason"] == "length")
        if repair:
            continue
        choices = body.get("choices", {})
        counts["first_requests"] += 1
        available = [op for choice in choices.values() for op in choice["operations"]]
        join = any(o["operation"] == "JOIN" for o in available)
        turn = any(o["operation"] == "TURN" and o["member"] == "member_004" for o in available)
        counts["join_windows"] += join
        counts["fourth_windows"] += turn
        counts["access_tables"] += bool(body.get("access_table"))
        if join or turn:
            evidence.append(dict(request=key, join=join, fourth_turn=turn))
    return counts, evidence


def measure(iid, plan, old):
    base = WORK / "generation" / ARM / iid
    ep = base / "episode"
    calls = get(base / "local-calls.json", [])
    status = get(base / "generation-status.json", {})
    end = get(base / "endpoints.json", {})
    opening = get(base / "opening.json")
    state = status.get("status", "active" if base.exists() else "waiting")
    if opening:
        assert opening == original.read(original.GEN / ARM / iid / "opening.json")
    counts, examples = inspect_window(ep, calls)
    counts["calls"] = len(calls)
    counts["worker_calls"] = sum(c["role"] == "worker" for c in calls)
    counts["physical_tokens"] = sum(c["total_tokens"] for c in calls)
    counts["inherited"] = plan["inherited"][iid]["tokens"] if opening else 0
    counts["team_tokens"] = counts["physical_tokens"] + counts["inherited"]
    assert all(
        c["thinking"]
        and c["model"] == plan["models"]["Q"]["repo"]
        and c["revision"] == plan["models"]["Q"]["revision"]
        for c in calls
    )
    if state == "closed":
        assert counts["team_tokens"] == status["logical_tokens"] <= plan["team_tokens"]
        assert (
            original.read(ep / "opening-contract.json")["receipt"]["operations"]
            == original.read(original.GEN / ARM / iid / "episode/opening-contract.json")["receipt"][
                "operations"
            ]
        )
    row = dict(
        task=iid,
        state=state,
        termination=status.get("termination"),
        error=status.get("error"),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
        before=dict(code=old["code"], delivery=old["delivery"], team_tokens=old["logical_tokens"]),
        counts=counts,
        menu_examples=examples,
    )
    if end and state == "closed":
        digest = sha256(original.read(base / "prediction.json")["model_patch"].encode()).hexdigest()
        assert digest == end["code"]["patch"]
        row["patch"] = digest
        row["tests"] = original.summary(WORK / "scores" / ARM / iid, iid)
        events = [
            x
            for x in original.read(ep / "boundary.json")["outcomes"]
            if x["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
        ]
        actions = original.tools(
            ep, "D", iid, events, [c for c in calls if c["role"] == "worker"], end["code"]["tree"]
        )
        osa = original.check_osa(ep, events, [c for c in calls if c["role"] == "osa"])
        row.update(actions=actions, osa=osa)
        for name in [
            "owner_intervals",
            "owner_return",
            "owner_no_turn",
            "same_INTEGRATE",
            "only_schedule",
            "repaired_attempts",
            "repair_successes",
        ]:
            counts[name] = osa["counts"][name]
        counts.update(actions["counts"])
        counts["submitted"] = status["termination"] == "terminal_DELIVERED"
        counts["scored"] = type(row["code"]) is bool
        counts["code"] = row["code"] is True
        counts["delivery"] = row["delivery"] is True
    return row


def main():
    plan = get(ART / "protocol.json") or original.read(ART / "preregistration.json")
    old = {
        r["task"]: r
        for r in original.read(original.ART / "system-osa-audit.json")["rows"]
        if r["group"] == "D"
    }
    rows = [measure(t, plan, old[t]) for t in plan["pilot"]]
    aggregate = Counter()
    for x in rows:
        c = x["counts"]
        aggregate.update(c)
        print(
            x["task"],
            x["state"],
            c["calls"],
            c["team_tokens"],
            c["CHANGE"],
            c["INVALID"],
            x["code"],
            x["delivery"],
            str(x["error"] or "")[:100],
        )
    result = dict(states=Counter(r["state"] for r in rows), totals=aggregate, rows=rows)
    print(json.dumps(aggregate))
    if "--save" in sys.argv:
        assert all(x["state"] == "closed" and x.get("patch") for x in rows)
        (ART / "paired-mechanism.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    main()
