"""Replay recorded decision prefixes; never read scores or change a historical outcome."""

from collections import Counter
from types import SimpleNamespace
from pathlib import Path
import json
import sys

from proworksim_coding import closure, evidence, pool, stage_prompt

OUT = Path(__file__).resolve().parents[2] / "artifacts/local-v369"


def read(p):
    return json.loads(p.read_bytes())


def tool_output(t, i, files):
    # Recover the public output of this exact call from the SDK transcript.
    event = t[i - 1]
    action = next(
        x
        for x in reversed(t[: i - 1])
        if x["actor"] == event["actor"] and x["event_type"] == "action"
    )
    f = files[action["requests"][-1]]
    (tc,) = read(f)["choices"][0]["message"]["tool_calls"]
    following = next(
        x for x in t[i:] if x["event_type"] == "context_presented" and x["actor"] == event["actor"]
    )
    q = read(files[following["request"]].with_name("request.json"))
    m = next(z for z in q["messages"] if z.get("tool_call_id") == tc["id"])
    v = m["content"]
    raw = v if isinstance(v, str) else "".join(x.get("text", "") for x in v)
    if tc["function"]["name"] == "public_test":
        last = json.loads(raw)["runs"][-1]
        assert last["tree"] == event["project_version"]
        return last["tail"]
    assert tc["function"]["name"] == "terminal"
    return raw


def replay(folder):
    t = read(folder / "timeline.json")
    items = read(folder / "organization.json")["registry"]["items"]
    base = t[0]["project_version"]
    files = {read(f)["id"]: f for f in folder.glob("calls/*/*/response.json")}
    case = folder.parent.name + "/" + folder.name
    counters = Counter()
    if case == "D2-36802/sphinx-doc__sphinx-9658":
        for i in (634, 775, 964, 992):
            e = t[i - 1]
            result = e.get("result", e)
            marker = evidence.import_diagnostic(tool_output(t, i, files), result["failures"])
            assert marker
            result["import_issue"] = marker
            counters["import_diagnostics"] += 1
            counters["fully_identified"] += int(marker["all_failures_identified"])
    state = SimpleNamespace(
        task=dict(base_tree=base, sfd="pool", pool="D", requirements=[]),
        messages={},
        events=[],
        package={},
        current={},
    )
    for e in t:
        tag = e["event_type"]
        m = e["actor"]
        if tag == "send":
            mode = e["mode"]
            key = e["work_package"]
            dest = e["target"]
            if dest == "A" and m != "A" and mode in ("explicit", "automatic_finish"):
                counters["reports"] += 1
                v = stage_prompt.provenance(state, m, key, e["project_version"], None)
                observed = v["observed_checks"]
                counters["reports_with_observations"] += int(bool(observed))
                for row in observed:
                    record = t[row["event"] - 1]
                    assert (
                        record["actor"] == m
                        and record["work_package"] == key
                        and record["project_version"] == row["tree"]
                    )
                    assert row["event"] < e["event_id"] and row["input_id"] and row["cases"] > 0
            state.messages[e["finding"]] = dict(
                author=m,
                recipient=dest,
                sent=e["event_id"],
                report=mode == "explicit",
                package=key,
                seen=False,
                tree=e["project_version"],
                patch=e["has_patch"],
                claim=e.get("claim", ""),
            )
        elif tag == "presented":
            state.messages[e["target"]]["seen"] = e["event_id"]
        elif tag == "artifact_checkpoint" and e["status"] == "applied" and e.get("finding"):
            state.messages[e["finding"]]["applied"] = e["event_id"]
        elif tag == "assignment_result" and e["reason"] == "reassigned":
            record = closure.handoff(state, m, e["work_package"])
            counters["reassigned"] += 1
            if e["status"] == "unreturned":
                counters["without_return"] += 1
                counters["with_receipt"] += int(bool(record["receipts"]))
                counters["with_limit_only"] += int(
                    not record["receipts"] and bool(record["latest_limit"])
                )
        elif tag == "context_presented" and m != "A":
            w = read(files[e["request"]].with_name("request.json"))
            s = json.loads(w["messages"][-1]["content"].split("\n", 3)[2])
            state.package[m] = e["work_package"]
            reported = pool.reported(state, m, e["work_package"])
            if s.get("report_due") and reported:
                counters["old_stale_reminders"] += 1
            after = pool.report_due(state, m)
            counters["new_stale_reminders"] += int(after and reported)
            if s.get("report_due") and not reported:
                counters["still_needed"] += 1
                assert after
        state.events.append(e)
    if case.startswith("D2-"):
        for f in folder.glob("calls/A/*/prompt.json"):
            req = read(f.with_name("request.json"))
            if not req.get("tools"):
                continue
            a = read(f)
            s = json.loads(req["messages"][-1]["content"].split("\n", 3)[2])
            n = a["graph_snapshot"]["through"]
            past = t[:n]
            # Keep the recorded phase and candidate fixed. Only replay prioritisation.
            prior = SimpleNamespace(
                events=past,
                task=state.task,
                current={"A": s["current_tree"]},
                messages={
                    fid: dict(
                        msg,
                        seen=bool(msg["seen"] and msg["seen"] <= n),
                        applied=bool(msg.get("applied") and msg["applied"] <= n),
                    )
                    for fid, msg in state.messages.items()
                    if msg["sent"] <= n
                },
                registry=dict(items={k: r for k, r in items.items() if r["created"] <= n}),
            )
            route = dict(
                audit_phase=a["phase"],
                final_choice=s["coordination"].get("delivery_phase") == "last_opportunity",
            )
            closure.compile_view(prior, "A", s, route, [])
            counters["owner_requests"] += 1
            if a["phase"] == "repair":
                counters["was_repair"] += 1
                counters["now_" + s["primary_goal"]] += 1
                counters["reverted_repair"] += int(
                    s["current_tree"] == base and s["primary_goal"] == "repair"
                )
                counters["older_only_repair"] += int(
                    s["primary_goal"] == "repair"
                    and all(
                        x["applicability"] not in ("same_snapshot", "auxiliary_only")
                        for x in s["evidence_board"]["open_failures"]
                    )
                )
            elif s["primary_goal"] == "repair":
                counters["additional_repair"] += 1
    return case, counters


def main(root):
    from replay_v368 import load

    _, point = load(13551)
    for n, kind in ((910, "same_snapshot"), (944, "auxiliary_only")):
        s = point(n)[0]
        first = s["evidence_board"]["open_failures"][0]
        assert (
            s["primary_goal"] == "repair"
            and first["event"] == 901
            and first["applicability"] == kind
        )
    entries = dict(replay(f.parent) for f in sorted(root.glob("generation/*/*/timeline.json")))
    summary = sum(entries.values(), Counter())
    assert len(entries) == 48 and summary["reports"] == 162 and summary["was_repair"] == 64
    assert summary["old_stale_reminders"] == 727 and not summary["new_stale_reminders"]
    assert not summary["older_only_repair"] and not summary["reverted_repair"]
    for key in ("older_only_repair", "reverted_repair", "new_stale_reminders", "additional_repair"):
        summary.setdefault(key, 0)
    record = dict(
        source="v368",
        inference_calls=0,
        backup_control="v367 Django 13551 retained",
        summary=summary,
        cases=entries,
    )
    (OUT / "replay.json").write_text(json.dumps(record, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
