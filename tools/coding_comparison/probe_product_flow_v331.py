"""Two isolated real OSA choices. Read pre-action public requests only, never mutate a team."""

import json
import os
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tools
from proworksim import software_team_v329 as team
from proworksim import software_product_flow as flow

CASES = (
    ("v330r2", "scikit-learn__scikit-learn-14087", 52, 2),
    ("v331", "pydata__xarray-7233", 38, 0),
)
ROOT = local.ROOT
DEST = ROOT / "runs/local-v331/flow-probes"


def read(path):
    return json.loads(path.read_bytes())


def prepare(run, iid, step):
    d = ROOT / "runs" / ("local-" + run) / "generation/Q-D" / iid
    episode = d / "episode"
    base = episode / "decisions" / f"{step:04d}"
    state = read(base / "state.json")
    # Index the first physical request at this step. Never include that answer or any score.
    offset = sum(
        sum(x["phase"] in {"organization", "organization_repair"} for x in read(p))
        for p in (episode / "decisions").glob("*/assessment.json")
        if int(p.parent.name) < step
    )
    request = [c for c in read(d / "local-calls.json") if c["role"] == "osa"][offset]
    source = episode / "osa-api" / request["request"] / "http_request.raw"
    wire = read(source)
    data = json.loads(wire["messages"][-1]["content"])
    work = state["organization_graph"]["work"]
    assert data["project"]["trigger"]["step"] == step and "repair" not in data
    offered = data["choices"]
    assert all(c["operations"] == state["candidates"][k]["operations"] for k, c in offered.items())
    affected = [k for k, c in offered.items() if flow.would_block_own_input(work, c["operations"])]
    assert affected and len(affected) < len(offered)
    for key in affected:
        del offered[key]
    flow.present(data, work)
    if "access_table" not in data:
        team.policy.compact_choices(data)
    options = team.mid.fields(offered)
    wire["messages"][0]["content"] = team.policy.MID_PROMPT
    wire["messages"][-1]["content"] = team.compact(data)
    props = wire["tools"][0]["function"]["parameters"]["properties"]
    props["choice"]["enum"] = options["choice"]
    assert all(options[k] == props[k]["enum"] for k in options)
    assert (
        wire["max_tokens"] == 4096
        and wire["tools"][0]["function"]["name"] == "activate_organization"
    )
    return (
        wire,
        options,
        dict(
            task=iid,
            panel=run,
            step=step,
            original_input_sha256=sha256(source.read_bytes()).hexdigest(),
            removed=affected,
            retained=len(offered),
            review_inputs=data["review_inputs"],
        ),
    )


def main():
    os.umask(0o077)
    cases = [(*prepare(v, t, n), r) for v, t, n, r in CASES]
    if sys.argv[1:] != ["live"]:
        print([data for _, _, data, _ in cases])
        return
    DEST.mkdir(exist_ok=False)
    tools.install(local, 0, max_replicas=4)
    local.WORK = DEST.parent
    local.VERSION = "local-v331"
    local.ROUTES = {"Q-D": ("Q", "Q")}
    local.configure("Q")
    local.dump(DEST / "cases.json", [data for _, _, data, _ in cases])
    output = []
    for wire, options, data, replica in cases:
        local.REPLICA = replica
        sub = DEST / data["task"]
        sub.mkdir()
        meter = local.Meter(dict(instance_id=data["task"]), "Q-D", 131072, sub)
        reply = meter.call(wire, "osa", team.A, sub, local.estimate("Q", wire) + 64)
        for tool in reply["choices"][0]["message"].get("tool_calls") or []:
            if tool["function"]["name"] == "activate_organization":
                tool["function"]["name"] = "organization"
        selected, reason, _ = team.handoff.choice(reply, options, {})
        menu = json.loads(wire["messages"][-1]["content"])["choices"]
        operations = menu.get((selected or {}).get("choice"), {}).get("operations", [])
        output.append(
            dict(
                **data,
                decision=selected,
                error=reason,
                operations=operations,
                tokens=meter.tokens,
                thinking=meter.calls[0]["thinking"],
                finish=meter.calls[0]["finish_reason"],
            )
        )
        local.dump(DEST / "results.json", output)
        print(data["task"], selected, reason, meter.tokens, flush=True)
    local.dump(ROOT / "artifacts/local-v331/product-flow-probes.json", output)


if __name__ == "__main__":
    main()
