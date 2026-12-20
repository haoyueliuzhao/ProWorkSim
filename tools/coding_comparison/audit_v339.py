"""Read v339 in flight or at closure. Do not infer semantic adoption from delivery."""

from collections import Counter
import argparse
from hashlib import sha256
import json
from report_native_trial import ROOT, read, lines

HOME = ROOT / "runs/local-v339"


def audit(task, arm, state, detail, home=HOME):
    base = home / "generation" / arm / task
    end = read(base / "terminal.json")
    score_dir = home / "scores" / arm / task
    score = read(score_dir / "score.json")
    corrected = False
    if (
        home == HOME
        and (arm, task) == ("K", "sphinx-doc__sphinx-9602")
        and end
        and score
        and score["resolved"] is None
    ):
        new = (
            ROOT
            / "runs/coding-baselines-25-20261130/scores/local-v339-k-byte-recovery"
            / arm
            / task
        )
        receipt = read(new / "score.json")
        if receipt and type(receipt["resolved"]) is bool:
            (patch,) = new.rglob("patch.diff")
            if sha256(patch.read_bytes()).hexdigest() != end["digest"]:
                raise ValueError("changed candidate")
            score_dir, score, corrected = new, receipt, True
    status = state.get("event", "waiting")
    if state.get("rc"):
        status = "error"
    if score:
        status = "graded" if type(score["resolved"]) is bool else "score_unknown"
    records = list(lines(base / "events.jsonl"))
    decisions = [e for e in records if e["kind"] == "organization"]
    dispatch = {(e.get("cycle"), e["member"]): e for e in records if e["kind"] == "dispatch"}
    steps = [e for e in records if e["kind"] == "step"]
    shared = [e for e in records if e["kind"] == "share"]
    step_by_response = {rid: e for e in steps for rid in e["responses"]}
    detected = {k: v for e in steps for k, v in e.get("visible", {}).items()}
    plans = {
        e["version"]: e.get("active_plan", e.get("plan"))
        for e in records
        if e["kind"] in ("start", "organization", "availability")
    }
    checked = 0
    usage = Counter()
    calls = Counter()
    spent = Counter()
    mismatches = []
    for f in base.glob("calls/*/*/response.json"):
        raw = read(f)
        if not raw:
            continue
        member = f.parents[1].name
        usage.update(
            {k: raw["usage"][k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
        )
        calls[member] += 1
        spent[member] += raw["usage"]["total_tokens"]
        if arm == "S" or raw["id"] not in step_by_response:
            continue
        req = read(f.with_name("request.json"))
        if not req.get("tools"):
            continue
        step = step_by_response[raw["id"]]
        turn = dispatch[step["cycle"], member]
        tools = {t["function"]["name"]: t["function"]["parameters"] for t in req["tools"]}
        checked += 1
        msg = req["messages"][-1].get("content")
        try:
            graph = json.loads(msg.splitlines()[2])
            assert graph["you"] == member and graph["organization_version"] == turn["version"]
            plan = plans[turn["version"]]
            members = {p["member"]: p for p in plan["team"]}
            assert graph["integrator"] == plan["integrator"] and graph["package"] == members[member]
            assert (
                graph["active_members"] == sorted(members) and graph["assignments"] == plan["team"]
            )
            direct = set(members[member]["contacts"]) | {plan["integrator"]}
            direct.discard(member)
            assert graph["direct"] == sorted(direct)
            assert graph["requestable"] == (
                sorted(set(members) - direct - {member}) if arm == "O" else []
            )
            assert (
                sum(
                    "CURRENT ORGANIZATION" in str(m.get("content", ""))
                    for m in req["messages"]
                    if m["role"] == "user"
                )
                == 1
            )
            for name, key in (("share", "direct"), ("request_channel", "requestable")):
                actual = tools[name]["properties"]["recipient"]["enum"] if name in tools else []
                assert actual == turn[key] == graph[key]
                assert bool(actual) == (name in tools)
                if actual:
                    assert ("recipient" in tools[name]["required"]) == (
                        len(actual) > 1 or name == "request_channel"
                    )
        except (ValueError, KeyError, AttributeError, AssertionError, IndexError, TypeError):
            mismatches.append(raw["id"])
    inherited = next((e["used"] for e in records if e["kind"] == "start"), 0)
    if end and end["tokens"] != usage["total_tokens"] + inherited:
        raise ValueError("Missing usage for " + task + arm)
    changes = [e for e in decisions if not e["opening"] and e["result"]["status"] == "change"]
    out = dict(
        task=task,
        arm=arm,
        status=status,
        usage=usage,
        inherited_charged_in_main=inherited,
        calls=calls,
        spent=spent,
        steps=len(steps),
        initial=decisions[0]["active_plan"]
        if decisions
        else (records[0]["plan"] if records else None),
        opening_status=decisions[0]["result"]["status"] if decisions else None,
        mid=Counter(e["result"]["status"] for e in decisions if not e["opening"]),
        revisions=sum(len(e["result"]["attempts"]) > 1 for e in decisions),
        dimensions=Counter(d for e in changes for d in e["dimensions"]),
        independent=Counter(e["status"] for e in records if e["kind"] == "independent"),
        channel_requests=sum(len(e.get("channel_requests", [])) for e in steps),
        attempts=sum(e.get("share_attempts", 0) for e in steps),
        sent=sum(e["mode"] == "explicit" for e in shared),
        presented=sum(e["mode"] == "explicit" and e["id"] in detected for e in shared),
        checked_requests=checked,
        inconsistent_requests=mismatches,
        score_reason=score and score.get("reason"),
        transport_rescore=corrected,
        termination=end and end["termination"],
        resolved=score and score["resolved"],
        correct_delivery=end["finished"] and score["resolved"]
        if end and status == "graded"
        else None,
    )
    if detail:
        findings = read(base / "shared.json") or {}
        out["review"] = [
            dict(
                id=e["id"],
                producer=e["author"],
                recipient=e["recipient"],
                version=e["version"],
                origin=e["tree"],
                mode=e["mode"],
                first_input=detected.get(e["id"]),
                report=findings.get(e["id"]),
                reviewed_novelty=None,
                verified_adoption=None,
                retained_in_candidate=None,
            )
            for e in shared
        ]
        out["decisions"] = decisions
        out["tests"] = {}
        for report in score_dir.rglob("report.json"):
            evidence = (read(report) or {}).get(task, {}).get("tests_status", {})
            for k in ("FAIL_TO_PASS", "PASS_TO_PASS"):
                if k in evidence:
                    out["tests"][k] = dict(
                        passed=len(evidence[k]["success"]), failed=evidence[k]["failure"]
                    )
        out["timeline"] = [
            dict(
                cycle=e.get("cycle"),
                version=e["version"],
                member=e["member"],
                used=e["used"],
                changed=e["before"] != e["after"],
                tree=e["after"],
                actions=e["actions"],
                responses=e["responses"],
                presented=e.get("visible", {}),
            )
            for e in steps
        ]
    return out


def summary(rows):
    correct = sum(x["correct_delivery"] is True for x in rows)
    tokens = sum(x["usage"]["total_tokens"] for x in rows)
    return dict(
        tasks=len(rows),
        states=Counter(x["status"] for x in rows),
        code=sum(x["resolved"] is True for x in rows),
        finished=sum(x["termination"] == "finished" for x in rows),
        correct=correct,
        used=tokens,
        tokens_per_correct=tokens / correct
        if correct and all(x["status"] == "graded" for x in rows)
        else None,
        checked_requests=sum(r["checked_requests"] for r in rows),
        routing_mismatches=sum(len(x["inconsistent_requests"]) for x in rows),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    plan = read(ROOT / "artifacts/local-v339/protocol.json")
    stage = {(r["task"], r["arm"]): r for r in lines(HOME / "progress.jsonl") if "task" in r}
    rows = [audit(t, a, stage.get((t, a), {}), args.detail) for t, a in plan["jobs"]]
    extra = ROOT / "runs/local-v339r1"
    admitted = read(extra / "admitted.json")
    supplement = {(x["task"], x["arm"]): x for x in lines(extra / "progress.jsonl") if "task" in x}
    print(
        json.dumps(
            dict(
                main={a: summary([r for r in rows if r["arm"] == a]) for a in plan["main"]},
                diagnostic={
                    a: summary(
                        [r for r in rows if r["arm"] == a and r["task"] in plan["diagnostics"]]
                    )
                    for a in ("K", "K0")
                },
                branches=rows,
                supplemental_status="admitted" if admitted is not None else "pending",
                supplemental_only=[
                    audit(t, "O", supplement.get((t, "O"), {}), args.detail, extra)
                    for t in (admitted or {})
                ],
            ),
            indent=2,
        )
    )
