"""Join v386 blinded votes, scores, work returns, issued prompts and versioned receipts offline."""

from collections import Counter, defaultdict
import json
import hashlib
from review_v385 import compare, accept
from readout_v386 import inspect
from native_v386 import LOCK, read, r, BASE
from native_v385 import fixed

CACHE = r.CODE / "runs/v386"


def writer():
    a, b = [read(CACHE / f"writer-vote-{role}.json") for role in "ab"]
    packets = read(CACHE / "blind-writer.json")
    votes, disputes = compare(packets, a, b)
    ties = read(CACHE / "writer-resolution.json")
    assert ties.keys() == disputes.keys()
    votes.update({i: accept(t) for i, t in ties.items()})
    paired = defaultdict(dict)
    groups = {}
    for tag, item in read(CACHE / "writer-map.json").items():
        arm = item["arm"]
        group = groups.setdefault(
            arm,
            dict(
                n=0, tokens=0, passed=0, triggers=Counter(), status=Counter(), operations=Counter()
            ),
        )
        assert (tag in votes) == (item["status"] == "eligible")
        accepted = votes.get(tag, False)
        group["n"] += 1
        group["tokens"] += item["tokens"]
        group["status"][item["status"]] += 1
        group["passed"] += accepted
        if accepted:
            group["triggers"][packets[tag]["card"]["trigger"]] += 1
            group["operations"][packets[tag]["card"]["operation"]] += 1
        paired[item["key"]][arm] = dict(
            id=tag,
            status=item["status"],
            passed=accepted,
            votes=[a.get(tag), b.get(tag)],
            decision=ties.get(tag),
        )
    assert len(paired) == 21 and all(set(x) == {"original", "feedback"} for x in paired.values())
    for row in groups.values():
        row["eligible_for_review"] = row["passed"] >= 12 and len(row["triggers"]) >= 4
    return dict(groups=groups, paired=paired, disputes=len(ties), activated=[])


def getstate(req, actor):
    if actor == "OSA":
        return json.loads(req["messages"][1]["content"])
    for m in reversed(req["messages"]):
        if m["role"] != "user":
            continue
        text = m["content"]
        if not isinstance(text, str):
            text = "\n".join(v.get("text", "") for v in text)
        if text.startswith("CURRENT ORGANIZATION\n"):
            return json.loads(text.splitlines()[2])
    return {}


def readout(d, s, key, g):
    events = read(d / "timeline.json")

    def tag(name):
        return [x for x in events if x["event_type"] == name]

    terminal = d / "terminal.json"
    term = read(terminal) if terminal.exists() else None
    score = read(s / "score.json") if (s / "score.json").exists() else None
    lineage = CACHE / "lineage" / (key + ".json")
    if score and not lineage.exists():
        r.write(lineage, inspect(d, g, s / "score.json"))
    stats = read(lineage) if score else {}
    tokens = Counter()
    states = defaultdict(list)
    misc = Counter()
    for p in sorted(d.glob("calls/*/*/response.json")):
        actor = p.parent.parent.name
        response = read(p)
        tokens[actor] += response["usage"]["total_tokens"]
        if actor not in ("A", "OSA"):
            continue
        q = read(p.with_name("request.json"))
        if not q.get("tools"):
            continue
        ctx = getstate(q, actor)
        v = ctx.get("execution_evidence")
        if not v:
            misc["missing_view"] += 1
            continue
        states[actor].append(
            (v["revision"], v, response["id"], [t["function"]["name"] for t in q["tools"]])
        )
    for v in states.values():
        v.sort(key=lambda x: x[0])
    assert sum(tokens.values()) == (term or read(d / "interruption.json"))["tokens"]
    if score:
        assert (
            hashlib.sha256(read(d / "prediction.json")["model_patch"].encode()).hexdigest()
            == score["patch_sha256"]
        )
    verdict = bool(score["resolved"] and stats["submitted"]) if score else None
    work = tag("assignment_result")
    assignments = stats.get("assignments", {})
    reports = [z for item in assignments.values() for z in item["reports"]]
    actions = tag("action")
    runs = tag("test_run")
    attempts = tag("partner_decision")
    windows = tag("decision_window")
    failures = []
    for x in runs:
        if x["actor"] != "A" or x["status"] != "FAILED":
            continue
        row = dict(
            run=x["event_id"],
            tree=x["project_version"],
            target=x["failures"],
            final_tree=term and term["tree"] == x["project_version"],
        )
        for actor in ("A", "OSA"):
            subsequent = [z for z in states[actor] if z[0] >= x["event_id"]]
            current = [z for z in subsequent if z[1]["tree"] == x["project_version"]]
            direct = [
                z
                for z in current
                if any(m["run"] == x["event_id"] and m["state"] == "FAILED" for m in z[1]["recent"])
            ]
            row[actor] = dict(
                subsequent=len(subsequent),
                current=len(current),
                direct=bool(direct),
                editable=bool(direct and "file_editor" in direct[0][3]),
            )
            if actor == "OSA" and direct:
                decision = next(m for m in attempts if m["request"] == direct[0][2])
                row[actor].update(
                    event=decision["event_id"],
                    operation=decision.get("operation"),
                    status=decision["status"],
                )
        row["later_edit"] = next(
            (
                a["event_id"]
                for a in tag("artifact_checkpoint")
                if a["actor"] == "A"
                and a["status"] == "created"
                and a["event_id"] > x["event_id"]
                and a["project_version"] != x["project_version"]
            ),
            None,
        )
        failures.append(row)
    applied = [y for y in reports if y["applied"]]
    z = dict(
        tokens=dict(tokens),
        calls=len(list(d.glob("calls/*/*/response.json"))),
        code=score["resolved"] if score else None,
        correct=verdict,
        submitted=stats.get("submitted"),
        termination=term["termination"] if term else "interrupted",
        seconds=read(d / "arm.json")["seconds"] if term else None,
        score={k: score[k] for k in ("parsed", "fail_to_pass", "pass_to_pass")} if score else None,
        jobs=len(tag("pool_work")),
        returns=Counter(x["status"] for x in work),
        reasons=Counter(x["reason"] for x in work),
        returned_by_budget=Counter(
            x["status"] for x in work if x["reason"] == "investigation_budget"
        ),
        messages=len(reports),
        shown=sum(bool(y["presented"]) for y in reports),
        applied=len(applied),
        applied_final=sum(y["sender_tree"] == term["tree"] for y in applied),
        conflicts=Counter(
            x.get("reason")
            for x in tag("artifact_checkpoint")
            if x["actor"] == "A" and x["status"] == "conflict"
        ),
        operations=Counter(
            (x["operation"] if x["status"] == "accepted" else "rejected") for x in attempts
        ),
        windows=len(windows),
        shown_windows=sum(bool(x["experience_ids"]) for x in windows),
        advice=Counter(i for x in windows for i in x["experience_ids"]),
        command_count=len(tag("command_run")),
        terminal_tools=sum(a["tools"].count("terminal") for a in actions),
        receipts=Counter(x["status"] for x in runs),
        frameworks=Counter(x["framework"] for x in runs),
        unknown_by_framework=Counter(x["framework"] for x in runs if x["status"] == "UNKNOWN"),
        hook=Counter(x["status"] for x in runs if x["adapter"] == "pytest_hook"),
        health=Counter(x["status"] for x in tag("candidate_health")),
        observed={a: len(v) for a, v in states.items()},
        view_errors=stats.get("mismatches"),
        missing_view=misc["missing_view"],
        owner_failures=failures,
        actionable_final=[
            x["event_id"]
            for x in runs
            if term
            and x["actor"] == "A"
            and x["status"] in ("FAILED", "PASSED")
            and x["project_version"] == term["tree"]
        ],
        final_owner_pass=any(
            x["actor"] == "A"
            and x["status"] == "PASSED"
            and term
            and x["project_version"] == term["tree"]
            for x in runs
        ),
        closing_only=bool(states["A"] and set(states["A"][-1][-1]) == {"finish", "decline"}),
    )
    return z


if __name__ == "__main__":
    cfg = read(LOCK)
    fixed(BASE / "writer-review.json", writer())
    result = {}
    for stage, seq in cfg["blocks"].items():
        run = r.DATA / f"runs/local-v386{stage}1"
        for iid, a in seq:
            key = cfg["pro"][iid]["code"] + "-" + a
            result[key] = readout(
                run / "generation" / a / iid, run / "scores" / a / iid, key, a.split("-")[0]
            )
    fixed(BASE / "results.json", result)
