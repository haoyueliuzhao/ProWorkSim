"""Keep one retrievable card per observed executable topology; retain distinct contexts and counterobservations."""

from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, PANEL, digest, identity, read, save
from build_adaptation_libraries import DEST
from proworksim import software_adaptation_memory as memory

LIB = DEST / "topologies"


def distill(stage):
    sequence = read(DEST / (stage + ".json"))
    groups = defaultdict(list)
    for r in sequence["rules"].values():
        groups[tuple(r["operations"])].extend(r["observations"])
    store = memory.ExperienceStore(stage)
    for ops, obs in sorted(groups.items()):
        contexts = sorted({tuple(x["conditions"]) for x in obs})
        rid = identity([stage, ops])[:16]
        condition = sorted(set.union(*(set(c) for c in contexts)))
        if stage == "mapping":
            after = [v["after"] for v in obs]
            profile = dict(
                observed_team_sizes=sorted({len(g["members"]) for g in after}),
                observed_packages=sorted(
                    {sum(not p.get("children") for p in g["work"].values()) for g in after}
                ),
                observed_distinct_owners=sorted(
                    {
                        len({p.get("owner") for p in g["work"].values() if not p.get("children")})
                        for g in after
                    }
                ),
                independent_verifier_observed=any(
                    p.get("reviewer") and p.get("reviewer") != p.get("owner")
                    for g in after
                    for p in g["work"].values()
                ),
            )
        else:
            orders = [x["assignment"] for x in obs if x["assignment"]]
            profile = dict(
                observed_triggers=sorted({x["trigger"].get("type", "unknown") for x in obs}),
                orders_linked=len(orders),
                product_observed=sum(x["formed"] for x in orders),
                adoption_observed=sum(x["adopted"] for x in orders),
                verification_observed=sum(x["verified"] for x in orders),
                intended_handoff="Name the current producer, accessible product/version, recipient and verification path before allocating this work.",
            )
        advice = (
            "Retain the current organization when the present owner can execute the next verified step."
            if not ops
            else "Historical feasible operations: "
            + ", ".join(ops)
            + ". Compare the current project's matched evidence, permissions, version and costs before using any part of this composition."
        )
        store.apply(
            "ADD",
            rid,
            dict(
                source=obs[0]["source"],
                conditions=condition,
                level="E2",
                operations=list(ops),
                advice=advice,
                boundary="Cross-task benefit is unknown. A failed delivery is an observed counterexample to universal success, not evidence that the organization caused failure.",
            ),
        )
        row = store.rules[rid]
        row.update(
            contexts=[list(c) for c in contexts],
            profile=profile,
            observations=obs,
            source_tasks=sorted({x["task"] for x in obs}),
            counterobservations=[
                {"source": x["source"], "task": x["task"], "delivery": False}
                for x in obs
                if x["outcome"]["delivery"] is False
            ],
        )
    return store.export()


def retrieve(store, feat, *, legal=None):
    # Rank individual conditions, then deduplicate by action topology; unrelated conditions must not count as a combination.
    candidates = {}
    for rid, rule in store["rules"].items():
        for i, c in enumerate(rule["contexts"]):
            ident = rid + "." + str(i)
            candidates[ident] = {**rule, "id": ident, "conditions": c}
    ranked = memory.retrieve(
        dict(stage=store["stage"], rules=candidates), feat, legal=legal, limit=len(candidates)
    )
    selected = {}
    for card in ranked:
        key = card["id"].split(".")[0]
        if key not in selected:
            r = store["rules"][key]
            selected[key] = dict(
                **{**card, "id": key},
                profile=r["profile"],
                supporting_tasks=len(r["source_tasks"]),
                failed_delivery_observations=len(r["counterobservations"]),
            )
        if len(selected) == 2:
            break
    return list(selected.values())


def run():
    f = LIB / "freeze.json"
    if f.is_file():
        return
    stores = {s: distill(s) for s in ("mapping", "response")}
    for stage, st in stores.items():
        save(LIB / (stage + ".json"), st)
    panel = {}
    for r in read(PANEL / "intake.json")["rows"]:
        t = r["instance_id"]
        feat = memory.features(read(PANEL / "inputs" / (t + ".json")))
        cards = retrieve(stores["mapping"], feat)
        panel[t] = dict(features=feat, cards=[x["id"] for x in cards])
    save(
        LIB / "opening-retrieval.json",
        dict(
            rows=panel,
            different_ordered_lists=len({tuple(v["cards"]) for v in panel.values()}),
            different_unordered_lists=len({tuple(sorted(v["cards"])) for v in panel.values()}),
            compared_to_old=1,
            split="public opening dry-run only, no worker or outcome",
        ),
    )
    save(
        f,
        dict(
            versions={s: st["version"] for s, st in stores.items()},
            counts={s: len(st["rules"]) for s, st in stores.items()},
            raw_context_records=read(DEST / "freeze.json")["counts"],
            fitting_scope="discovery repositories only",
            implementation=digest(__file__),
            retriever=digest(Path(memory.__file__)),
        ),
    )


if __name__ == "__main__":
    run()
