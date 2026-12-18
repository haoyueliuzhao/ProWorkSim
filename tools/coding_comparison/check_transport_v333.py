"""Replay rejected production requests through the actual local adapter, without inference."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))
import local_inference_v318 as local
from proworksim import software_team_v329 as team
from proworksim.software_membership_v247 import Profile

ROOT = local.ROOT
PANEL = ROOT / "artifacts/local-v333"
BASE = ROOT / "runs/local-v333/generation/Q-D"


def read(path):
    return json.loads(path.read_bytes())


def rejected(iid):
    root = BASE / iid
    ep = root / "episode"
    status = read(root / "generation-status.json")
    if (
        status["status"] != "technical_unknown"
        or status["logical_tokens"] != status["inherited_tokens"]
    ):
        raise ValueError(f"Not a pre-dispatch failure: {iid}")
    if (root / "local-calls.json").exists() and read(root / "local-calls.json"):
        raise ValueError("Model activity recorded")
    if any(any((ep / k).glob("*/http_request.raw")) for k in ("api", "osa-api")):
        raise ValueError("Model dispatch attempted")
    cleanup = read(ep / "actor/cleanup.json")
    if not cleanup["owned_actor_removed"] or cleanup["transport_errors"]:
        raise ValueError("Incomplete cleanup")
    with (ep / "runtime/experience.jsonl").open() as f:
        errors = [
            e["payload"] for line in f if (e := json.loads(line))["kind"] == "model_boundary_error"
        ]
    if len(errors) != 1 or errors[0]["transport_error"].get("message") != "Unauthorized tool":
        raise ValueError("Not the same authorization mismatch")
    (wire,) = (ep / "telemetry/worker").glob("*/shown.json")
    return read(wire), sha256(wire.read_bytes()).hexdigest(), errors[0]["opportunity_id"]


def adapter(dynamic):
    import run_team_v315 as base

    key = "Q-D" if dynamic else "Q-K"
    layer = local.runtime(base, team.Strategy(dynamic), base.scope(base.TASKS[0]), key)
    fn, _ = layer.stream.runtime_generate(None, team_tokens=5000000)
    backend = fn.__globals__["runtime"].first.M.Backend

    def factory(folder, names):
        return backend(
            Path(folder),
            SimpleNamespace(call=lambda *args: args[1]),
            "cpu",
            SimpleNamespace(measure=lambda *args: dict(prompt_tokens=1)),
            None,
            names,
            members=team.POOL,
        )

    return factory


def dispatch(backend, wire):
    return backend.post("/chat/completions", dict(member_id=team.A, team_slot_id="cpu", wire=wire))


def check():
    local.VERSION = "local-v333r1"
    local.ROUTES = {"Q-K": (None, "Q"), "Q-D": ("Q", "Q")}
    legacy = {r["function"]["name"] for r in Profile().wire_tools()}
    factory = adapter(True)
    worker = factory("api", legacy)
    controller = factory("osa-api", {"activate_organization"})
    fixed = adapter(False)("api", legacy)
    rows = []
    for task in read(PANEL / "protocol.json")["pilot"]:
        wire, h, opp = rejected(task)
        missing = {r["function"]["name"] for r in wire["tools"]} - legacy
        if missing != {team.coding.REQUEST} or dispatch(worker, wire) != "worker":
            raise ValueError("Unexpected worker schema")
        rows.append(
            dict(task=task, first_request_sha256=h, missing_in_old=sorted(missing), opportunity=opp)
        )

    def only(name):
        return dict(tools=[dict(type="function", function=dict(name=name))])

    for backend, tool in (
        (fixed, team.coding.REQUEST),
        (controller, team.coding.REQUEST),
        (worker, "activate_organization"),
        (worker, "assign_work"),
        (worker, "unknown"),
    ):
        try:
            dispatch(backend, only(tool))
        except ValueError as exc:
            if str(exc) != "Unauthorized tool":
                raise
        else:
            raise ValueError(f"Wrong role granted {tool}")
    assert dispatch(controller, only("activate_organization")) == "osa"
    example = ROOT / "runs/local-v333/repaired-transport-live/api"
    (response,) = example.glob("*/http_response.raw")
    wire = read(response.with_name("http_request.raw"))
    raw = read(response)
    selected = raw["choices"][0]["message"]["tool_calls"][0]["function"]
    schemas = {tool["function"]["name"]: tool["function"]["parameters"] for tool in wire["tools"]}
    from jsonschema import Draft202012Validator

    Draft202012Validator(schemas[selected["name"]]).validate(json.loads(selected["arguments"]))
    assert team.coding.REQUEST in schemas and raw["model"] == local.model("Q")
    return dict(
        scope="Real Backend.post, offline counter and meter. All original episodes ended before model dispatch.",
        worker_replays=rows,
        synthetic_transport=dict(
            request_sha256=sha256(response.with_name("http_request.raw").read_bytes()).hexdigest(),
            response_sha256=sha256(response.read_bytes()).hexdigest(),
            tokens=raw["usage"]["total_tokens"],
            tool=selected["name"],
            actual_schema_valid=True,
            requested_tool_selected=selected["name"] == team.coding.REQUEST,
            executed=False,
        ),
        negative_controls=5,
        controller_allowed=True,
        task_inference_calls=0,
    )


if __name__ == "__main__":
    result = check()
    print("Verified", len(result["worker_replays"]), "pre-dispatch recoveries")
    if "--save" in sys.argv:
        path = ROOT / "artifacts/local-v333r1/transport-check.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(result, indent=2) + "\n")
