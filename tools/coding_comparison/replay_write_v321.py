"""Reconstruct the risk of each previously failed write from its own pre-edit version."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from proworksim.software_team_v321 import hazards


def load(p):
    return json.loads(p.read_bytes())


def replay():
    root = Path(__file__).resolve().parents[2]
    audit = load(root / "artifacts/local-v320/single-pair-audit.json")
    result = []
    for task, case in audit["grading_review"].items():
        d = (
            root
            / "runs/coding-baselines-25-20261130/generation/osa-local-v320"
            / case["arm"]
            / task
        )
        calls = [x for x in load(d / "local-calls.json") if x["role"] == "worker"]
        edits = []
        for write in case["writes"]:
            c = calls[write["step"] - 1]
            ref = write["source"]
            versions = d / "episode/prepared/world/control/versions" / ref["object_id"]
            path = d / "episode/api" / c["request"]
            action = load(path / "http_response.raw")["choices"][0]["message"]["tool_calls"][0][
                "function"
            ]
            assert action["name"] == "write_file"
            args = json.loads(action["arguments"])
            before = load(
                versions / ("v" + str(int(ref["version_id"][1:]) - 1)) / "member_001.json"
            )["files"][args["path"]]
            pages = []
            for m in load(path / "http_request.raw")["messages"]:
                if m["role"] != "tool":
                    continue
                try:
                    body = json.loads(m["content"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(body, dict):
                    continue
                val = body.get("result") or {}
                if (
                    isinstance(val, dict)
                    and val.get("source_reference")
                    == dict(ref, version_id="v" + str(int(ref["version_id"][1:]) - 1))
                    and val.get("next_cursor")
                    and val.get("text")
                ):
                    pages.append(val["text"].rstrip().splitlines()[-1].lstrip("+-")[-64:])
            edits.append(
                dict(
                    step=write["step"],
                    before=len(before.splitlines()),
                    after=write["lines"],
                    warnings=hazards(args["path"], before, args["text"], pages),
                )
            )
        assert edits[0]["warnings"]
        result.append(dict(task=task, arm=case["arm"], historical_writes_in_isolation=edits))
    print(result)
    (root / "artifacts/local-v321/write-controls.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    replay()
