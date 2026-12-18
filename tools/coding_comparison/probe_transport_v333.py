"""One synthetic call through the repaired local Worker transport. Never execute a tool."""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from jsonschema import Draft202012Validator
import local_inference_v318 as local
import local_tools_v320 as policy
from proworksim import software_team_v329 as team
from proworksim.software_membership_v247 import Profile


def probe(replica):
    policy.install(local, replica, max_replicas=4)
    local.VERSION = "local-v333r1"
    local.WORK = local.ROOT / "runs" / sys.argv[1]
    local.ROUTES = {"Q-D": ("Q", "Q")}
    local.configure("Q")
    import run_team_v315 as base

    layer = local.runtime(base, team.Strategy(True), base.scope(base.TASKS[0]), "Q-D")
    fn, _ = layer.stream.runtime_generate(None, team_tokens=5000000)
    runtime = fn.__globals__["runtime"].first.M
    folder = local.WORK / "repaired-transport-live"
    folder.mkdir(mode=0o700)
    meter = local.Meter(dict(instance_id="synthetic_blocker"), "Q-D", 16384, folder)
    names = {t["function"]["name"] for t in Profile().wire_tools()}
    backend = runtime.Backend(
        folder / "api",
        meter,
        meter.slot,
        runtime.OfficialDeepSeekCounter(),
        None,
        names,
        members=team.POOL,
    )
    tools = team.catalog.Catalog(team.POOL, True).wire()
    wire = dict(
        messages=[
            dict(role="system", content=team.coding.PROMPT),
            dict(
                role="user",
                content="Synthetic interface check. Your assigned work has no active owner and you cannot edit. Report the blocker to OSA by calling request_organization with blocker only. Do not edit or submit.",
            ),
        ],
        tools=tools,
        max_tokens=2048,
    )
    answer = backend.post(
        "/chat/completions", dict(member_id=team.A, team_slot_id=meter.slot, wire=wire)
    )
    choice = answer["choices"][0]
    f = choice["message"]["tool_calls"][0]["function"]
    schemas = {r["function"]["name"]: r["function"]["parameters"] for r in tools}
    ok = f["name"] in schemas and Draft202012Validator(schemas[f["name"]]).is_valid(
        json.loads(f["arguments"])
    )
    receipt = dict(
        task="synthetic_blocker",
        tool=f["name"],
        schema_valid=ok,
        requested_tool_selected=f["name"] == team.coding.REQUEST,
        executed=False,
        finish=choice["finish_reason"],
        model=meter.calls[0]["model"],
        tokens=meter.tokens,
        thinking=meter.calls[0]["reasoning_present"],
    )
    local.dump(folder / "result.json", receipt)
    print(receipt)
    assert ok and receipt["thinking"] and receipt["finish"] == "tool_calls"


if __name__ == "__main__":
    if sys.argv[1] not in ("local-v333", "local-v333r1"):
        raise SystemExit("Use a validation deployment")
    probe(int(sys.argv[2]))
