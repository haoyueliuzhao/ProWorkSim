"""Check both tokenizer actions and the real SDK. Scripted calls never contact a model."""

import sys
import json
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local


def test(key, *, submit=False, scenario=None):
    local.configure(key)
    import run_team_v315 as base
    from proworksim import software_team_v316 as team
    from check_context_v313 import fixture

    if scenario:
        team = scenario.team
    actor = team.Strategy(scenario.dynamic if scenario else False)
    spec = base.scope(base.TASKS[0])
    layer = local.runtime(base, actor, spec, key + "-K")
    fn, _ = layer.stream.runtime_generate(None, team_tokens=5000000)
    module = fn.__globals__["runtime"].first.M
    old = base.old
    stack = team.workflow(actor, spec, getattr(scenario,"arm","C"), 5_000_000)
    result = []

    def count(*args, **kw):
        return module.Backend(
            args[0],
            SimpleNamespace(group=key + "-K"),
            "cpu",
            args[3],
            None,
            set(),
            members=getattr(scenario, "members", ("member_001", "member_002")),
        )

    fake = SimpleNamespace(**{**vars(module), "Backend": count})

    def control(w, rt, root):
        if scenario:
            if hasattr(scenario, "control_dynamic"):
                return scenario.control_dynamic(w, rt, result, actor, root)
            return scenario.control(w, rt, result)
        for _ in range(4):
            rt.select_next()
            out = rt.step()
            assert out.get("response", {}).get("ok"), str(out)[:300]
        assert len(result) == 4 and len({x["member"] for x in result}) == 2
        if submit:
            for _ in range(2):
                rt.select_next()
                step = rt.step()
                assert step.get("response", {}).get("ok"), str(step)[:250]
                if w.protocol().get("terminal"):
                    break
            assert w.protocol().get("terminal") == "DELIVERED"
        return result

    def respond(member, payload):
        wire = payload["wire"]
        assert wire["model"] == local.model(key) and wire["max_tokens"] == local.OUTPUT
        n = local.estimate(key, wire)
        name = (
            "submit_integration"
            if submit and len(result) >= 4 and member == "member_001"
            else "list_files"
        )
        args = {}
        if scenario:
            name, args = scenario.action(member, wire)
        if submit:
            selected = {
                x["function"]["name"]: x["function"] for x in local.translate(key, wire)["tools"]
            }
            if name == "submit_integration":
                assert selected[name]["strict"] is True
        result.append(dict(member=member, tokens=n, tool=name))
        uid = uuid.uuid4().hex
        return dict(
            id=uid,
            model=wire["model"],
            object="chat.completion",
            created=0,
            choices=[
                dict(
                    index=0,
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            dict(
                                id=uid,
                                type="function",
                                function=dict(name=name, arguments=json.dumps(args)),
                            )
                        ],
                    ),
                )
            ],
            usage=dict(
                prompt_tokens=n,
                completion_tokens=25,
                total_tokens=n + 25,
                prompt_tokens_details=dict(cached_tokens=0),
            ),
        )

    with TemporaryDirectory() as tmp:
        old.bind(
            fixture.exercise,
            live=SimpleNamespace(M=fake, ROOT=old.ROOT, digest=fixture.live.digest),
            install=stack.install,
        )(
            Path(tmp),
            graph_control=control,
            recorded_response=respond,
            organization_id=getattr(scenario,"organization_id","FREE2"),
            execution_factory=stack.Execution,
        )
    assert local.estimate(key, base.start_wire(base.packet(base.SOURCE["rows"][0]))) < local.INPUT
    for name, (osa, worker) in local.ROUTES.items():
        assert local.role_model(name, "worker") == local.role_model(name, "condenser") == worker
        if osa:
            assert local.role_model(name, "opening") == local.role_model(name, "osa") == osa
    local.dump(
        local.ROOT / "artifacts" / local.VERSION / ("sdk-" + key + ".json"),
        dict(
            verification="scripted SDK no inference",
            model=local.model(key),
            window=local.WINDOW,
            output=local.OUTPUT,
            calls=result,
            submission_checked=submit,
        ),
    )
    print(result)


def live(key):
    """Real decoder/tool handshake on synthetic data. No editor or executor."""
    import json

    local.configure(key)
    names = local.request(key, "/v1/models")["data"]
    assert [(x["id"], x["max_model_len"]) for x in names] == [(local.model(key), local.WINDOW)]
    results = []
    with TemporaryDirectory() as tmp:
        d = Path(tmp)
        meter = local.Meter(dict(instance_id="handshake"), key + "-" + key, 20000, d)
        for action, role, fields in [
            ("list_files", "worker", {}),
            ("activate_organization", "osa", {"choice": "KEEP", "review": "next", "gap": "none"}),
            ("submit_integration", "worker", {}),
        ]:
            wire = dict(
                messages=[
                    dict(
                        role="system",
                        content="For this interface test call the requested function exactly once, without explanations.",
                    ),
                    dict(
                        role="user",
                        content="Call "
                        + action
                        + " with these exact arguments "
                        + json.dumps(fields),
                    ),
                ],
                max_tokens=256,
                tools=[
                    dict(
                        type="function",
                        function=dict(
                            name=action,
                            description="Record this simulated choice.",
                            parameters=dict(
                                type="object",
                                properties={k: dict(type="string") for k in fields},
                                required=list(fields),
                                additionalProperties=False,
                            ),
                        ),
                    )
                ],
            )
            n = local.estimate(key, wire)
            response = meter.call(wire, role, "member_001", d, n + 64)
            calls = response["choices"][0]["message"].get("tool_calls", [])
            ok = (
                len(calls) == 1
                and calls[0]["function"]["name"] == action
                and json.loads(calls[0]["function"]["arguments"]) == fields
            )
            results.append(
                dict(
                    action=action,
                    ok=ok,
                    parsed=[c["function"] for c in calls],
                    estimated=n,
                    actual=response["usage"]["prompt_tokens"],
                    output=response["usage"]["completion_tokens"],
                )
            )
    local.dump(
        local.ROOT / "artifacts" / local.VERSION / ("handshake-" + key + ".json"),
        dict(
            model=local.model(key),
            revision=local.MODELS[key]["revision"],
            simulated_tools=True,
            results=results,
        ),
    )
    print(results, flush=True)
    if not all(x["ok"] for x in results):
        raise ValueError("Failed handshake")


if __name__ == "__main__":
    (live if "live" in sys.argv else test)(sys.argv[1])
