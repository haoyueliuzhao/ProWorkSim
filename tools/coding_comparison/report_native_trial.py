"""Summarize a live or closed native trial without inspecting private reasoning."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    if path.exists():
        try:
            return json.loads(path.read_bytes())
        except json.JSONDecodeError:
            return None


def lines(path):
    if path.exists():
        for line in path.read_bytes().splitlines(keepends=True):
            if line.endswith(b"\n"):
                yield json.loads(line)


def summary(work, plan):
    rows = {}
    progress = list(lines(work / "progress.jsonl"))
    for arm in plan["arms"]:
        home = work / "generation" / arm / plan["task"]
        scores = work / "scores" / arm / plan["task"]
        state = [e for e in progress if e["arm"] == arm]
        end = read(home / "terminal.json")
        score = read(scores / "score.json")
        evidence = {}
        reports = list(scores.rglob("report.json"))
        if len(reports) == 1 and score and not score.get("reason"):
            report = read(reports[0])[plan["task"]]
            assert report["resolved"] is score["resolved"] and report["patch_successfully_applied"]
            for group in ["FAIL_TO_PASS", "PASS_TO_PASS"]:
                outcomes = report["tests_status"][group]
                evidence[group] = dict(passed=len(outcomes["success"]), failed=outcomes["failure"])
        history = list(lines(home / "events.jsonl"))
        calls = Counter()
        usage = Counter()
        breakdown = Counter()
        summary_usage = Counter()
        finishes = Counter()
        initial = None
        exposure = Counter()
        edits = {}
        for f in sorted(home.glob("calls/*/*/response.json"), key=lambda f: f.stat().st_mtime_ns):
            r = read(f)
            if not r:
                continue
            name = f.parents[1].name
            c = r["usage"]
            calls[name] += 1
            breakdown[name] += c["total_tokens"]
            wire = read(f.with_name("request.json"))
            finishes[r["choices"][0]["finish_reason"]] += 1
            if name != "OSA" and wire.get("tools"):
                exposure["worker_requests"] += 1
                exposure["share_offered"] += any(
                    t["function"]["name"] == "share" for t in wire["tools"]
                )
                exposure["assignment_visible"] += any(
                    "Assignments are guidance" in str(m["content"])
                    for m in wire["messages"]
                    if m.get("role") == "user"
                )
                for item in r["choices"][0]["message"].get("tool_calls") or []:
                    fn = item["function"]
                    if fn["name"] == "share":
                        exposure["share_requested"] += 1
                    if fn["name"] == "file_editor":
                        try:
                            args = json.loads(fn["arguments"])
                            if args["command"] != "view":
                                edits.setdefault(name, Counter())[args["path"]] += 1
                        except (KeyError, ValueError, TypeError):
                            exposure["unparsed_editor_action"] += 1
            if name != "OSA" and not wire.get("tools"):
                summary_usage.update(
                    calls=1,
                    tokens=c["total_tokens"],
                    output=c["completion_tokens"],
                    reasoning=(c.get("completion_tokens_details") or {}).get("reasoning_tokens")
                    or 0,
                )
            if name == "OSA" and initial is None:
                initial = hashlib.sha256(f.with_name("request.json").read_bytes()).hexdigest()
            usage.update(
                input=c["prompt_tokens"],
                reasoning_in_output=(c.get("completion_tokens_details") or {}).get(
                    "reasoning_tokens"
                )
                or 0,
                cache_in_input=(c.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
                output=c["completion_tokens"],
                tokens=c["total_tokens"],
                osa=c["total_tokens"] if name == "OSA" else 0,
            )
        if end and end["tokens"] != usage["tokens"]:
            raise ValueError(f"{arm}: missing usage")
        shares = {e["id"]: e for e in history if e["kind"] == "share"}
        received = {i for e in history if e["kind"] == "step" for i in e["received"]}
        applied = [
            e["digest"]
            for e in shares.values()
            if e["id"] in received
            and e["digest"]
            and e["digest"] != hashlib.sha256(b"").hexdigest()
            and e["recipient"] == (end or {}).get("member")
            and e["digest"] == (end or {}).get("digest")
        ]
        steps = [e for e in history if e["kind"] == "step"]
        actions = [a for s in steps for a in s["actions"]]
        pred = read(home / "prediction.json")
        if (
            end
            and hashlib.sha256(pred["model_patch"].encode("utf-8", "surrogateescape")).hexdigest()
            != end["digest"]
        ):
            raise ValueError("Changed candidate after export")
        decisions = [e for e in history if e["kind"] == "organization"]
        status = "waiting"
        if state:
            status = "error" if state[-1].get("return_code") else state[-1]["phase"]
        if score:
            status = "graded" if type(score["resolved"]) is bool else "unknown_score"
        rows[arm] = dict(
            status=status,
            slot=state[0]["slot"] if state else None,
            steps=len(steps),
            calls=calls,
            tokens_by_member=breakdown,
            worker_interface=exposure,
            edit_targets_attempted=edits,
            native_summary=summary_usage,
            worker_without_summaries=usage["tokens"] - usage["osa"] - summary_usage["tokens"],
            response_finishes=finishes,
            first_edit_at=next((e["used"] for e in steps if e["before"] != e["after"]), None),
            first_share_at=next((e["used"] for e in history if e["kind"] == "share"), None),
            osa_input_sha256=initial,
            code_changes=Counter(e["member"] for e in steps if e["before"] != e["after"]),
            organization=[
                dict(status=e["result"]["status"], cause=e["trigger"], team=e["active_plan"])
                for e in decisions
            ],
            usage=usage,
            actions=Counter(a["tool"] for a in actions),
            command_failures=sum(
                a["tool"] == "terminal" and a["exit_code"] not in (0, -1, None) for a in actions
            ),
            opening=decisions[0]["result"]["status"] if decisions else None,
            midcourse=Counter(e["result"]["status"] for e in decisions[1:]),
            initial_team=len(
                (decisions[0]["active_plan"] if decisions else history[0]["plan"])["team"]
            )
            if history
            else None,
            shares=len(shares),
            attached_patches=sum(
                bool(e["digest"] and e["digest"] != hashlib.sha256(b"").hexdigest())
                for e in shares.values()
            ),
            score_reason=score and score.get("reason"),
            received=len(received),
            peer_snapshot_exact_match=bool(applied) if end else None,
            termination=end and end["termination"],
            digest=end and end["digest"],
            code_pass=score and score["resolved"],
            tests=evidence,
            last_member_tree={e["member"]: e["after"] for e in steps},
            changed_files=[
                line[:200]
                for line in pred["model_patch"].splitlines()
                if line.startswith("diff --git ")
            ]
            if pred
            else [],
            final_tree=end and end["tree"],
            correct_delivery=bool(end["finished"] and score["resolved"])
            if end and score and type(score["resolved"]) is bool
            else None,
            generation_seconds=next(
                (
                    round(e["time"] - state[0]["time"], 2)
                    for e in state
                    if e["phase"] == "generate_end"
                ),
                None,
            ),
        )
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--label", default="local-n1")
    p.add_argument("--save", action="store_true")
    args = p.parse_args()
    art = ROOT / "artifacts" / args.label
    work = ROOT / "runs" / args.label
    result = summary(work, read(art / "protocol.json"))
    for arm, r in result.items():
        print(arm, json.dumps(r, ensure_ascii=False))
    if args.save:
        if not (work / "summary.json").exists():
            raise ValueError("Not closed")
        (art / "results.json").write_text(json.dumps(result, indent=2) + "\n")
