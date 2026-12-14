"""Real long-context local tool test on inert synthetic data, without a workspace."""

import sys
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_local_v319 import ART, local, policy


def run(key, repeat=82000):
    policy.install(local)
    local.configure(key)
    wire = dict(
        messages=[
            dict(
                role="system",
                content="Interface qualification. Read the first record. Call the named tool once with its two exact values.",
            ),
            dict(
                role="user",
                content="First record: tool=record_probe, mark=receipt-319, count=271.\n"
                + " archive" * repeat
                + "\nUse the first record now.",
            ),
        ],
        tools=[
            dict(
                type="function",
                function=dict(
                    name="record_probe",
                    description="Return the original mark and count.",
                    parameters=dict(
                        type="object",
                        properties=dict(mark=dict(type="string"), count=dict(type="integer")),
                        required=["mark", "count"],
                        additionalProperties=False,
                    ),
                ),
            )
        ],
        max_tokens=512,
    )
    assert repeat <= local.estimate(key, wire) < local.INPUT - 64
    payload = local.translate(key, wire)
    payload["return_token_ids"] = True
    body = local.request(key, "/v1/chat/completions", payload)
    choice = body["choices"][0]
    calls = choice["message"].get("tool_calls") or []
    expected = {"mark": "receipt-319", "count": 271}
    ok = (
        len(calls) == 1
        and calls[0]["function"]["name"] == "record_probe"
        and json.loads(calls[0]["function"]["arguments"]) == expected
    )
    info = dict(
        model=body["model"],
        usage=body["usage"],
        exact=ok,
        mark_in_rendered_prefix="receipt-319"
        in local.tokenizer(key).decode(body["prompt_token_ids"][:1000]),
        parsed=[call["function"] for call in calls],
        scope="synthetic probe, no execution",
        finish=choice["finish_reason"],
    )
    print(info, flush=True)
    local.dump(ART / f"probe-{key}-{repeat}.json", info)
    assert body["model"] == local.model(key) and body["usage"]["prompt_tokens"] >= repeat and ok


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 82000)
