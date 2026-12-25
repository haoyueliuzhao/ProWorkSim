"""Audit pre-decision inputs from archived public receipts. Does not resample workers or OSA."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

from proworksim_coding import work_product, incident_response, evidence, structured


def archived_runs(path, events):
    calls = {}
    for f in sorted((path / "calls/B").glob("*/response.json")):
        ans = json.loads(f.read_bytes())
        for c in ans["choices"][0]["message"].get("tool_calls") or ():
            if c["function"]["name"] == "public_test":
                calls[c["id"]] = ans["id"]
    results = {}
    for f in sorted((path / "calls/B").glob("*/request.json")):
        for m in json.loads(f.read_bytes())["messages"]:
            rid = calls.get(m.get("tool_call_id"))
            if m["role"] != "tool" or not rid or rid in results:
                continue
            payload = json.loads(m["content"][0]["text"])
            if payload.get("runs"):
                results[rid] = payload
    out = {}
    for e in events:
        if e["event_type"] == "action" and e["actor"] == "B":
            last = e
        if e["event_type"] != "artifact_review" or e["actor"] != "B":
            continue
        data = results[last["requests"][0]]
        detail = e["result"]
        assert data["target"] == detail["target"] and data["checkout"] == detail["tree"]
        receipt = dict(
            target=data["target"],
            mode="compare",
            runs=[
                dict(tree=v["tree"], output=v["tail"], exit_code=v["exit_code"])
                for v in data["runs"]
            ],
        )
        if data.get("same_added_test"):
            receipt.update(probe_blob=data["same_added_test"], probe_tree=data["test_source"])
        entry = dict(runner="sympy", command="cd /testbed && " + evidence.PYTHON + " bin/test")
        new = evidence.structured_check(receipt, entry, detail["tree"], detail["tree"])
        assert new["invocation"] == detail["invocation"]
        out[e["event_id"]] = dict(
            source_action=last["event_id"],
            counted=evidence.check_feedback(new)["counted"],
            failures=incident_response.load_incidents(dict(artifact_reviews=[new])),
        )
    return out


def replay(path):
    events = json.loads((path / "timeline.json").read_bytes())
    setup = archived_runs(path, events)
    assert [i for i, x in setup.items() if x["failures"]] == [594, 629, 668]
    for x in setup.values():
        assert not x["counted"]
        for f in x["failures"]:
            assert f["module"] == "pytest" and set(f["versions"]) == {"baseline", "checked"}
    base = events[0]["project_version"] or next(
        e["project_version"] for e in events if e["actor"] == "A" and e["project_version"]
    )
    archived_request = next((path / "calls/OSA").glob("*/request.json"))
    issue = json.loads(json.loads(archived_request.read_bytes())["messages"][1]["content"])[
        "original_issue"
    ]
    t = SimpleNamespace(
        current={"A": base},
        task={"base_tree": base, "product_review": True, "issue": issue},
        events=[],
    )
    flagged = []
    refs = {}
    for e in events:
        if e["event_type"] == "produced" and e["actor"] == "A":
            t.current["A"] = e["project_version"]
        if e["event_type"] == "send" and e["actor"] == "A":
            refs[e["finding"]] = dict(
                kind="candidate" if e["has_patch"] else "report",
                tree=e["project_version"],
                source=e["event_id"],
            )
        if e["event_id"] == 279:
            request = next(
                json.loads(f.read_bytes())
                for f in (path / "calls/OSA").glob("*/response.json")
                if json.loads(f.read_bytes())["id"] == e["request"]
            )
            ids = json.loads(
                request["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            )["input_refs"]
            binding = {}
            structured.bind(t, binding, ids, dict(refs, issue={"kind": "issue"}))
            assert binding["candidate"] == "F3" and "F2" in binding["inputs"]
        if (
            e["event_type"] == "partner_decision"
            and e["status"] == "accepted"
            and e["operation"] == "REVISE"
        ):
            try:
                work_product.guard(t, e["arguments"])
            except work_product.RepeatedWork as exc:
                flagged.append(dict(event=e["event_id"], reason=str(exc)))
        t.events.append(e)
    assert [x["event"] for x in flagged] == [153, 670, 690], flagged
    return dict(
        model_calls=0,
        scope="Each historical prefix separately. No change to original outcomes.",
        public_reviews=setup,
        aliases_279=binding["inputs"],
        would_request_reconsideration=flagged,
    )


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1]) / "generation/D/sympy__sympy-21612"), indent=2))
