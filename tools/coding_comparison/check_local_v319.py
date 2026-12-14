"""Preflight both local decoders on archived inputs. No tools are executed."""

import sys
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v319 as policy

ART = local.ROOT / "artifacts/local-v319"


def check(key):
    policy.install(local)
    local.configure(key)
    models = local.request(key, "/v1/models")["data"]
    assert [(m["id"], m["max_model_len"]) for m in models] == [(local.model(key), local.WINDOW)]
    root = local.WEIGHTS / "generation/G-S/pydata__xarray-6599"
    records = [
        c for c in json.loads((root / "local-calls.json").read_bytes()) if c["role"] == "worker"
    ]
    trials = []
    for step in (12, 13, 19, 23, 30):
        record = records[step - 1]
        d = root / "episode/api" / record["request"]
        wire = json.loads((d / "http_request.raw").read_bytes())
        wire["max_tokens"] = 384
        payload = local.translate(key, wire)
        names = [t["function"]["name"] for t in payload["tools"]]
        assert len(names) == 31 and policy.RULE in payload["messages"][-1]["content"]
        n = local.estimate(key, wire)
        payload.update(return_token_ids=True)
        res = local.request(key, "/v1/chat/completions", payload)
        choice = res["choices"][0]
        calls = choice["message"].get("tool_calls") or []
        actual = [c["function"]["name"] for c in calls]
        import re

        raw = re.findall(
            r"<function=([^>\s]+)>",
            local.tokenizer(key).decode(choice["token_ids"], skip_special_tokens=False),
        )
        assert res["model"] == local.model(key) and res["usage"]["prompt_tokens"] <= n + 64
        trial = dict(
            step=step,
            request=record["request"],
            decoded=raw,
            parsed=actual,
            finish=choice["finish_reason"],
            usage=res["usage"],
            declared=len(actual) == 1 and actual[0] in names and raw == actual,
        )
        print(step, raw, actual, choice["finish_reason"], flush=True)
        trials.append(trial)
    local.dump(
        ART / ("replay-" + key + ".json"),
        dict(
            model=local.model(key),
            context=local.WINDOW,
            scope="v318 Granite prefixes; no tool execution",
            trials=trials,
        ),
    )
    if not all(t["declared"] for t in trials):
        raise ValueError("Unexpected tool selection")


if __name__ == "__main__":
    check(sys.argv[1])
