"""Independent one-call feedback probe. Original correction payload, no change to ongoing jobs."""

from pathlib import Path
import os
import sys
import json
from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.model import Local  # noqa: E402

ERROR = "KEEP and ABSTAIN must each be sent alone. To change only scheduling, send SET_SCHEDULE alone, without KEEP. Only CHANGE_STRUCTURE plus SET_SCHEDULE may be combined."


def main():
    os.umask(0o077)
    folder = ROOT / "runs/local-v354a"
    matches = []
    for f in folder.glob("generation/prefix/*/G11/calls/OSA/*/request.json"):
        req = json.loads(f.read_bytes())
        payload = json.loads(req["messages"][1]["content"])
        if payload.get("correction", {}).get("error") == "invalid combination of operations":
            matches.append((f, req, payload))
    ((p, r, state),) = matches
    assert {x["name"] for x in state["correction"]["previous"]} == {"SET_SCHEDULE", "KEEP"}
    side = ROOT / "runs/v354-combo-probe"
    sock = folder / "runtime-Q-2/inference.sock"
    assert sock.is_socket() and not (folder / "summary.json").exists()
    side.mkdir(mode=0o700)
    llm = Local(sock, side, state["remaining"], r["model"], r["seed"])
    llm.audit_contract = True
    original = json.loads(p.with_name("response.json").read_bytes())
    state["correction"]["error"] = ERROR
    r["messages"][1]["content"] = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    reply = llm("OSA", {k: r[k] for k in ("messages", "tools", "tool_choice", "max_tokens")})
    fn = [x["function"] for x in reply["choices"][0]["message"].get("tool_calls") or []]
    ok = False
    if len(fn) == 1 and fn[0]["name"] == "SET_SCHEDULE":
        data = json.loads(fn[0]["arguments"])
        spec = next(
            x["function"]["parameters"]
            for x in r["tools"]
            if x["function"]["name"] == "SET_SCHEDULE"
        )
        ok = Draft7Validator(spec).is_valid(data) and data == json.loads(
            next(
                x["arguments"]
                for x in state["correction"]["previous"]
                if x["name"] == "SET_SCHEDULE"
            )
        )
    print(
        json.dumps(
            dict(
                previous_request=original["id"],
                new_request=reply["id"],
                change=ERROR,
                tools=fn,
                preserves_schedule_alone=ok,
                tokens=reply["usage"]["total_tokens"],
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
