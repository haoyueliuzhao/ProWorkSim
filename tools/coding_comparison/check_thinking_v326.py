"""Validate v326 native Qwen thinking before the first task. No repository action is executed."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy
from report_local_v318 import usage

TOOL = dict(
    type="function",
    function=dict(
        name="submit_integration",
        description="A simulated marker. Calling this records a choice only.",
        parameters=dict(type="object", properties={}, required=[], additionalProperties=False),
    ),
)
WIRE = dict(
    messages=[
        dict(
            role="user",
            content="Check whether 19 times 23 is larger than 413. If so, call submit_integration with no arguments. This is an isolated tool parser test.",
        )
    ],
    tools=[TOOL],
    max_tokens=2048,
)


def trial(replica, folder):
    local.REPLICA = replica
    m = local.Meter(dict(instance_id="thinking_probe"), "Q-A", 8192, folder)
    estimate = local.estimate("Q", WIRE)
    response = m.call(WIRE, "worker", "member_001", folder, estimate + 64)
    choice = response["choices"][0]
    c = m.calls[0]
    message = choice["message"]
    assert "reasoning" not in message and "reasoning_content" not in message
    calls = message.get("tool_calls") or []
    ok = (
        len(calls) == 1
        and calls[0]["function"]["name"] == "submit_integration"
        and json.loads(calls[0]["function"]["arguments"]) == {}
        and choice["finish_reason"] == "tool_calls"
    )
    observed = bool(c.get("reasoning_present") or c.get("reasoning_tokens"))
    return dict(
        replica=replica,
        model=response["model"],
        enabled=c["thinking"],
        observed=observed,
        tool_ok=ok,
        summary=usage(m.calls),
        window=local.WINDOW,
        output_limit=local.OUTPUT,
    )


def offline():
    tok = local.tokenizer("Q")
    checks = {}
    for name, wire in [
        ("worker", WIRE),
        (
            "condenser",
            dict(messages=[dict(role="user", content="Summarize these events.")], max_tokens=256),
        ),
    ]:
        req = local.translate("Q", wire)
        assert req["chat_template_kwargs"]["enable_thinking"] is True and req["include_reasoning"]
        prompt = tok.apply_chat_template(
            req["messages"],
            tools=req.get("tools"),
            add_generation_prompt=True,
            tokenize=False,
            **req["chat_template_kwargs"],
        )
        assert prompt.endswith("<think>\n")
        checks[name] = local.estimate("Q", wire)
        assert checks[name] == len(tok.encode(prompt, add_special_tokens=False))

    def mock(key, path, payload):
        assert payload["chat_template_kwargs"] == dict(enable_thinking=True)
        assert payload["tool_choice"] == "required" and payload["tools"][0]["function"]["strict"]
        n = checks["worker"]
        return dict(
            id="synthetic",
            model=local.model(key),
            usage=dict(
                prompt_tokens=n,
                completion_tokens=21,
                total_tokens=n + 21,
                completion_tokens_details=dict(reasoning_tokens=10),
            ),
            choices=[
                dict(
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        reasoning="synthetic",
                        tool_calls=[
                            dict(index=0, function=dict(name="submit_integration", arguments="{}"))
                        ],
                    ),
                )
            ],
        )

    with TemporaryDirectory() as d, patch.object(local, "request", mock):
        result = trial(0, Path(d))
        assert result["tool_ok"] and result["observed"]
        assert result["summary"]["tokens"] == checks["worker"] + 21
        assert result["summary"]["reasoning_tokens"] == 10
        raw = json.loads(next(Path(d).glob("*/http_response.raw")).read_bytes())
        assert raw["usage"]["completion_tokens_details"]["reasoning_tokens"] == 10
    return dict(
        scope="CPU native templates, synthetic receipt only. No live inference.",
        template_tokens=checks,
        synthetic=result,
    )


def main():
    policy.install(local, 0, max_replicas=4)
    import peer_trial_v326 as repeat

    revision = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in repeat.FRACTIONS else None
    if revision:
        sys.argv.pop(1)
    local.VERSION = "local-" + revision if revision else "local-v326"
    local.ROUTES = {"Q-" + arm: (None, "Q") for arm in "ABCD"}
    local.WORK = repeat.folder(revision) if revision else local.WEIGHTS / "v326"
    local.configure("Q")
    if sys.argv[1:] == ["offline"]:
        doc = offline()
        print(doc)
        local.dump(local.ROOT / "artifacts" / local.VERSION / "thinking-template-check.json", doc)
    elif sys.argv[1] == "live":
        count = int(sys.argv[2])
        if not 1 <= count <= 4:
            raise ValueError("replica count")
        for idx in range(count):
            slot = repeat.physical_slot(revision, idx)
            folder = local.WORK / f"runtime-Q-{slot}" / "thinking-probe"
            folder.mkdir(mode=0o700)
            result = trial(idx, folder)
            local.dump(folder / "result.json", result)
            if not all(result[k] for k in ("enabled", "observed", "tool_ok")):
                raise RuntimeError(f"Replica {idx} failed thinking/tool handshake")
    else:
        raise ValueError("Expected offline or live")


if __name__ == "__main__":
    main()
