"""Paired fixed-trajectory progress replay and full-triplet cash admission control."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_osa_yield_v250 import PLAN, ROOT, VERSION, paired, LIMIT
from proworksim import software_osa_yield_v250 as policy
from proworksim.software_osa_coverage import Progress as Previous


def main():
    counts = {}
    base = paired.RUN / "generation/osa-coverage-fail12-v1/coverage"
    for f in sorted(base.glob("*/episode/boundary.json")):
        prior, new = Previous(), policy.Progress()
        reads = old_gaps = new_gaps = 0
        for step, event in enumerate(json.loads(f.read_bytes())["outcomes"], 1):
            prior.observe(step, event)
            new.observe(step, event)
            op = (event.get("decision") or {}).get("action")
            reads += int(op in policy.old.READS and prior.last_progress == step)
            old_gaps += int(step - prior.last_progress >= 5)
            new_gaps += int(step - new.last_progress >= 5)
            if op in policy.old.READS:
                assert new.last_progress != step
        counts[f.parents[1].name] = dict(
            opportunities=step,
            distinct_read_resets_removed=reads,
            old_gap_opportunities=old_gaps,
            new_gap_opportunities=new_gaps,
        )
    with TemporaryDirectory() as temp:
        live = paired.RUN
        try:
            paired.RUN = Path(temp)
            with paired.db() as db:
                db.execute(
                    "create table calls(id primary key,method,task,status,tokens,amount,usage)"
                )
            cap = PLAN["block_hold_nanoyuan"]
            assert not paired.admit_block("a", arms=3, version=VERSION, cap=cap - 1)
            assert paired.admit_block("a", arms=3, version=VERSION, cap=cap)
            assert not paired.admit_block("b", arms=3, version=VERSION, cap=cap)
            m = paired.Meter(
                dict(instance_id="a", index=0), "current", LIMIT, version=VERSION, cap=cap
            )
            m.reserve(m.slot, "x", 1000)
            m.http_error("x")
            with paired.db() as db:
                assert db.execute("select sum(amount) from calls").fetchone()[0] == cap
        finally:
            paired.RUN = live
    (ROOT / "artifacts" / VERSION / "progress-replay.json").write_text(
        json.dumps(counts, indent=2) + "\n"
    )
    print({k: sum(v[k] for v in counts.values()) for k in next(iter(counts.values()))})


if __name__ == "__main__":
    main()
