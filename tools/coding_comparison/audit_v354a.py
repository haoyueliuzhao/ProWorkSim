"""Read archived v354a/b model wires without disclosing reasoning or grading materials."""

import sys
import csv
import json
from collections import Counter
from pathlib import Path
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
LABEL = "local-v354b" if __name__ == "__main__" and sys.argv[1:] == ["b"] else "local-v354a"
WORK = ROOT / "runs" / LABEL
OUT = ROOT / "artifacts" / LABEL


def read(path):
    return json.loads(path.read_bytes())


def digest(x):
    return sha256(
        json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def calls(path):
    by_id = {}
    for p in path.glob("*/calls/*/*/response.json"):
        response = read(p)
        request = read(p.with_name("request.json"))
        snap = read(p.with_name("snapshot.json"))
        assert response["id"] == snap["request"] and response["id"] not in by_id
        assert snap["prompt_hash"] == digest(request["messages"])
        assert snap["schema_hash"] == digest(request.get("tools", []))
        assert request["chat_template_kwargs"]["enable_thinking"]
        stage = p.parents[3].name
        actor = p.parents[1].name
        group = stage if actor == "OSA" else "worker"
        cost = response["usage"]
        assert cost["total_tokens"] == cost["prompt_tokens"] + cost["completion_tokens"]
        choice = response["choices"][0]
        tools = [item["function"]["name"] for item in choice["message"].get("tool_calls") or []]
        by_id[response["id"]] = dict(
            group=group,
            inputs=cost["prompt_tokens"],
            outputs=cost["completion_tokens"],
            tokens=cost["total_tokens"],
            reason=choice["finish_reason"],
            tools=tools,
            raw_calls=[item["function"] for item in choice["message"].get("tool_calls") or []]
            if actor == "OSA"
            else [],
            state_hash=digest(json.loads(request["messages"][1]["content"]))
            if actor == "OSA"
            else None,
            seconds=round(snap["service_roundtrip"], 3),
            schema_hash=snap["schema_hash"],
        )
    return by_id


def analyze():
    plan = read(OUT / "protocol.json")
    rows = []
    with (ROOT / "artifacts/local-v353-review/final-cells.csv").open() as f:
        old = {
            r["task"]: r for r in csv.DictReader(f) if r["group"] == "G00" and r["seed"] == "320"
        }
    sums = {}
    control = None
    errors = []
    for iid, scope in plan["jobs"]:
        path = WORK / "generation" / scope / iid
        if not (path / "result.json").exists():
            errors.append(iid)
            continue
        r = read(path / "result.json")
        if scope == "syntax":
            assert r["tokens"] == sum(
                read(p)["usage"]["total_tokens"] for p in path.glob("calls/OSA/*/response.json")
            )
            control = dict(
                condition=r["control"],
                met=r["joint"],
                tokens=r["tokens"],
                attempts=[
                    dict(
                        status=e["status"],
                        operations=e.get("decision", {}).get("operations"),
                        reason=e.get("reason"),
                        request=e["request"],
                    )
                    for e in r["events"]
                    if e["event_type"] == "assessment"
                ],
            )
            continue
        archive = calls(path)
        for q in archive.values():
            s = sums.setdefault(q["group"], Counter())
            s.update(requests=1, inputs=q["inputs"], outputs=q["outputs"], tokens=q["tokens"])

        def decision(rows, group):
            details = []
            for e in rows:
                v = archive[e["request"]]
                assert v["group"] == group and v["tokens"] == e["tokens"]
                details.append({**e, **v})
            return details

        stages = decision(r["opening_calls"], "start")
        primary = sum(q["tokens"] for q in archive.values() if q["group"] not in ("G01", "G10"))
        assert sum(q["tokens"] for q in stages) == r["opening_tokens"]
        assert primary == r.get("main_tokens", r["opening_tokens"])
        result = dict(
            task=iid,
            scope=scope,
            prior_fallback=old[iid]["fallback"] == "True",
            prior_open_tokens=int(old[iid]["opening_tokens"]),
            fallback=r["fallback"],
            members=r["members"],
            owner=r["graph"]["integrator"],
            effective_graph=r["graph"],
            roles=[x["member"] + "/" + x["role"] for x in r["graph"]["team"]],
            opening_tokens=r["opening_tokens"],
            opening=stages,
            physical_tokens=sum(q["tokens"] for q in archive.values()),
            stop=r.get("stop"),
            actions=r.get("actions"),
        )
        if r.get("review"):
            start = r["review"]
            arms = {"G11": decision(r["online_calls"], "G11")}
            for branch in start["shadows"]:
                group = branch["arm"]
                if branch.get("error"):
                    raise ValueError(branch)
                arms[group] = decision(branch["calls"], group)
                assert sum(q["tokens"] for q in arms[group]) == branch["tokens"]
            assert set(arms) == {"G01", "G10", "G11"}
            assert all(calls[0]["state_hash"] == start["state_hash"] for calls in arms.values())
            events = read(path / "events.json")
            after = events[start["event"] :]
            commit = [e for e in after if e["event_type"] == "graph_commit"]
            activated = [e["status"] for e in after if e["event_type"] == "transition"]
            contexts = [
                dict(actor=e["actor"], version=e["organization_version"], focus=e["focus"])
                for e in after
                if e["event_type"] == "context_presented"
            ]
            result.update(
                review_after=start["actions"],
                state_hash=start["state_hash"],
                arms=arms,
                commits=r["commits"],
                commit_errors=r["commit_errors"],
                transitions=activated,
                subsequent_contexts=contexts,
                activity_presentations=sum(e["event_type"] == "activity_presented" for e in events),
            )
            assert len(commit) == len(r["commits"])
            if commit and commit[0]["order"]:
                result["first_actor_matches"] = bool(
                    contexts and contexts[0]["actor"] == commit[0]["order"][0]
                )
        if r.get("scope") == "prefix":
            events = read(path / "events.json")
            result.update(
                sent=sum(e["event_type"] == "send" for e in events),
                activity_presentations=sum(e["event_type"] == "activity_presented" for e in events),
            )
        rows.append(result)
    return dict(
        planned_openings=sum(role != "syntax" for _, role in plan["jobs"]),
        missing=errors,
        totals=sums,
        cases=rows,
        separate_syntax=control,
    )


if __name__ == "__main__":
    a = analyze()
    print(a["missing"], a["totals"])
    for r in a["cases"]:
        print(
            r["task"],
            r["members"],
            r["fallback"],
            r["opening_tokens"],
            [q["error"] for q in r["opening"] if q["error"]],
            r.get("stop"),
            [(k, [x["tools"] for x in v]) for k, v in r.get("arms", {}).items()],
        )
    if (WORK / "summary.json").exists():
        (OUT / "audit.json").write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n")
