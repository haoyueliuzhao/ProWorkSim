"""Offline projection on unchanged v331 worker actions and decision menus."""

import sys
from pathlib import Path
import json
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_legacy_v331 as old
from proworksim import software_coding_surface as coding


def replay(folder):
    count = Counter()
    for row in old.read(folder / "local-calls.json"):
        if row["role"] != "worker":
            continue
        w = old.read(folder / "episode/api" / row["request"] / "http_request.raw")
        messages = w["messages"]
        for msg in messages:
            for call in msg.get("tool_calls") or []:
                fn = call["function"]
                if isinstance(fn["arguments"], str):
                    fn["arguments"] = json.loads(fn["arguments"])
        version = json.loads(messages[-1]["content"])["organization_context"][
            "organization_version"
        ]
        coding.clean_history(messages[:-1], version)
        for m in messages:
            raw = m.get("content")
            if m["role"] != "user" or not isinstance(raw, str) or not raw.startswith("{"):
                continue
            packet = coding.object_text(raw) or {}
            for part in (
                packet.get("observation", {}),
                packet.get("observation_delta", {}).get("changed", {}),
            ):
                assert not old.OMIT.intersection(part)
        count["requests"] += 1
        count["original_input"] += row["input_tokens"]
        tools = []
        for t in w["tools"]:
            fn = t["function"]
            if fn["name"] != "send_message":
                tools.append(t)
                continue
            for item in coding.declarations([t]):
                f = item["function"]
                if (
                    f["name"] == "send_message"
                    and not f["parameters"]["properties"]["recipient"]["enum"]
                ):
                    continue
                tools.append(item)
        w["tools"] = tools
        count["projected_input"] += old.calc(w)
    return count


if __name__ == "__main__":
    rows = {}
    for row in old.read(old.ART / "paired-mechanism.json")["rows"]:
        task = row["task"]
        rows[task] = replay(old.DATA / task)
        print(task, rows[task], flush=True)
    totals = sum(rows.values(), Counter())
    assert totals["requests"] == 968 and totals["original_input"] == 32286134
    (old.ROOT / "artifacts" / coding.VERSION / "projection.json").write_text(
        json.dumps(
            dict(
                scope="Frozen v331 actions. Only historical observation fields, work orders and peer/request schemas projected. Other prompts and choices unchanged.",
                totals=totals,
                by_task=rows,
            ),
            indent=2,
        )
        + "\n"
    )
