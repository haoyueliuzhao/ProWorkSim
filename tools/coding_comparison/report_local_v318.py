"""Read local usage receipts, decision events and locked endpoints. No model traffic."""

from pathlib import Path
import sys
import json
from collections import Counter
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[2]
VERSION = next(
    (
        v
        for v in (
            "v327",
            "v328",
            "v328r2",
            "v330",
            "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5",
            "v326r1",
            "v326",
            "v324",
            "v323",
            "v321",
            "v320",
            "v319",
        )
        if __name__ == "__main__" and v in sys.argv[1:]
    ),
    "v318",
)
ART = ROOT / ("artifacts/local-" + VERSION)
GEN = ROOT / ("runs/coding-baselines-25-20261130/generation/osa-local-" + VERSION)


def read(f, default=None):
    try:
        return json.loads(f.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def usage(calls):
    return dict(
        calls=len(calls),
        input_tokens=sum(x["input_tokens"] for x in calls),
        output_tokens=sum(x["output_tokens"] for x in calls),
        reasoning_tokens=(
            sum(x["reasoning_tokens"] for x in calls)
            if calls and all(type(x.get("reasoning_tokens")) is int for x in calls)
            else None
        ),
        reasoning_observed_calls=sum(
            bool(x.get("reasoning_present") or x.get("reasoning_tokens")) for x in calls
        ),
        reasoning_only_calls=sum(bool(x.get("reasoning_only")) for x in calls),
        cached_input=sum(x["cache_hit_tokens"] for x in calls)
        if all(isinstance(x.get("cache_hit_tokens"), int) for x in calls)
        else None,
        tokens=sum(x["total_tokens"] for x in calls),
        request_seconds=round(sum(x["seconds"] for x in calls), 2),
    )


def contribution(ep):
    # Leave independent novelty and causal adoption to review, never infer them from message counts.
    events = Counter()
    tools = {}
    anomalies = Counter()
    with (ep / "runtime/experience.jsonl").open() as f:
        for line in f:
            e = json.loads(line)
            p = e["payload"]
            if e["kind"] == "model_response":
                for c in p["response"]["choices"][0]["message"].get("tool_calls") or []:
                    tools[p["call_id"], c["id"]] = c["function"]["name"]
            if e["kind"] == "model_format_error":
                reason = str(p.get("error") or p.get("reason") or p.get("message") or "")
                anomalies[
                    "undeclared_tool" if "Unknown tool name" in reason else "other_format"
                ] += 1
            if e["kind"] == "model_tool_result" and not (p.get("world_response") or {}).get("ok"):
                anomalies["tool_rejection"] += 1
            if e["kind"] == "model_tool_result" and (p.get("world_response") or {}).get("ok"):
                action = tools.get((p["call_id"], p["model_tool_call_id"]))
                if action in (
                    "submit_integration",
                    "send_message",
                    "adopt_evidence",
                    "record_public_check",
                    "handoff_patch",
                    "integrate_patch",
                    "complete_evidence",
                    "run_tests",
                    "review_evidence",
                ):
                    events[e["worker_id"] + "/" + action] += 1
    return dict(events), dict(anomalies)


def report():
    p = read(ART / "protocol.json")
    physical = []
    rows = []
    openings = {}
    for path in sorted((GEN / "openings").glob("*/*/local-calls.json")):
        values = read(path, [])
        physical += values
        openings[path.parent.parent.name, path.parent.name] = values
    groups = {}
    for group, (osa, worker) in p["routes"].items():
        data = []
        native = group.endswith("-S") and p.get("single_agent") == "OpenHands-Single"
        for i in p["pilot"]:
            base = GEN / group / i
            ep = base / "episode"
            status = read(base / "generation-status.json", {})
            ended = read(base / "endpoints.json", {})
            calls = read(base / "local-calls.json", [])
            physical += calls
            seed = read(base / "opening.json", {})
            all_calls = calls + openings.get((osa, i), []) if seed else calls
            state = status.get(
                "status", "active_or_interrupted" if base.exists() else "not_started"
            )
            item = dict(
                task=i,
                group=group,
                framework="OpenHands-Single" if native else "ProWorkSim",
                state=state,
                opening=seed.get("status"),
                usage=usage(all_calls),
                by_role={
                    r: usage([x for x in all_calls if x["role"] == r])
                    for r in sorted({x["role"] for x in all_calls})
                },
                submission_calls=dict(Counter(x["submission"] for x in calls if "submission" in x)),
                replicas=dict(Counter(str(x.get("replica")) for x in calls)),
                members=dict(Counter(x["member"] for x in calls if x["role"] == "worker")),
                code=ended.get("code", {}).get("resolved"),
                delivery=ended.get("delivery", {}).get("resolved"),
                termination=status.get("termination"),
                error=status.get("error"),
            )
            if state == "closed":
                if (
                    status["logical_tokens"]
                    != item["usage"]["tokens"] + status.get("inherited_tokens", 0)
                    or status["logical_tokens"] > p["team_tokens"]
                ):
                    raise ValueError((group, i, "usage drift"))
                for x in all_calls:
                    if (
                        VERSION in ("v326", "v326r1", "v327", "v328", "v328r2", "v330", "v330r2", "v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5")
                        and x.get("thinking") is not True
                    ):
                        raise ValueError("Mixed inference modes in v326")
                    model = osa if x["role"] in ("osa", "opening") else worker
                    if "task_replica" in p and x.get("replica") != p["task_replica"][i]:
                        raise ValueError("Wrong task replica")
                    if (
                        x["model"] != p["models"][model]["repo"]
                        or x["revision"] != p["models"][model]["revision"]
                    ):
                        raise ValueError("Role mismatch")
                if VERSION in ("v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5"):
                    item.update(inherited_tokens=status["inherited_tokens"], team_tokens=status["logical_tokens"])
                if VERSION in ("v328", "v328r2"):
                    item.update(
                        prefix=status["inherited_tokens"],
                        team_tokens=status["logical_tokens"],
                        intervention=read(ep / "activation.json")["status"],
                    )
                if native:
                    if status.get("framework") != "OpenHands-Single":
                        raise ValueError("Native S cannot include a managed episode")
                    item.update(decisions={}, changes=[], successful_actions={}, tool_errors={})
                    data.append(item)
                    continue
                decisions = read(ep / "result.json")["decisions"]
                item["decisions"] = dict(Counter(d["status"] for d in decisions))
                item["changes"] = [
                    dict(
                        step=d["opportunity"],
                        dimensions=sorted({v["dimension"] for v in d["completed"]}),
                    )
                    for d in decisions
                    if d["status"] == "CHANGE" and d["version_before"] != d["version_after"]
                ]
                item["successful_actions"], item["tool_errors"] = contribution(ep)
            data.append(item)
        rows += data
        closed = [x for x in data if x["state"] == "closed"]
        graded = [
            x for x in closed if type(x["code"]) is bool and (native or type(x["delivery"]) is bool)
        ]
        decisions = sum((Counter(x["decisions"]) for x in closed), Counter())
        groups[group] = dict(
            states=dict(Counter(x["state"] for x in data)),
            graded=len(graded),
            submission_calls=dict(sum((Counter(x["submission_calls"]) for x in data), Counter())),
            tool_errors=dict(sum((Counter(x["tool_errors"]) for x in closed), Counter())),
            teams_with_peer_work=sum(len(x["members"]) >= 2 for x in closed),
            teams_with_explicit_adoption=sum(
                any(
                    k.endswith(("/integrate_patch", "/adopt_evidence"))
                    for k in x["successful_actions"]
                )
                for x in closed
            ),
            code=sum(x["code"] for x in graded),
            delivery=None if native else sum(x["delivery"] for x in graded),
            framework="OpenHands-Single" if native else "ProWorkSim",
            mean_closed_tokens=round(sum(x.get("team_tokens", x["usage"]["tokens"]) if VERSION in ("v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else x["usage"]["tokens"] for x in closed) / len(closed))
            if closed
            else None,
            openings=dict(Counter(x["opening"] for x in closed)),
            decisions=dict(decisions),
            graph_changes=sum(len(x["changes"]) for x in closed),
        )
    return dict(
        as_of=datetime.now(timezone(timedelta(hours=8))).isoformat(),
        groups=groups,
        physical=usage(physical),
        external_inference_yuan=0,
        rows=rows,
    )


if __name__ == "__main__":
    summary = report()
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    if "save" in sys.argv[1:]:
        (GEN / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
