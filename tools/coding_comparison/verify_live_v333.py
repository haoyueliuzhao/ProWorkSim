"""Link the first Qwen calls to successful SDK actions; never treat them as task results."""

from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from audit_local_v333 import ART, WORK, GEN, OLD, load


def first_effect(ep):
    path = ep / "runtime/experience.jsonl"
    if not path.is_file():
        return
    actions = {}
    with path.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            event = json.loads(line)
            body = event["payload"]
            if event["kind"] == "model_response":
                for choice in body["response"]["choices"]:
                    for call in choice["message"].get("tool_calls") or []:
                        actions[(body["call_id"], call["id"])] = call["function"]["name"]
            if event["kind"] == "model_tool_result" and (body.get("world_response") or {}).get(
                "ok"
            ):
                action = actions.get((body["call_id"], body["model_tool_call_id"]))
                if action and not action.startswith(("staff_", "work_")):
                    return dict(
                        sequence=event["sequence"], member=event["worker_id"], action=action
                    )


def check(task, plan):
    root = GEN / "Q-D" / task
    ep = root / "episode"
    row = dict(task=task, actor_ready=(ep / "actor/ready.json").is_file())
    status = load(root / "generation-status.json", {})
    row["state"] = status.get(
        "status", "started" if (root / "started.json").exists() else "waiting"
    )
    calls = load(root / "local-calls.json", [])
    first = next((c for c in calls if c["role"] == "worker"), None)
    if not first:
        return row
    assert first["revision"] == plan["models"]["Q"]["revision"]
    assert first["replica"] == plan["task_replica"][task] and first["thinking"] is True
    assert load(root / "opening.json") == load(OLD / "Q-D" / task / "opening.json")
    directory = ep / "api" / first["request"]
    wire = load(directory / "http_request.raw")
    names = {tool["function"]["name"] for tool in wire["tools"]}
    assert "request_organization" in names and not names.intersection(
        {"assign_work", "delivery_checklist", "offer_transfer"}
    )
    assert wire["chat_template_kwargs"]["enable_thinking"]
    response = load(directory / "http_response.raw")
    assert response["usage"]["total_tokens"] == first["total_tokens"]
    row.update(
        first_call=dict(
            member=first["member"],
            replica=first["replica"],
            model=first["model"],
            request=first["request"],
            request_sha256=sha256((directory / "http_request.raw").read_bytes()).hexdigest(),
            reasoning_present=first["reasoning_present"],
            tokens=first["total_tokens"],
            tool_count=len(names),
            request_organization_available=True,
        ),
        first_successful_action=first_effect(ep),
    )
    return row


def main():
    plan = load(ART / "protocol.json")
    records = [check(task, plan) for task in plan["pilot"]]
    probes = [
        load(WORK / f"runtime-Q-{slot}" / "thinking-probe/result.json")
        for slot in plan["physical_slots"]
    ]
    assert all(p["enabled"] and p["observed"] and p["tool_ok"] for p in probes)
    data = dict(
        probes=probes,
        tasks=records,
        returned=sum(bool(r.get("first_call")) for r in records),
        acted=sum(bool(r.get("first_successful_action")) for r in records),
    )
    print("real task returns", data["returned"], "with successful action", data["acted"])
    for row in records:
        print(row["task"], row["state"], row.get("first_successful_action"))
    if "--save" in sys.argv:
        path = ART / "online-start.json"
        path.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
