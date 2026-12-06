"""Freeze the revised OSA single-arm rerun against the original v295 panel."""

from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_experience_v296 import cases
from prepare_experience25_v295 import (
    DEST as PRIOR,
    GEN as PRIOR_GEN,
    ROOT,
    read,
    freeze_file,
    identity,
    digest,
)


def freeze():
    name = "osa-original25-online-v297"
    dest = ROOT / "artifacts" / name
    (PRIOR_GEN.parent / name).mkdir(exist_ok=True)
    file = dest / "protocol.json"
    if file.exists():
        return read(file)
    old = read(PRIOR / "protocol.json")
    rows = old["rows"]
    if len(rows) != 25 or [r["instance_id"] for r in rows] != old["pilot"]:
        raise ValueError("Panel or ordering changed")
    for row in rows:
        packet = read(PRIOR / "inputs" / (row["instance_id"] + ".json"))
        if (
            identity(packet) != row["input_sha256"]
            or digest(row["configuration"]["path"]) != row["configuration"]["sha256"]
        ):
            raise ValueError(
                f"Public input or execution configuration changed: {row['instance_id']}"
            )
    bank = cases()
    bank_path = dest / "experience-cases.json"
    freeze_file(bank_path, bank)
    with sqlite3.connect(f"file:{ROOT / old['ledger']}?mode=ro", uri=True) as db:
        amounts = dict(db.execute("SELECT status, sum(amount) FROM calls GROUP BY status"))
    cap = old["cash_ceiling"] + 30_000_000_000
    paid, held = amounts.get("settled", 0), amounts.get("pending", 0)
    sources = [
        PRIOR / "protocol.json",
        PRIOR / "results.json",
        ROOT / "artifacts/osa-opening-experience-v296/offline.json",
        Path(__file__),
        Path(__file__).with_name("run_experience25_v295.py"),
        Path(__file__).with_name("organization_experience_v296.py"),
    ]
    plan = dict(
        version=name,
        rows=rows,
        pilot=old["pilot"],
        arms=["OE"],
        team_tokens=old["team_tokens"],
        ledger=old["ledger"],
        prior_ceiling=old["cash_ceiling"],
        authorized_increment_nano=30_000_000_000,
        cash_ceiling=cap,
        opening_paid=paid,
        opening_pending=held,
        starting_available_nano=cap - paid - held,
        v296_revision="7f724128b4a0b9d008d5782af387cc1f90deadd1",
        experience_bank_sha256=old["experience_bank_sha256"],
        frozen_case_bank=str(bank_path.relative_to(ROOT)),
        frozen_case_identity=identity(bank),
        source_digests={str(p.relative_to(ROOT)): digest(p) for p in sources},
        policy="DeepSeek Flash nonthinking, two initial workers and optional funded third. Single experienced OSA arm, at most one cross-repository card per request; 5M shared input and output per fresh attempt. No within-batch updates.",
        estimand="All 25 registered tasks once. Historical v295 only; independent stochastic draws, no contemporaneous causal control. Report paired code and legal delivery, fallback by phase, card presentation and agreement, actual tokens and cost.",
        schedule="Six concurrent generation slots and two separate scoring slots, as v295. Shared ledger enforces original cumulative ceiling plus authorized 30 yuan at physical request admission; preserve all started identities and costs.",
    )
    freeze_file(file, plan)
    return plan


if __name__ == "__main__":
    p = freeze()
    print(len(p["rows"]), p["starting_available_nano"] / 1e9)
