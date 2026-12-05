"""Render reviewed alternatives for the next experiment. No paid dispatch or experience promotion."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_response_retrieval_v284 as trial
from organization_learning_v280 import ROOT, read, save, digest
from review_response_retrieval_v284 import decode

CHECKS = (
    "Can the current team advance without a change?",
    "Has someone already produced this result?",
    "Which independent source, test or artifact will add information?",
    "Can the producer and recipient act within permissions and budget?",
    "What new dependency, duplication or coordination cost would arise?",
    "Who retains verification and final delivery?",
)


def render(r, card):
    facts = [o for o in r["observations"]]

    def observed(field):
        return dict(
            Counter(
                "unknown"
                if o["observed_outcome"].get(field) is None
                else str(o["observed_outcome"][field]).lower()
                for o in facts
            )
        )

    base = dict(
        operations=card["L1"]["operations"],
        observed_source_count=len(facts),
        actual_formation=observed("formed"),
        actual_adoption=observed("adopted"),
        same_version_verified=observed("verified"),
        note="Observations may come from the same task. Final delivery does not establish that this action caused the outcome.",
    )
    conditional = dict(
        facts=base,
        mechanism_hypothesis=card["L2"],
        applicable=card["L3"]["applies_if"],
        counterexample=card["L3"]["exclude_if"],
        requested_result="Specify a distinct, evidence-bearing result the present organization lacks.",
        consumer="Identify the actual recipient and the authorized route to the same artifact or version.",
        verification="Identify a concrete same-version check and an observable consequence of adoption.",
        prior_knowledge="Use only evidenced prior action or presentation; understanding is unobserved.",
        effect=r["effect"],
        review_status=card["lifecycle"],
    )
    return dict(factual=base, conditional=conditional)


def run():
    p = read(trial.PLAN)
    records = trial.eng.memory.load(trial.eng.LIBRARY, p["library"])
    cards = read(trial.OUT / "catalogue.json")
    directory = ROOT / "artifacts/osa-response-expression-v285"
    forms = {k: render(records[k], c) for k, c in cards.items()}
    save(directory / "frozen-expressions.json", dict(library=p["library"], cards=forms))
    result = read(trial.OUT / "results.json")
    confirm = read(trial.OUT / "task-disjoint-confirmation/result.json")
    save(
        directory / "admission.json",
        dict(
            authoritative_v284_gate=result["gate"],
            formal_checks=result["protocol_gates"],
            diagnostic_revised_recall=confirm["revised"]["recall"],
            diagnostic_context_agreement=confirm["contextual_agreement"]["agreement"],
            planned_sites=24,
            min_repositories=8,
            distinct_states_from_v284=True,
            conditions=dict(
                A="no cards",
                B="factual only",
                C="conditional with counterexample",
                D="C plus one revision using the six checks",
            ),
            self_check=list(CHECKS),
            max_revisions=1,
            launched=0,
            paid_calls=0,
            source=digest(trial.OUT / "results.json"),
            working_status="awaiting_retrieval_and_applicability"
            if not result["gate"]
            else "ready_to_select_independent_sites",
            endpoints="Tie the proposed evidence, independent work, recipient, permission, cost and future delivery to the fixed state. Only v287 measures actual execution.",
        ),
    )
    # Preserve original misformatted judgments; recover only uniquely separable read-only ballots.
    recovered = []
    for f in (trial.OUT / "decisions/R2").glob("*.json"):
        v = read(f)
        if v["selected"] and v["applicability"] is None:
            schema = trial.ref_schema(v["selected"])
            vals = decode("understand-R2", v["site"], schema)
            recovered.append(
                dict(
                    site=v["site"],
                    original_context_assessment=None,
                    original_cards_shown=v["selected"],
                    recovered_offline=vals,
                )
            )
    save(
        trial.OUT / "applicability-channel-audit.json",
        dict(rows=recovered, paid_calls=0, original_scores_unchanged=True),
    )


if __name__ == "__main__":
    run()
