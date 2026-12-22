"""Screen historical data without moving labels or feedback into the online harness."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
ART = CODE / "artifacts"
OUT = ART / "local-v3564"


def historical():
    source = Path("runs/experience-v3563.jsonl")
    checksum = json.loads((ART / "local-v3563/history.json").read_text())["content_sha256"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != checksum:
        raise ValueError("changed historical inputs")
    ledger = []
    for line in source.read_text().splitlines():
        record = json.loads(line)
        assert record["contribution"] is None and record["novelty"] is None
        original = Path(record["source"]) / "timeline.json"
        if not original.is_file():
            match = False
        else:
            match = hashlib.sha256(original.read_bytes()).hexdigest() == record["timeline_hash"]
        actions = record["actions"]
        valid = match and any(a["tools"] and a["tree"] and a["member"] for a in actions)
        applied = any(i["applied"] and i["shown"] for i in record["transfers"])
        ledger.append(
            dict(
                source=record["source"],
                issue=record["issue"],
                origin=record["initial"]["origin"],
                timeline_verified=int(match),
                level="E1" if valid else "E0",
                outcome_known=int(record["outcome"]["code"] is not None),
                application_trace=int(applied),
                independent_provenance="unverified",
                use_for_policy=0,
            )
        )
    with (OUT / "quality.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(ledger[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(ledger)
    return dict(
        records=len(ledger),
        levels=Counter(r["level"] for r in ledger),
        application_traces=sum(r["application_trace"] for r in ledger),
        verified=sum(r["timeline_verified"] for r in ledger),
        e2=0,
        e3=0,
        e4=0,
        injected=0,
        old_sha256=checksum,
    )


def replay():
    with (ART / "local-v3562-snapshot/decisions.csv").open() as f:
        rows = [
            r for r in csv.DictReader(f) if r["stage"] == "update" and r["arm"].endswith("_356")
        ]
    result = {}
    for group in ("A2", "A3"):
        sample = [r for r in rows if r["arm"].startswith(group)]
        first = [r for r in sample if r["attempt"] == "1"]
        result[group] = dict(
            original_calls=len(sample),
            opportunities=len(first),
            omitted_retries=len(sample) - len(first),
            first_only=Counter(
                r["decision"] if r["status"] == "accepted" else "INVALID" for r in first
            ),
            retry_only_priority=sum(
                r["attempt"] == "2" and r["decision"] == "SET_SCHEDULE" for r in sample
            ),
            omitted_retry_tokens=sum(int(r["tokens"]) for r in sample if r["attempt"] == "2"),
        )
    return result


if __name__ == "__main__":
    report = dict(history=historical(), no_resample_mechanical_replay=replay())
    print(json.dumps(report, indent=2))
    (OUT / "screen.json").write_text(json.dumps(report, indent=2) + "\n")
