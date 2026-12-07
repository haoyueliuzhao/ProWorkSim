"""Separate experience availability, actual presentation, task endpoints and provider usage."""

import json
from pathlib import Path
from report_v303 import summarize, ROOT

V = "osa-matched-experience-v304"
G = ROOT / "runs/coding-baselines-25-20261130/generation" / V
D = ROOT / "artifacts" / V


def report():
    result = summarize(V, "matched experience")
    for r in result["rows"]:
        folder = G / r["arm"] / r["task"]
        opening = folder / "opening.json"
        start = json.loads(opening.read_bytes()) if opening.exists() else {}
        events = folder / "experience.jsonl"
        records = (
            [json.loads(l) for l in events.read_text().splitlines()] if events.exists() else []
        )
        r.update(
            opening_cards=[c["id"] for c in start.get("shown", [])],
            opening_status=start.get("status"),
            midtask_assessments=len(records),
            midtask_presented=[[c["id"] for c in e["shown"]] for e in records],
            role="F0" if r["arm"] == "O0" else "FE",
        )
        if r["arm"] == "O0" and (r["opening_cards"] or any(r["midtask_presented"])):
            raise ValueError("Experience entered the no-card control")
    return result


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
