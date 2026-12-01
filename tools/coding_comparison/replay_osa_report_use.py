"""Read-only receipt reconciliation. Preserve generation, candidate locks and original observer events."""

from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
ART = ROOT / "artifacts/osa-evidence-v254"

sys.path.insert(0, str(ROOT / "src"))
from proworksim.software_report_use_v254_1 import ReportUse


def scan(ep, offset):
    events = [
        json.loads(line) for line in (ep / "coverage-lifecycle.jsonl").read_text().splitlines()
    ]
    activation = {
        e["decision_key"]: e["opportunity"]
        for e in events
        if e["status"] == "ACTIVATED" and "decision_key" in e
    }
    contracts = {e["decision_key"]: e for e in events if e["status"] == "PRODUCT_EXPECTED"}
    tracker = ReportUse()
    for step, o in enumerate(
        json.loads((ep / "boundary.json").read_bytes())["outcomes"], offset + 1
    ):
        tracker.observe(step, o, contracts, activation)
    return list(tracker.messages.values())


def main():
    results = {}
    for v, arm in [("osa-contract-v252", "coverage"), ("osa-evidence-v254", "v3")]:
        root = RUN / "generation" / v
        for ep in sorted((root / arm).glob("*/episode")):
            task = ep.parent.name
            offset = json.loads((root / "checkpoints" / task / "eligibility.json").read_bytes())[
                "coverage"
            ]["activity"]["step"]
            results[v + "/" + task] = scan(ep, offset)
    for v in ("osa-contract-v252", "osa-evidence-v254"):
        messages = [m for k, rows in results.items() if k.startswith(v + "/") for m in rows]
        print(
            v,
            len(messages),
            "read",
            sum(bool(m["reads"]) for m in messages),
            "used",
            sum(bool(m["uses"]) for m in messages),
            "accepted at same version",
            sum(bool(m["same_version_accepted"]) for m in messages),
        )
    (ART / "report-use-replay.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
