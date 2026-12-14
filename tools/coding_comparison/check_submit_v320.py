"""Replay prior attempts without running any tools. Separate empty signatures from intent."""

import sys
import json
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy

ART = local.ROOT / "artifacts/local-v320"
GEN = local.WEIGHTS / "v319/generation"


def read(p):
    return json.loads(p.read_bytes())


def cases():
    result = []
    for d in sorted(GEN.glob("?-S/*")):
        errors = {}
        calls = {}
        with (d / "episode/runtime/experience.jsonl").open() as fh:
            for line in fh:
                e = json.loads(line)
                a = e["payload"]
                if e["kind"] == "model_response":
                    calls[a["call_id"]] = a["service_completion_id"]
                if e["kind"] == "model_format_error":
                    errors[calls[a["call_id"]]] = a["parse_diagnostics"]["adapter_parser"][
                        "failure"
                    ].get("constraint")
        for c in read(d / "local-calls.json"):
            if c["role"] != "worker":
                continue
            path = d / "episode/api" / c["request"]
            resp = read(path / "http_response.raw")
            for t in resp["choices"][0]["message"].get("tool_calls") or []:
                fn = t["function"]
                if fn["name"] == "submit_integration":
                    result.append(
                        dict(
                            model=d.parent.name[0],
                            task=d.name,
                            request=c["request"],
                            fields=sorted(json.loads(fn["arguments"])),
                            error=errors.get(resp["id"]),
                            start=c["started"],
                            tokens=c["total_tokens"],
                        )
                    )
    result.sort(key=lambda x: x["start"])
    return result


def probe(key, replica):
    policy.install(local, replica)
    local.configure(key)
    tokenizer = local.tokenizer(key)
    (model,) = local.request(key, "/v1/models")["data"]
    assert model["id"] == local.model(key) and model["max_model_len"] == 131072
    records = read(ART / "rejections.json")
    matching = [c for c in records if c["model"] == key and c["error"] == "additionalProperties"]
    items = matching[replica::2] or matching[:1]
    trials = []
    for c in items:
        folder = GEN / (key + "-S") / c["task"] / "episode/api" / c["request"]
        original = read(folder / "http_request.raw")
        q = policy.prepare(original)
        q.update(max_tokens=192, return_token_ids=True)
        body = local.request(key, "/v1/chat/completions", q)
        choice = body["choices"][0]
        actions = choice["message"].get("tool_calls") or []
        names = [x["function"]["name"] for x in actions]
        submitted = names == ["submit_integration"]
        raw = tokenizer.decode(choice["token_ids"], skip_special_tokens=False)
        exact = (
            raw.count("<tool_call>") == 1
            and "<tool_call>\n<function=submit_integration>\n\n</function>\n</tool_call>" in raw
        )
        valid = (
            submitted
            and exact
            and choice["finish_reason"] == "tool_calls"
            and actions[0]["function"]["arguments"].strip() == "{}"
        )
        row = dict(
            task=c["task"],
            request=c["request"],
            selected=names,
            submitted=submitted,
            empty=valid,
            exact_tag=exact,
            finish=choice["finish_reason"],
            input=body["usage"]["prompt_tokens"],
            output=body["usage"]["completion_tokens"],
        )
        print(row, flush=True)
        trials.append(row)
        local.dump(
            ART / f"replay-{key}{replica}.json",
            dict(replica=replica, model=model["id"], trials=trials, execution=False),
        )
        if submitted and not valid:
            raise ValueError("Nonempty or truncated submission")


if __name__ == "__main__":
    if sys.argv[1:] == ["audit"]:
        rows = cases()
        local.dump(ART / "rejections.json", rows)
        print(len(rows), Counter((x["model"], tuple(x["fields"]), x["error"]) for x in rows))
    else:
        probe(sys.argv[1], int(sys.argv[2]))
