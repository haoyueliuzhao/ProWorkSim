"""Replay legacy raw terminal feedback, without re-running commands or grading."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.evidence import check_result, terminal_blocker


def replay():
    plan = json.loads((ROOT / "artifacts/local-v341r3/protocol.json").read_text())
    entry = plan["public_launcher"]
    results = []
    for iid, arm in plan["jobs"]:
        folder = ROOT / "runs" / plan["run"] / "generation" / arm / iid
        seen = {}
        commands = {}
        for f in (folder / "calls").glob("*/*/response.json"):
            m = f.parents[1].name
            q = json.loads(f.with_name("request.json").read_text())
            for msg in q["messages"]:
                if msg["role"] == "tool":
                    text = msg["content"]
                    seen[m, msg["tool_call_id"]] = (
                        text if isinstance(text, str) else "".join(v.get("text", "") for v in text)
                    )
            r = json.loads(f.read_text())
            for c in r["choices"][0]["message"].get("tool_calls") or []:
                fn = c["function"]
                if fn["name"] == "terminal":
                    cmd = json.loads(fn["arguments"]).get("command", "")
                    if "tests/runtests.py" in cmd:
                        commands[r["id"]] = ((m, c["id"]), cmd)
        for e in json.loads((folder / "timeline.json").read_text()):
            for rid in e.get("requests", []):
                if rid not in commands:
                    continue
                key, cmd = commands[rid]
                obs = dict(output_tail=seen[key][-3000:], exit_code=e["exit_codes"][0])
                tree = e["project_version"]
                before = check_result(cmd, obs, tree, tree, entry)
                after = terminal_blocker(before, cmd, obs, entry)
                results.append(
                    dict(
                        arm=arm,
                        event=e["event_id"],
                        member=key[0],
                        before=before["status"],
                        after=after["status"],
                    )
                )
    assert len(results) == 12 and all(x["after"] not in ("passed", "failed") for x in results)
    return results


if __name__ == "__main__":
    rows = replay()
    print([(x["event"], x["after"]) for x in rows])
    (ROOT / "artifacts/local-v342/replay.json").write_text(json.dumps(rows, indent=2) + "\n")
