"""Join actual SDK inputs, actions and scores. No hidden reasoning or automatic semantic labels."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from report_native_trial import read, lines

ROOT = Path(__file__).resolve().parents[2]


def actions(response):
    for c in response["choices"][0]["message"].get("tool_calls") or []:
        fn = c["function"]
        if fn["name"] not in {"share", "terminal", "file_editor", "finish"}:
            continue
        try:
            data = json.loads(fn["arguments"])
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            yield fn["name"], data


def user_text(messages):
    for m in messages:
        if m["role"] != "user":
            continue
        content = m.get("content")
        if isinstance(content, str):
            yield content
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    yield part["text"]


def row(work, task, arm, state):
    base = work / "generation" / arm / task
    end = read(base / "terminal.json")
    score_dir = work / "scores" / arm / task
    grade = read(score_dir / "score.json")
    stage = state.get("phase", "waiting") if not state.get("return_code") else "error"
    if grade:
        stage = "graded" if type(grade["resolved"]) is bool else "unknown_score"
    history = list(lines(base / "events.jsonl"))
    steps = [e for e in history if e["kind"] == "step"]
    receipts = {f for s in steps for f in s["received"]}
    events = [e for e in history if e["kind"] == "share"]
    own_notes = {
        e["member"]: json.dumps(e["note"], ensure_ascii=False)
        for e in history
        if e["kind"] == "independent" and e.get("note")
    }
    notes = [
        dict(
            member=e["member"],
            status=e["status"],
            tokens=e.get("tokens"),
            observations=len(e["observation"]),
            first_private_input=None,
            private_copy_in_peer_input=False,
            response=e.get("response_id"),
        )
        for e in history
        if e["kind"] == "independent"
    ]
    if any(e["kind"] == "organization" for e in history):
        raise ValueError("Unexpected OSA")
    entries = {}
    for e in events:
        entries[e["id"]] = dict(
            producer=e["author"],
            recipient=e["recipient"],
            tree=e["tree"],
            mode=e["mode"],
            hypothesis=e["message"],
            reported=e["details"],
            digest=e["digest"],
            sdk_received=e["id"] in receipts,
            first_input=None,
            complete_body_input=None,
            reported_replies=[],
            review=dict(
                novel=None,
                distinct_path=None,
                read=None,
                adopted=None,
                verified=None,
                rejected=None,
                in_candidate=None,
                evidence_refs=[],
            ),
        )
    costs = Counter()
    counts = Counter()
    seen = {"A": set(), "B": set()}
    by_id = {}
    for p in base.glob("calls/*/*/response.json"):
        r = read(p)
        if not r:
            continue
        by_id[r["id"]] = p
        u = r["usage"]
        costs.update(
            input=u["prompt_tokens"], output=u["completion_tokens"], total=u["total_tokens"]
        )
        counts[p.parents[1].name] += 1
    traces = []
    for number, e in enumerate(steps, 1):
        person = e["member"]
        for rid in e["responses"]:
            response = by_id[rid]
            req = read(response.with_name("request.json"))
            if not req.get("tools"):
                continue  # Condenser exposure is not the worker's own turn.
            text = "\n".join(user_text(req["messages"]))
            for note in notes:
                author = note["member"]
                if author in own_notes and own_notes[author] in text:
                    if author != person:
                        note["private_copy_in_peer_input"] = True
                    elif not note["first_private_input"]:
                        note["first_private_input"] = rid
            refs = []
            for fid, f in entries.items():
                marker = f"[Finding {fid} from {f['producer']}, source tree {f['tree']}]"
                if person == f["recipient"] and f["sdk_received"] and marker in text:
                    if f["first_input"] is None:
                        f["first_input"] = rid
                    if (
                        not f["complete_body_input"]
                        and marker + " Peer claim, check before use. " + f["hypothesis"] in text
                    ):
                        f["complete_body_input"] = rid
                    refs.append(fid)
            traces.append(
                dict(
                    step=number,
                    member=person,
                    response=rid,
                    local_ref=str(response.parent.relative_to(base)),
                    visible=refs,
                    tree=e["after"],
                    tools=e["actions"],
                )
            )
            for tool, args in actions(read(response)):
                if tool == "share":
                    fid = args.get("reply_to")
                    if (
                        isinstance(fid, str)
                        and fid in entries
                        and entries[fid]["recipient"] == person
                        and entries[fid]["first_input"]
                    ):
                        entries[fid]["reported_replies"].append(
                            dict(response=rid, claim=args.get("disposition"))
                        )
                if tool == "terminal" or (tool == "file_editor" and args.get("command") == "view"):
                    seen[person].add((tool, json.dumps(args, sort_keys=True)))
    if end:
        patch = read(base / "prediction.json")["model_patch"].encode("utf-8", "surrogateescape")
        if hashlib.sha256(patch).hexdigest() != end["digest"] or costs["total"] != end["tokens"]:
            raise ValueError(f"Candidate or usage mismatch in {base}")
    tests = {}
    for p in score_dir.rglob("report.json"):
        report = read(p)
        if not report or task not in report:
            continue
        for group in ["FAIL_TO_PASS", "PASS_TO_PASS"]:
            result = report[task]["tests_status"][group]
            tests[group] = dict(passed=len(result["success"]), failed=result["failure"])
    return dict(
        task=task,
        arm=arm,
        state=stage,
        usage=costs,
        calls=counts,
        independent=notes,
        active_shares=sum(e["mode"] == "explicit" for e in events),
        full_messages=sum(f["complete_body_input"] is not None for f in entries.values()),
        exposed=sum(f["first_input"] is not None for f in entries.values()),
        exact_terminal_or_view_overlap=len(seen["A"] & seen["B"]) if arm != "S" else None,
        termination=end and end["termination"],
        resolved=grade and grade["resolved"],
        correct_finish=bool(end["finished"] and grade["resolved"])
        if end and stage == "graded"
        else None,
        tests=tests,
        findings=entries,
        trace_index=traces,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--detail", action="store_true", help="include peer claims and local source references"
    )
    args = parser.parse_args()
    work = ROOT / "runs/local-v338"
    plan = read(ROOT / "artifacts/local-v338/protocol.json")
    progress = {(e["task"], e["arm"]): e for e in lines(work / "progress.jsonl")}
    rows = []
    for iid in plan["tasks"]:
        for arm in plan["arms"]:
            record = row(work, iid, arm, progress.get((iid, arm), {}))
            if not args.detail:
                record.pop("trace_index")
                record.pop("findings")
            rows.append(record)
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
