"""Native S. Only model transport, allowance and final diff export belong to the harness."""

from hashlib import sha256
import time
from types import SimpleNamespace
import json

METHOD = "OpenHands-Single"


def wire_request(local, params):
    wire = dict(params)
    wire["max_tokens"] = min(local.OUTPUT, wire.get("max_tokens") or local.OUTPUT)
    if not wire.get("tools"):
        wire.pop("tools", None)
    return wire


def generate(local, row, group, revision, root, limit, issue):
    from run_verified25 import episode

    iid = row["instance_id"]
    if not group.endswith("-S"):
        raise ValueError("Native solo arm only")
    key = local.role_model(group, "worker")
    ep = root / "episode"
    ep.mkdir(parents=True, exist_ok=False)
    local.dump(
        root / "started.json", dict(time=time.time(), group=group, task=iid, framework=METHOD)
    )
    meter = local.Meter(row, group, limit, root)
    task = dict(
        instance_id=iid,
        problem_statement=issue,
        local_model=local.model(key),
        input_limit=local.INPUT,
        output_limit=local.OUTPUT,
    )
    status = dict(
        instance_id=iid,
        condition=group,
        framework=METHOD,
        status="technical_unknown",
        opening_tokens=0,
    )

    def complete(params):
        wire = wire_request(local, params)
        n = local.estimate(key, wire, native=True)
        if n > local.INPUT:
            raise ValueError("Native request exceeded the input limit")
        space = min(limit - meter.tokens, local.WINDOW) - n - 64
        if space <= 0:
            return dict(local_budget_boundary=True)
        wire["max_tokens"] = min(space, wire["max_tokens"])
        role = "worker" if wire.get("tools") else "condenser"
        return meter.call(wire, role, "member_001", ep / "api", n + 64, native=True)

    try:
        result = episode(
            iid,
            METHOD,
            revision,
            local_run=SimpleNamespace(
                folder=root,
                task=task,
                image=row["actor_image"],
                head=row["actor_head"],
                tree=row["base_tree"],
                complete=complete,
            ),
        )
        if result != "candidate_locked":
            raise RuntimeError(result)
        pred = json.loads((root / "prediction.json").read_bytes())
        end = json.loads((root / "termination.json").read_bytes())
        if end["before"]["head"] != row["actor_head"]:
            raise ValueError("Unexpected initial Git revision")
        patch = pred["model_patch"].encode("utf8", "surrogateescape")
        if end["execution_status"] not in {"finished", "stuck", "budget_boundary"}:
            raise ValueError("Unrecognized SDK terminal state")
        status.update(
            status="closed",
            termination=end["execution_status"],
            patch=sha256(patch).hexdigest(),
            tree=end["after"]["tree"],
        )
    except Exception as exc:
        status["error"] = repr(exc)
    status.update(logical_tokens=meter.tokens, finished=time.time())
    local.dump(root / "generation-status.json", status)
    return status


def grade(folder, status, invoke):
    """Native finish and project submission have different semantics."""
    iid = status["instance_id"]
    group = status["condition"]
    if not group.endswith("-S") or folder.name != iid or status["framework"] != METHOD:
        raise ValueError("Foreign candidate")
    pred = json.loads((folder / "prediction.json").read_bytes())
    patch = pred["model_patch"].encode("utf8", "surrogateescape")
    if (
        pred["instance_id"] != iid
        or pred["model_name_or_path"] != METHOD
        or sha256(patch).hexdigest() != status["patch"]
    ):
        raise ValueError("Native candidate changed after export")
    result = invoke(iid, group)
    endpoints = dict(
        framework=METHOD,
        code=dict(**result, tree=status["tree"], patch=status["patch"], empty=not patch.strip()),
        delivery=dict(resolved=None, status="not_applicable"),
        native_stop=status["termination"],
    )
    (folder / "endpoints.json").write_text(json.dumps(endpoints, indent=2) + "\n")
