"""Read-only summary. No decision, evidence receipt, tool or signature implies adoption."""

import json
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v337 import ARMS, TASKS, WORK, GEN, ART, read, experiment
from run_local_v335 import digest


def report(runs):
    by_arm = {}
    for a in ["R0", "R1"]:
        rows = [x for x in runs if x["arm"] == a]
        assert len(rows) == len({x["task"] for x in rows}) == 8
        totals = {k: sum(x[k] for x in rows) for k in ["tokens", "calls", "output", "thinking"]}
        totals.update(
            input=totals["tokens"] - totals["output"],
            statuses=dict(Counter(x["status"] for x in rows)),
            corrected=sum(bool(x["correction"]) for x in rows),
            usable_after_correction=sum(
                bool(x["correction"]) and x["status"] in {"CHANGE", "KEEP", "ABSTAIN"} for x in rows
            ),
        )
        by_arm[a] = totals
    return by_arm


def audit(name, root, out):
    runs = read(root / "results.json")
    pairs = []
    for s in read(experiment.PROTOCOL)["sites"]:
        task = s["task"]
        pair = {}
        for a in ["R0", "R1"]:
            folder = root / a / task
            row = read(folder / "decision.json")
            calls = read(folder / "local-calls.json")
            assert row in runs and row["step"] == s["step"]
            refs = []
            for c in calls:
                req = folder / "api" / c["request"]
                wire = read(req / "http_request.raw")
                body = json.loads(wire["messages"][-1]["content"])
                if a == "R0":
                    assert body["independent_evidence"] == {}
                else:
                    assert len(body["independent_evidence"]) == s["evidence"]
                if row.get("basis", "NONE") != "NONE":
                    assert row["basis"] in body["independent_evidence"]
                refs.append(
                    dict(
                        request=digest(req / "http_request.raw"),
                        response=digest(req / "http_response.raw"),
                        finish=read(req / "http_response.raw")["choices"][0]["finish_reason"],
                    )
                )
            assert len(refs) == row["calls"]
            pair[a] = dict(row, raw_hashes=refs)
        comparable = all(v["status"] in {"CHANGE", "KEEP", "ABSTAIN"} for v in pair.values())
        pairs.append(
            dict(
                task=task,
                step=s["step"],
                valid_pair=comparable,
                choice_changed=(pair["R0"]["choice"] != pair["R1"]["choice"])
                if comparable
                else None,
                **pair,
            )
        )
    data = dict(
        version=name,
        totals=report(runs),
        valid_pairs=sum(x["valid_pair"] for x in pairs),
        different_choices=sum(x["choice_changed"] is True for x in pairs),
        pairs=pairs,
    )
    print(
        name,
        data["totals"],
        "valid pairs",
        data["valid_pairs"],
        "different",
        data["different_choices"],
    )
    save(out, data)


def save(path, data):
    if path.exists():
        assert read(path) == data
    else:
        experiment.archive(path, data)


def maybe(p):
    return read(p) if p.exists() else {}


def review():
    items = []
    for t in TASKS:
        pair = {}
        r = read(WORK / "decisions/R1" / t / "decision.json")
        for a in ARMS:
            p = GEN / a / t
            ep = p / "episode"
            status = maybe(p / "generation-status.json")
            endpoints = maybe(p / "endpoints.json")
            if status.get("status") == "closed" and not endpoints:
                raise RuntimeError("Missing score for " + str(p))
            code, delivery = (endpoints.get(k) or {} for k in ("code", "delivery"))
            log = ep / "follow-through.jsonl"
            actions = [json.loads(s) for s in log.read_text().splitlines()] if log.exists() else []
            tests = Counter()
            events = ep / "event-links.jsonl"
            activity = (
                Counter(json.loads(v)["kind"] for v in events.read_text().splitlines())
                if events.exists()
                else Counter()
            )
            for x in maybe(ep / "boundary.json").get("outcomes", []):
                result = (x.get("response") or {}).get("result") or {}
                v = result.get("versioned_test")
                if (
                    v
                    and v.get("tree_hash") == code.get("tree")
                    and v.get("source_reference") == code.get("source_reference")
                ):
                    tests[v.get("execution_status")] += 1
            pair[a] = dict(
                status=status.get("status", "not_started"),
                error=status.get("error"),
                termination=status.get("termination"),
                tokens={
                    k: status.get(k)
                    for k in ("inherited_tokens", "decision_tokens", "new_tokens", "logical_tokens")
                },
                activation=maybe(ep / "activation.json").get("status"),
                actor_actions=Counter(x["actor"] for x in actions),
                first_actions=actions[:5],
                events=activity,
                final_candidate_checks=tests,
                tree=code.get("tree"),
                code=code.get("resolved"),
                delivery=delivery.get("resolved"),
                delivery_status=delivery.get("status"),
                score=code.get("receipt"),
                reflection={key: dict(judgment=None, evidence=[]) for key in experiment.ROLES},
            )
        x, y = pair.values()
        items.append(
            dict(
                task=t,
                decision=r["status"],
                target=r.get("producer"),
                product=r.get("expected_product"),
                different_candidate=(x["tree"] != y["tree"]) if x["tree"] and y["tree"] else None,
                **pair,
            )
        )
    save(ART / "continuations.json", items)


if __name__ == "__main__":
    audit("v336", experiment.WORK, experiment.ART / "decisions.json")
    if (WORK / "decisions/results.json").exists():
        audit("v336.1", WORK / "decisions", ART / "decisions.json")
    if (WORK / "summary.json").exists():
        review()
