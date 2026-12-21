"""Replay contracts over the v351 observation stream. No counterfactual grades."""

# ruff: noqa: E402
import sys
import json
from pathlib import Path
from collections import Counter
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.runtime_contract import bind_surface, check_surface
from proworksim_coding.flow_runtime import restore
from proworksim_coding.graph_window import GraphWindow
from proworksim_coding.adaptive import assignment
from proworksim_coding import reliability as rt
from proworksim_coding.contracts import waiting

RUN = ROOT / "runs/local-v351"
OUT = ROOT / "artifacts/local-v352r"


def read(p):
    return json.loads(p.read_bytes())


def playback():
    c = Counter()
    for folder in sorted((RUN / "generation").glob("*/*")):
        authors = {
            e["finding"]: e["actor"]
            for e in read(folder / "timeline.json")
            if e["event_type"] == "send"
        }
        for path in folder.glob("calls/*/*/request.json"):
            if path.parts[-3] == "OSA" or not path.with_name("response.json").exists():
                continue
            q = read(path)
            if not q.get("tools"):
                continue
            funcs = {
                f["function"]["name"]: f["function"]["parameters"]["properties"] for f in q["tools"]
            }
            last = q["messages"][-1]
            state = json.loads(last["content"].split("\n", 3)[2])
            reply = funcs.get("share", {}).get("reply_to", {}).get("enum", [])
            attachments = funcs.get("apply_artifact", {}).get("finding", {}).get("enum", [])
            c["original_unavailable_reply"] += int(
                "Use reply_to" in str(state["next_action"]) and not reply
            )
            c["original_immediate"] += int("exports that checkout immediately" in last["content"])
            route = dict(
                context=last["content"],
                direct=state["direct"],
                reply_ids=reply,
                reply_authors={k: authors[k] for k in reply},
                available_artifacts=attachments,
            )
            last["content"] = bind_surface(route, q["tools"], None)
            wire = json.loads(json.dumps({"tools": q["tools"], "messages": [last]}))
            new = check_surface(wire)
            c["requests"] += 1
            c["replies_allowed"] += int(bool(new["capabilities"]["replies"]))
            c["new_unavailable_reply"] += int(
                "Use reply_to" in str(new["next_action"]) and not reply
            )
            c["new_immediate"] += int("exports that checkout immediately" in last["content"])
    assert (
        c["requests"] == 9044
        and c["original_immediate"] == 6848
        and c["original_unavailable_reply"] == 3937
    )
    assert not c["new_immediate"] and not c["new_unavailable_reply"]
    return c


def sphinx():
    path = next((RUN / "generation/D2").glob("*-7889"))
    data = read(path / "boundary.json")
    t, _, _ = restore(data)
    t.task.update(reliable=True, factor="G11")
    history = read(path / "timeline.json")
    e = history[389]
    assert e["event_type"] == "proposal" and e["event_id"] == 390
    # A historical proposal on an isolated reconstruction. No retrospective model sample.
    d = dict(
        action="CHANGE",
        plan=e["graph"],
        dims=e["structural"],
        order=e["order"],
        focus_events=next(
            x["decision"]["focus_events"]
            for x in reversed(history[:389])
            if x.get("decision", {}).get("action") == "CHANGE"
        ),
    )
    w = GraphWindow("O", None)
    bad = deepcopy(d)
    bad["plan"]["team"][0]["needs"][0]["producer"] = "X"
    old = deepcopy(vars(t))
    try:
        w.apply(t, bad)
    except ValueError:
        pass
    else:
        raise AssertionError("bad route accepted")
    assert old == vars(t)
    w.apply(t, d)
    assert assignment(t, "C")["consumer"] == "A"
    assert "A" in t.routing("C")["direct"]

    def send(m, fid):
        t.send(
            dict(
                author=m,
                id=fid,
                tree=t.current[m],
                recipient="A",
                message="public evidence",
                sent_at=t.clock,
            )
        )

    send("D", "other")
    assert waiting(t, "A") and rt.progress(t, "A", ["other"]) == "receive_and_continue"
    t.seen("other", "A", "replay")
    assert rt.progress(t, "A", []) == "independent_only"
    send("C", "required")
    assert not waiting(t, "A")
    return dict(
        proposal=390,
        restored_through=len(data["timeline"]["events"]),
        full_original_state=False,
        rejection_kept_graph=True,
        required_recipient="A",
        other_mail_received=True,
        producer_report_releases_wait=True,
    )


def end_cases():
    cases = []
    for n in (17655, 7571, 12155, 25775):
        folder = next((RUN / "generation/D").glob(f"*-{n}"))
        events = read(folder / "timeline.json")
        org = read(folder / "organization.json")
        term = read(folder / "terminal.json")
        lead = org["registry"]["export_owner"]
        left = 5000000
        band = None
        seen = set()
        for e in events:
            if e["event_type"] in ("assessment", "action"):
                left -= e["tokens"]
            if e["event_type"] == "action" and e["actor"] == lead:
                seen.add(e["project_version"])
                if left <= 2 * rt.TURN and not band:
                    band = e["event_id"]
        assert left == 5000000 - term["tokens"] and term["tree"] in seen
        assert rt.final_state(term) == "BUDGET_EXHAUSTED" and not term["explicit_finish"]
        matched = [
            e["event_id"]
            for e in events
            if e["event_type"] == "check_result"
            and e["status"] in ("passed", "failed")
            and e["project_version"] == term["tree"]
            and e["tests"]
        ]
        assert not matched
        cases.append(
            dict(
                task=folder.name,
                remaining=left,
                owner=lead,
                lead_action_in_last_two_turns=band,
                final_version=term["tree"],
                matched_checks=matched,
                status=rt.final_state(term),
            )
        )
    return cases


if __name__ == "__main__":
    result = dict(scripted=True, sphinx=sphinx(), closeout=end_cases(), surface=playback())
    (OUT / "replay.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["surface"])
