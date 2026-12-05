"""Link each engineering episode to subsequent actual actions; publish levels without evidence promotion."""

from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_pattern_sites_v288 import OUT
from organization_learning_v280 import ROOT, identity, digest, read, save, rel
from proworksim import software_organization_pattern_index as idx
from proworksim.software_organization_evidence import project_action


def run():
    folder = OUT / "v287"
    reg = read(folder / "registry.json")
    bank = read(ROOT / reg["objects"])
    cases = bank["episodes"]
    grouped = defaultdict(list)
    facts = {}
    links = read(folder / "relations.json")
    for k, e in cases.items():
        p = ROOT / e["proposal_source"]
        ep = p.parent if e["stage"] == "opening" else p.parents[2]
        grouped[ep].append((k, e))
    for ep, items in grouped.items():
        f = ep / "boundary.json"
        data = read(f) if f.exists() else {}
        outcomes = data.get("outcomes", [])
        offset = data.get("opportunities", len(outcomes)) - len(outcomes)
        events = [project_action(o, offset + i) for i, o in enumerate(outcomes, 1)]
        h = digest(f) if data else None
        decisions = sorted(int(v.parent.name) for v in (ep / "decisions").glob("*/decision.json"))
        for key, e in items:
            rec = read(ROOT / e["proposal_source"])
            cut = rec.get("opportunity", 0)
            end = next((n for n in decisions if n > cut), data.get("opportunities", cut))
            part = [v for v in events if cut < v["step"] <= end]
            prod = e["expected"]["producer"]
            recipient = e["expected"]["receiver"]
            required, excludes, product = idx.FAMILIES[e["family"]]

            def acts(actor, logs):
                return [
                    dict(
                        step=x["step"],
                        tool=x["tool"],
                        id=x["origin"]["tool_call_id"],
                        receipt=x["origin"]["receipt_sha256"],
                        status=x["status"],
                        version=x.get("version"),
                    )
                    for x in logs
                    if actor and x["actor"] == actor
                ]

            facts[key] = dict(
                stage=e["stage"],
                dimensions=e["dimensions"],
                ordered_operations=e["operations"],
                observed_work=dict(
                    producer=prod,
                    consumer=recipient,
                    expected_actual=e["expected"]["artifact"],
                    producer_actions=acts(prod, part),
                    recipient_actions=acts(recipient, part),
                    prior_receiver_actions=acts(recipient, [v for v in events if v["step"] <= cut]),
                    cut=cut,
                    through=end,
                    original=rel(f) if data else None,
                    sha256=h,
                    coverage="Recorded contiguous run suffix, ends at next decision or episode boundary. Private beliefs unobserved.",
                ),
                empirical=e["actual"],
                hypothesis=dict(
                    precondition=required, exclusion=excludes, expected_product=product
                ),
                alternative_organization=e["observed_alternatives"],
                causal_effect="unknown",
            )
    multi = {k: p for k, p in bank["patterns"].items() if p["maturity"] == "multi_task_hypothesis"}
    single = {k: p["sources"] for k, p in bank["patterns"].items() if k not in multi}
    neg = {
        e["id"]
        for e in cases.values()
        if e["actual"]["formed"] is False or e["actual"]["verified"] is False
    }
    nonapp = {r["episode"] for r in links["semantic_exclusions"]}
    save(folder / "execution-lineage.json", facts)
    save(
        folder / "release.json",
        dict(
            registry=reg["revision"],
            L1=list(cases),
            L2=list(multi),
            single_task_groups=single,
            L3=[],
            counterexamples_to_unconditional_product=len(neg),
            semantic_match_unavailable=len(nonapp),
            unique_negative_or_inapplicable_episodes=len(neg | nonapp),
            next_action_witnesses=sum(
                bool(v["observed_work"]["producer_actions"]) for v in facts.values()
            ),
            reported_producers=sum(bool(v["observed_work"]["producer"]) for v in facts.values()),
            members_without_explicit_product_or_receiver=sum(
                not (e["expected"]["artifact"] and e["expected"]["receiver"])
                for e in cases.values()
            ),
            known_adoption=sum(e["actual"]["adopted"] is True for e in cases.values()),
            known_verification=sum(e["actual"]["verified"] is True for e in cases.values()),
            family_by_stage={
                stage: dict(Counter(p["family"] for p in multi.values() if p["stage"] == stage))
                for stage in ("opening", "response")
            },
            coverage=Counter(e["batch"] for e in cases.values()),
            artifacts=dict(
                lineage=digest(folder / "execution-lineage.json"),
                relations=digest(folder / "relations.json"),
            ),
            scope="Single-task clusters are retained as L1 groupings only; L2 requires at least two task IDs in the active training fold. No paired outcome for an L3 rule.",
        ),
    )


if __name__ == "__main__":
    run()
