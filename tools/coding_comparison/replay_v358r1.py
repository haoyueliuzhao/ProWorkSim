"""Offline schema replay of original requests, plus two actual local runner outputs."""

from types import SimpleNamespace
from collections import Counter
import json
from native_v358 import DATA, read
from proworksim_coding.structured import contracts, ValidationError
from proworksim_coding.evidence import check_result, terminal_blocker


def replay():
    root = DATA / "runs/local-v358a/generation/D"
    rejected = []
    for d in sorted(root.iterdir()):
        files = {read(f)["id"]: f for f in d.glob("calls/OSA/*/response.json")}
        for e in read(d / "timeline.json"):
            if e["event_type"] != "partner_decision" or e["status"] != "invalid":
                continue
            f = files[e["request"]]
            q = read(f.with_name("request.json"))
            state = json.loads(q["messages"][-1]["content"])
            schema = next(
                t["function"]["parameters"]["properties"]
                for t in q["tools"]
                if t["function"]["name"] == "REVISE"
            )
            ids = schema["input_refs"]["items"]
            refs = {
                k: dict(
                    kind=state["current_artifacts"]["published"]
                    .get(k, {})
                    .get("kind", "check" if k.startswith("E") else "issue")
                )
                for k in (ids["enum"] if "enum" in ids else [ids["const"]])
            }
            t = SimpleNamespace(
                package={"B": schema["assignment_id"]["const"][3:]},
                task=dict(requirements=state["original_requirements"]),
                plan=dict(work=state["active_assignments"]),
                messages={},
                events=[],
            )
            cls = contracts(t, refs, state["remaining_budget"])["REVISE"][1]
            original = json.loads(
                read(f)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            )
            try:
                cls.model_validate(original)
            except ValidationError as err:
                field = err.errors()[0]["loc"][0]
                rejected.append(
                    dict(
                        task=d.name,
                        event=e["event_id"],
                        field=field,
                        valid_original=False,
                        corrected_by_model=None,
                    )
                )
            else:
                raise AssertionError(e["request"])
    assert Counter(r["field"] for r in rejected) == dict(verification=5, input_refs=2, objective=1)
    d = root / "sympy__sympy-19495"
    files = sorted(d.glob("calls/A/*/response.json"), key=lambda f: f.stat().st_mtime_ns)
    records = []
    for n in (259, 400):
        event = read(d / "timeline.json")[n - 1]
        request = read(d / "timeline.json")[event["source_event"] - 1]["requests"][-1]
        i = next(i for i, f in enumerate(files) if read(f)["id"] == request)
        call = read(files[i])["choices"][0]["message"]["tool_calls"][0]
        cmd = json.loads(call["function"]["arguments"])["command"]
        msg = next(
            msg
            for f in files[i + 1 :]
            for msg in read(f.with_name("request.json"))["messages"]
            if msg.get("tool_call_id") == call["id"]
        )
        text = "".join(x["text"] for x in msg["content"])
        assert "tests finished: 8 passed, 1 failed" in text
        obs = dict(output=text, exit_code=event["exit_code"])
        entry = dict(runner="sympy")
        r = terminal_blocker(check_result(cmd, obs, "v", "v", entry), cmd, obs, entry)
        records.append(dict(event=n, before=event["status"], after=r["status"], cases=r["tests"]))
    assert [(r["after"], r["cases"]) for r in records] == [
        ("reported_failure", None),
        ("failed", 9),
    ]
    return dict(inference_calls=0, invalid_responses=rejected, public_test_receipts=records)


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
