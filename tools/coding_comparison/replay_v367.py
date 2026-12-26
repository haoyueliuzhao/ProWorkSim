"""Replay the original 14007 trace as observations, without reusing any model answers online."""

import json
from native_v366 import r
from proworksim_coding import stage_prompt, pool, evidence
from proworksim_coding.temporal import Timeline


def main():
    root = r.DATA / "runs/local-v366/generation/D1/django__django-14007"
    ev = r.read(root / "timeline.json")
    base = ev[4]["project_version"]
    t = Timeline(dict(base_tree=base, targeted=True, pool="D", requirements={}, sfd="pool"))
    t.package = {"A": "P1"}
    t.parked = {}
    t.current = {"A": base}
    offered = set()
    signals = []
    implement = []
    paths = {r.read(p)["id"]: p for p in (root / "calls/A").glob("*/response.json")}
    for e in ev:
        if e["event_type"] == "presented" and e["target"] in t.messages:
            t.messages[e["target"]]["seen"] = e["event_id"]
        if e["event_type"] == "send":
            t.messages[e["finding"]] = dict(
                patch=e["has_patch"],
                author=e["actor"],
                recipient=e["target"],
                tree=e["project_version"],
                claim=e["claim"],
            )
        if e["event_type"] != "action" or e["actor"] != "A":
            continue
        n = e["event_id"]
        response = paths[e["requests"][-1]]
        state = json.loads(
            r.read(response.with_name("request.json"))["messages"][-1]["content"].split("\n", 3)[2]
        )
        t.events = ev[: n - 1]
        if n == 986:
            assert not state["owner_progress"]["changed"]
        if n == 913:
            cmd = json.loads(
                r.read(response)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            )["command"]
            nxt = next(x for x in ev[n:] if x["event_type"] == "action" and x["actor"] == "A")
            wire = r.read(paths[nxt["requests"][-1]].with_name("request.json"))
            obs = [m["content"] for m in wire["messages"] if m["role"] == "tool"][-1]
            text = obs if isinstance(obs, str) else "".join(part.get("text", "") for part in obs)
            item = dict(output=text, exit_code=e["exit_codes"][0])
            entry = dict(runner="django", command="python tests/runtests.py")
            receipt = evidence.terminal_blocker(
                evidence.check_result(cmd, item, base, base, entry), cmd, item, entry
            )
            assert (
                receipt["status"] == "runner_error"
                and receipt["load_failure"]["module"] == "tests"
                and not receipt.get("tests")
            )
        stage_prompt.project(t, "A", state, pool.OWNER, False, pool.INDEPENDENT)
        if state["work_phase"] == "implement":
            implement.append(n)
        t.events = ev[:n]
        t.last_action["A"] = n
        for key, s in pool.triggers(t, 5_000_000).items():
            if s["kind"] == "no_new_product" and s["member"] == "A" and key not in offered:
                signals.append(s)
                offered.add(key)
    assert [s["level"] for s in signals] == [1, 2, 3]
    assert implement and implement[0] < 400
    result = dict(
        model_calls=0,
        source="v366 D1 14007 recorded prefix replay. Intervention opportunities only, no policy or outcome inference.",
        owner_alerts=signals,
        first_implementation_event=implement[0],
        implementation_opportunities=len(implement),
        piped_test=dict(
            event=913,
            status=receipt["status"],
            error=receipt["load_failure"],
            exit_code=item["exit_code"],
        ),
    )
    print(result)
    r.write(r.CODE / "artifacts/local-v367/replay.json", result)


if __name__ == "__main__":
    main()
