"""Replay the original interrupted public-test event and control its two public representations."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience25_v295 import GEN, ROOT
from proworksim.software_osa_events_v264 import Events


def check():
    path = (
        GEN.parent
        / "osa-original25-online-v299/OE/psf__requests-2317/episode/runtime/experience.jsonl"
    )
    with path.open() as stream:
        for line in stream:
            if '"tool_call"' not in line:
                continue
            entry = json.loads(line)
            v = entry["payload"]
            if entry["kind"] != "tool_call" or v["action"] != "run_tests":
                continue
            rec = v["response"]["result"].get("versioned_test") or {}
            groups = (rec.get("public_failure_summary") or {}).get("groups", [])
            if not groups or "selection_receipt_marker" not in groups[0]:
                continue
            outcome = dict(
                worker_id=entry["worker_id"],
                decision=dict(action=v["action"], arguments=v["arguments"]),
                response=v["response"],
            )
            gate = Events()
            got = gate.observe(19, outcome)
            assert (
                got["type"] == "verification"
                and "target" not in got
                and got["selection"] == rec["selection"]
                and got["report_id"] == groups[0]["report_id"]
            )
            assert gate.observe(20, outcome) is None
            named = deepcopy(outcome)
            other = dict(
                groups[0], node="tests/test_example.py::test_case", classification="regression"
            )
            named["response"]["result"]["versioned_test"]["public_failure_summary"][
                "groups"
            ].append(other)
            changed = Events().observe(19, named)
            assert changed["type"] == "regression" and changed["target"] == other["node"]
            return dict(
                original_report=got["report_id"],
                sequence=rec["test_sequence"],
                selection=got["selection"],
                control="named regression still fires",
                provider_calls=0,
            )
    raise ValueError("Missing recorded incident")


if __name__ == "__main__":
    print(check())
