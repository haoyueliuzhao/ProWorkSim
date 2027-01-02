"""Replay recorded PTY observations only; never invent missing statuses or plugin output."""

from native_v385 import PLAN, ART, read, r
from proworksim_coding.run_evidence import adapt
from collections import Counter
from hashlib import sha256
import json

OUT = ART.parent / "local-v386"


def evidence(folder):
    events = read(folder / "timeline.json")
    tests = [e for e in events if e["event_type"] == "terminal_test"]
    if not tests:
        return []
    reqs = {read(f)["id"]: f for f in folder.glob("calls/*/*/response.json")}
    by_tool = {}
    commands = {}
    for rid, f in reqs.items():
        for z in read(f)["choices"][0]["message"].get("tool_calls") or []:
            if z["function"]["name"] == "terminal":
                try:
                    commands[rid] = (z["id"], json.loads(z["function"]["arguments"])["command"])
                except (KeyError, TypeError, ValueError):
                    pass
    # Earliest request of that same actor containing this exact tool result.
    for e in events:
        if e["event_type"] != "context_presented":
            continue
        f = reqs[e["request"]]
        for m in read(f.with_name("request.json"))["messages"]:
            if m["role"] != "tool":
                continue
            body = m["content"]
            if isinstance(body, list):
                body = "\n".join(i.get("text", "") for i in body)
            by_tool.setdefault((e["actor"], m.get("tool_call_id")), (e["event_id"], body))
    rows = []
    for e in tests:
        a = events[e["source_event"] - 1]
        assert a["event_type"] == "action" and a["actor"] == e["actor"]
        links = [
            commands[z]
            for z in a["requests"]
            if z in commands and sha256(commands[z][1].encode()).hexdigest() == e["input_hash"]
        ]
        cmd = e["target_hint"]
        seen = None
        body = ""
        if len(links) == 1:
            uid, cmd = links[0]
            seen, body = by_tool.get((a["actor"], uid), (None, ""))
        row = adapt(
            dict(command=cmd, pty=body, exit_code=e["exit_code"], ambiguous=not seen),
            e["snapshot_id"],
            a["project_version"],
        )
        row.pop("passed_ids")
        rows.append(
            dict(
                actor=a["actor"],
                action=a["event_id"],
                receipt=e["event_id"],
                visible=seen,
                command_bound=len(links) == 1,
                tree=e["snapshot_id"],
                after=a["project_version"],
                exit_code=e["exit_code"],
                **row,
            )
        )
    return rows


def main():
    outputs = {}
    for phase in "pr":
        cfg = read(PLAN if phase == "p" else ART.parent / "local-v385r/pilot.json")
        rows = {}
        for i, a in cfg["jobs"]:
            key = cfg["pro"][i]["code"] + "-" + a.split("-")[0]
            rows[key] = evidence(r.DATA / f"runs/local-v385{phase}/generation" / a / i)
        z = [x for li in rows.values() for x in li]
        outputs[phase] = dict(
            tasks=rows,
            states=Counter(x["status"] for x in z),
            bound=sum(x["command_bound"] for x in z),
            visible=sum(bool(x["visible"]) for x in z),
        )
        print(
            phase,
            len(z),
            outputs[phase]["states"],
            outputs[phase]["bound"],
            outputs[phase]["visible"],
        )
    result = outputs["r"]["tasks"]["C14-D+A"]
    print(result)
    assert (
        result[1]["status"] == "FAILED"
        and len(result[1]["failures"]) == 2
        and result[2]["status"] == "UNKNOWN"
    )
    r.write(OUT / "replay.json", outputs)


if __name__ == "__main__":
    main()
