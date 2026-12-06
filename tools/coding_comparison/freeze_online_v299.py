"""Register the v298 contract retest on the frozen v297 inputs and bank."""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience25_v295 import ROOT, GEN, DEST as INPUTS, read, identity, digest, freeze_file

V = "osa-original25-online-v299"
PREVIOUS = ROOT / "artifacts/osa-original25-online-v297"


def freeze():
    dest = ROOT / "artifacts" / V / "protocol.json"
    if dest.exists():
        return read(dest)
    previous = read(PREVIOUS / "protocol.json")
    results = read(PREVIOUS / "results.json")
    rows = previous["rows"]
    ids = [r["instance_id"] for r in rows]
    assert len(set(ids)) == len(ids) == 25 and ids == previous["pilot"] == [
        r["task"] for r in results["rows"]
    ]
    for r in rows:
        assert (
            identity(read(INPUTS / "inputs" / (r["instance_id"] + ".json"))) == r["input_sha256"]
            and digest(r["configuration"]["path"]) == r["configuration"]["sha256"]
        )
    assert identity(read(ROOT / previous["frozen_case_bank"])) == previous["frozen_case_identity"]
    # Cost and duration are scheduling inputs only. Every registered task is retained.
    old = GEN.parent / PREVIOUS.name / "OE"
    seconds = {
        t: read(old / t / "generation-status.json")["finished"]
        - read(old / t / "started.json")["time"]
        for t in ids
    }
    order = sorted(ids, key=lambda t: -seconds[t])
    costs = {
        r["task"]: (r["usage"]["settled"]["nano_yuan"] * 11 + 9) // 10 for r in results["rows"]
    }
    with sqlite3.connect(f"file:{ROOT / previous['ledger']}?mode=ro", uri=True) as db:
        amounts = dict(db.execute("select status,sum(amount) from calls group by status"))
    paid, held = amounts["settled"], amounts.get("pending", 0)
    cap = previous["cash_ceiling"] + 110_000_000_000
    sources = [
        PREVIOUS / "protocol.json",
        PREVIOUS / "results.json",
        ROOT / "artifacts/osa-contract-repairs-v298/offline.json",
        Path(__file__),
        Path(__file__).with_name("run_experience25_v295.py"),
    ]
    plan = dict(
        version=V,
        baseline=PREVIOUS.name,
        rows=rows,
        pilot=ids,
        arms=["OE"],
        team_tokens=previous["team_tokens"],
        ledger=previous["ledger"],
        prior_ceiling=previous["cash_ceiling"],
        authorized_increment_nano=110_000_000_000,
        cash_ceiling=cap,
        opening_paid=paid,
        opening_pending=held,
        starting_available_nano=cap - paid - held,
        frozen_case_bank=previous["frozen_case_bank"],
        frozen_case_identity=previous["frozen_case_identity"],
        experience_bank_sha256=previous["experience_bank_sha256"],
        contract_revision="d037a7493cfb449ec9178c226c6ddd99ba83d701",
        source_digests={str(f.relative_to(ROOT)): digest(f) for f in sources},
        dispatch=dict(
            generation=25,
            grading=4,
            start_width=4,
            start_seconds=10,
            order=order,
            estimated_nano=costs,
        ),
        policy=previous["policy"],
        estimand="One fresh v298-policy run per task, paired descriptive comparison to v297. Record structural opening completeness and compilation, submission intent, schema rejection, execution refusal, accepted submission, official endpoints, tokens and fees.",
        schedule="Longest previous elapsed generation first; widen by four task slots every ten seconds to 25, four asynchronous scoring workers. Soft concurrency estimates use prior settled task costs plus 10% net of spent and pending; physical calls share the atomic hard cash ceiling. No automatic resampling.",
    )
    (GEN.parent / V).mkdir(parents=True, exist_ok=True)
    freeze_file(dest, plan)
    return plan


if __name__ == "__main__":
    p = freeze()
    print(len(p["rows"]), p["starting_available_nano"] / 1e9, p["dispatch"]["generation"])
