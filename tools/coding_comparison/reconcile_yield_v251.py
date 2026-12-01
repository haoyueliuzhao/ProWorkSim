"""Replay v250 frozen trajectories, compare window numerators and distinct receipt IDs."""

from collections import defaultdict
from pathlib import Path
import json
from proworksim import software_osa_contract_v251 as revised
from proworksim import software_osa_yield_v250 as recorded

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/osa-contract-v252"
pairs = json.loads((ROOT / "artifacts/osa-yield-v250/final-pairs.json").read_bytes())
events = defaultdict(set)
windows = defaultdict(int)
empty = reads = legacy_resets = new_resets = 0
for task, entry in pairs.items():
    ep = (
        ROOT
        / "runs/coding-baselines-25-20261130/generation/osa-yield-v250/coverage"
        / task
        / "episode"
    )
    raw = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
    prior, new = recorded.Progress(), revised.Progress()
    for step, outcome in enumerate(raw, 1):
        prior.observe(step, outcome)
        new.observe(step, outcome)
        if (outcome.get("decision") or {}).get("action") in recorded.old.READS:
            reads += 1
            legacy_resets += prior.last_progress == step
            new_resets += new.last_progress == step
    for row in entry["arms"]["coverage"]["changes"]:
        empty += not any(row[k] for k in ("messages", "tests", "patches"))
        for k, identifier, original in [
            ("messages", "seq", "message_sequence"),
            ("tests", "report", "report_id"),
        ]:
            windows[k] += bool(row[k])
            for e in row[k]:
                assert raw[e["step"] - 1]["response"]["result"][original] == e[identifier]
                events[k].add((task, e[identifier]))
f = ART / "v251-reconciliation.json"
result = json.loads(f.read_bytes())
result.update(
    windows=dict(windows),
    unique_raw_events={k: len(v) for k, v in events.items()},
    windows_without_message_test_patch=empty,
    read_attempts_in_coverage_branches=reads,
    v250_effective_timer_resets_by_read=legacy_resets,
    v251_effective_timer_resets_by_read=new_resets,
)
f.write_text(json.dumps(result, indent=2) + "\n")
print(result)
