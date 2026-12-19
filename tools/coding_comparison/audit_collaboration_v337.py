"""Offline census of the primary matched 10-task v335 panel. No generation or grading."""

from pathlib import Path
from collections import Counter, defaultdict
from statistics import median
import re
import json
import csv

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "artifacts/local-v335/stop-audit"
DEST = ROOT / "artifacts/local-v337/collaboration"


def read(p):
    return json.loads(p.read_bytes())


def length(x):
    return len(json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode())


def scan(r):
    base = ROOT / "runs/local-v335" / r["path"]
    ep = base / "episode"
    counters = Counter()
    stats = defaultdict(Counter)
    toolsizes = []
    examples = []
    for c in read(base / "local-calls.json"):
        role = c["role"]
        counters[role + "_tokens"] += c["total_tokens"]
        counters[role + "_calls"] += 1
        if role != "worker":
            continue
        w = read(ep / "api" / c["request"] / "http_request.raw")
        msgs = w["messages"]
        toolsizes.append(len(w.get("tools", [])))
        for tool in w.get("tools", []):
            stats["offered"][tool["function"]["name"]] += 1
        counters["tools_bytes"] += length(w.get("tools", []))
        counters["system_bytes"] += sum(length(x) for x in msgs if x.get("role") == "system")
        counters["other_bytes"] += sum(length(x) for x in msgs if x.get("role") != "system")
        if r["arm"] == "S":
            reply = read(ep / "api" / c["request"] / "http_response.raw")["choices"][0]["message"]
            for call in reply.get("tool_calls") or []:
                fn = call["function"]
                stats["model_tool_requests"][fn["name"]] += 1
                if fn["name"] == "terminal":
                    try:
                        command = json.loads(fn["arguments"])["command"]
                    except (ValueError, KeyError, TypeError):
                        counters["unreadable_command"] += 1
                        continue
                    if re.search(r"\bpython(?:3(\.\d+)?)?\b", command):
                        counters["terminal_python"] += 1
                    if re.search(r"\bpytest\b|\bruntests\.py\b|\bunittest\b", command):
                        counters["terminal_test_keyword"] += 1
                    if re.search(r"&&|\|\||(?<!\|)\|(?!\|)", command):
                        counters["terminal_compound"] += 1
                    if re.search(r"\bgit\s", command):
                        counters["terminal_git"] += 1
            continue

        try:
            k = json.loads(msgs[-1]["content"])
        except (TypeError, KeyError, ValueError):
            continue
        if isinstance(k, dict) and "organization_context" in k:
            counters["with_current_view"] += 1
            counters["current_view_bytes"] += length(k)
            counters["organization_bytes"] += length(k["organization_context"])
            if "decision_context" in k:
                for name, x in k["decision_context"].items():
                    stats["decision_fields_bytes"][name] += length(x)
    counters.update(
        dict(min_tools=min(toolsizes), max_tools=max(toolsizes), median_tools=median(toolsizes))
    )
    if r["arm"] != "S":
        outcomes = read(ep / "boundary.json")["outcomes"]
        history = {}
        for i, o in enumerate(outcomes, 1):
            actor = o.get("worker_id")
            action = o.get("decision") or {}
            name = action.get("action")
            args = action.get("arguments") or {}
            response = o.get("response") or {}
            result = response.get("result") or {}
            stats["statuses"][o.get("status", "missing")] += 1
            counters["outcomes"] += 1
            if not name:
                continue
            stats["attempts"][name] += 1
            counters["named_actions"] += 1
            if "cursor" in args:
                counters["with_cursor"] += 1
            if name == "read_file" and args.get("cursor"):
                counters["file_paging"] += 1
            prior = history.get(actor)
            if prior and prior["rejected"]:
                counters["next_after_rejection"] += 1
                if name == prior["name"]:
                    counters["same_tool_after_rejection"] += 1
                if name == prior["name"] and args == prior["args"]:
                    counters["identical_after_rejection"] += 1
                if response.get("ok") is False:
                    counters["rejected_again"] += 1
            history[actor] = dict(name=name, args=args, rejected=response.get("ok") is False)
            if response.get("ok") is False:
                reason = (
                    ((response.get("error") or {}).get("rejection") or {}).get("code")
                ) or "unlabeled"
                if reason == "source_path_not_found":
                    path = args.get("path", "")
                    stats["missing_paths"]["absolute" if path.startswith("/") else "relative"] += 1
                    if "test" in path.lower():
                        counters["missing_with_test_in_path"] += 1
                if reason == "fixed_route_unavailable":
                    stats["route_task_ids"]["explicit" if "task_id" in args else "omitted"] += 1
                stats["reasons"][reason] += 1
                stats["rejected"][name] += 1
                stats["failure_pairs"][name + " " + reason] += 1
                counters["explicit_rejections"] += 1
                examples.append(dict(step=i, actor=actor, tool=name, reason=reason))
            if response.get("ok") is True:
                stats["accepted"][name] += 1
                if name == "send_message":
                    if result.get("message_sequence"):
                        counters["message_id"] += 1
                    if result.get("delivered") is False:
                        counters["not_delivered"] += 1
                if name in {"run_tests", "run_patch_review_tests"}:
                    test = result.get("versioned_test") or {}
                    if test:
                        stats["tests"][(test.get("diagnostic") or {}).get("state", "unknown")] += 1
                if name == "fix_patch":
                    counters["partner_publish" if actor != "member_001" else "signer_publish"] += 1
                if name == "integrate_patch" and actor == "member_001":
                    counters["signer_merges"] += 1
    return dict(
        task=r["task"],
        arm=r["arm"],
        code=r["code"],
        delivery=r["delivery"],
        logical=int(r["tokens"]),
        counts=counters,
        stats=stats,
        rejections=examples,
    )


def main():
    with (OLD / "runs.csv").open() as f:
        records = [
            r for r in csv.DictReader(f) if r["seed"] == "318" and r["classification"] == "scored"
        ]
    tasks = set.intersection(*[{r["task"] for r in records if r["arm"] == a} for a in "SKID"])
    rows = [scan(r) for r in records if r["task"] in tasks]
    assert len(tasks) == 10 and len(rows) == 40
    groups = {}
    for label in ["S", "K", "I", "D", "KID"]:
        group = [r for r in rows if r["arm"] in label]
        totals = Counter()
        h = defaultdict(Counter)
        for r in group:
            totals.update({k: v for k, v in r["counts"].items() if not k.endswith("_tools")})
            for field, stats in r["stats"].items():
                h[field].update(stats)
            for k in r["stats"]["reasons"]:
                h["episodes_with_reason"][k] += 1
        groups[label] = dict(
            totals=totals,
            stats=h,
            tools_range=[
                min(r["counts"]["min_tools"] for r in group),
                max(r["counts"]["max_tools"] for r in group),
            ],
            episodes=len(group),
            logical=sum(x["logical"] for x in group),
        )
    DEST.mkdir(exist_ok=True)
    for name, val in [("episodes", rows), ("groups", groups)]:
        (DEST / (name + ".json")).write_text(json.dumps(val, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
