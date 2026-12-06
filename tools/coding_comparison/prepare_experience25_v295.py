"""Freeze the original Verified panel and construct opening inputs from its original public trees."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import fcntl
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_pilot_v294 import (
    ROOT,
    BANK,
    TEAM,
    cases,
    cards,
    digest,
    freeze_file,
    identity,
    opening,
    read,
)
from prepare_initial_panel_v266 import source_packet
from initial_budget_v266 import db

V = "osa-original25-experience-v295"
DEST = ROOT / "artifacts" / V
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / V
PLAN = DEST / "protocol.json"
PANEL = ROOT / "artifacts/coding-baselines-25-20261130/panel.json"
OLD = ROOT / "artifacts/osa-full25-v265"
PILOT = ROOT / "artifacts/osa-task-evolution-v294"


def prepare():
    DEST.mkdir(parents=True, exist_ok=True)
    GEN.mkdir(parents=True, exist_ok=True)
    with (GEN / "prepare.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if PLAN.exists():
            return read(PLAN)
        base = read(PANEL)["rows"]
        previous = read(OLD / "protocol.json")["rows"]
        if len(base) != 25 or len({r["instance_id"] for r in base}) != 25:
            raise ValueError("Original 25 task identities required")

        def one(pair):
            chosen, r = pair
            if any(r[k] != v for k, v in chosen.items()):
                raise ValueError("Original panel identity changed")
            cfgfile = Path(r["configuration"]["path"])
            if digest(cfgfile) != r["configuration"]["sha256"]:
                raise ValueError("Changed actor configuration")
            cfg = read(cfgfile)
            m = read(cfg["scorer_request_base"]["baseline_mapping"]["path"])
            t = cfg["public_task"]
            if not (
                m["actor_tree_equals_official_tree"]
                and m["dataset_base"] == r["base_commit"] == t["base_commit"]
                and cfg["public_test_entry"]["admitted"]
                and not cfg["hidden_material_in_actor_payload"]
                and all(
                    q["exact_public_quote"] in t["problem_statement"] for q in r["requirements"]
                )
            ):
                raise ValueError("Unverified source, public obligation or environment")
            row = dict(
                r,
                benchmark="Verified",
                exposure="one",
                actor_image=m["actor_image_id"],
                actor_head=m["actor_head"],
                base_tree=m["actor_tree"],
            )
            receipt = source_packet(
                row, generation=GEN, artifacts=GEN, container_label="proworksim.v295.intake"
            )
            pk = read(GEN / "inputs" / (r["instance_id"] + ".json"))
            pk["candidate_member"] = dict(
                id=opening.C,
                active=False,
                eligible=True,
                conditions="distinct executable work, a receiver, a funded turn and an exit condition",
            )
            opening.compile_plan(pk, opening.fixed(pk))
            bank = cases()
            shown = cards(bank, "opening", pk, pk["repo"])[:1]
            assert all(
                any(x["id"] == c["id"] and x["repo"] != r["repo"] for x in bank) for c in shown
            )
            freeze_file(DEST / "inputs" / (r["instance_id"] + ".json"), pk)
            return dict(row, input_sha256=identity(pk), source_receipt=receipt)

        with ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(one, zip(base, previous, strict=True)))
        old = read(PILOT / "protocol.json")
        cap = old["cash_ceiling"]
        with db(ROOT / old["ledger"]) as c:
            used, held = c.execute(
                "select coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls"
            ).fetchone()
        if held or used >= cap:
            raise ValueError("Opening cash position not reconciled")
        data = dict(
            version=V,
            rows=rows,
            pilot=[r["instance_id"] for r in rows],
            arms=["OE"],
            ledger=old["ledger"],
            cash_ceiling=cap,
            opening_paid=used,
            inherited_available_nano=cap - used,
            team_tokens=TEAM,
            experience_bank_sha256=digest(BANK),
            sources={
                str(f.relative_to(ROOT)): digest(f)
                for f in [PANEL, OLD / "protocol.json", OLD / "results.json", BANK]
            },
            contrast="One fresh OE run per original task. No concurrent no-experience arm, K, forks, repeats or replacement. v265 single scheduled run used only for paired historical description; past repeated best-of never enters the primary comparison.",
            conditions="DeepSeek Flash nonthinking, native managed two-worker start, third member eligible, 5M shared opening + OSA + Worker, at most the first eligible cross-repository card per opening/decision; no intra-batch learning.",
            outcomes="All 25 planned. Official final code and last legal delivery separately; technical or budget unknown retained. Compare same-task flips, fees, tokens, positive and negative changes in both endpoints.",
            cash="Same shared cash ceiling as v294, no increase. Physical concurrent reservations checked atomically. When tight, reduce simultaneous starts; hard ceiling still applies to each physical call.",
        )
        freeze_file(PLAN, data)
        return data


if __name__ == "__main__":
    p = prepare()
    print(len(p["rows"]), p["inherited_available_nano"] / 1e9, flush=True)
