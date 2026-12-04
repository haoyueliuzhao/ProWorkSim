"""Re-adjudicate the exact archived extractor answers without looking at new task scores."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
from validate_experience_v274 import ART as OLD, state_for
from proworksim import software_organization_experience as exp

ART = ROOT / "artifacts/osa-experience-v274-1"


def review():
    corpus = read(OLD / "evidence.json")
    sources = {c["ref"]: c for c in corpus["records"]}
    cases = []
    lib = exp.Library(sources)
    for family in exp.FAMILIES:
        x = read(OLD / "extraction" / (family + ".json"))
        proposals = [(v, True) for v in x["accepted"]] + [
            (v["proposal"], False) for v in x["rejected"]
        ]
        for candidate, old in proposals:
            record = dict(family=family, previously_accepted=old)
            try:
                r = exp.vetted(dict(candidate, family=family), sources)
                ops = exp.ADVICE[r["advice"]][1]
                exposures = [
                    c
                    for c in (sources[s] for s in r["sources"])
                    if (
                        "recorded_keep" in c["facts"]
                        if r["advice"] == "keep"
                        else set(ops) <= set(c["operations"])
                    )
                ]
                record.update(
                    result="supported_observation",
                    id=r["id"],
                    source_count=len(r["sources"]),
                    advice_also_observed=len(exposures),
                    operation_match_is_not_causation=True,
                )
                lib.apply(dict(change="UPVOTE" if r["id"] in lib.rules else "ADD", rule=r))
            except ValueError as e:
                record.update(
                    result="source_mismatch", reason=str(e), references=candidate["sources"]
                )
            cases.append(record)
    empirical = {c["id"] for c in cases if c.get("advice_also_observed", 0) > 0}
    # A historically observed problem can motivate untried advice. Keep it for reflection,
    # but do not present it as experience in the next worker experiment.
    for key, r in list(lib.rules.items()):
        if key not in empirical:
            lib.apply(dict(change="DEPRECATE", target=key, rule=r))
    checks = []
    for key in read(OLD / "protocol.json")["replay"]:
        case = sources[key]
        state, _, _ = state_for(case)
        cards = lib.retrieve(state, opening=case["phase"] == "opening", validate_resources=True)
        no_cash = {
            **state,
            "team_tokens": 0,
            "resources": {**state.get("resources", {}), "available_tokens": 0},
        }
        assert not lib.retrieve(
            no_cash, opening=case["phase"] == "opening", validate_resources=True
        )
        checks.append(dict(snapshot=key, task=case["task"], eligible=[c["rule_id"] for c in cards]))
    # Operation-log roundtrip and negative controls against unrelated support and premature reflection.
    rebuilt = exp.Library(sources, lib.events)
    assert rebuilt.digest == lib.digest and rebuilt.rules == lib.rules
    branch = exp.Library(sources, lib.events)
    rule = next(iter(branch.rules.values()))
    for kind in ("EDIT", "UPVOTE", "DOWNVOTE", "CONTRADICT", "DEPRECATE"):
        branch.apply(dict(change=kind, target=rule["id"], rule=rule))
    assert not branch.rules[rule["id"]]["active"] and branch.rules[rule["id"]]["counter"]
    try:
        branch.apply(
            dict(
                change="UPVOTE",
                target=rule["id"],
                rule={**rule, "advice": "scope" if rule["advice"] != "scope" else "keep"},
            )
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Unrelated rule voted into another rule")
    good = dict(
        shown=[rule["id"]],
        cited=True,
        direction_matched=True,
        decision_receipt="cpu-decision",
        activation_receipt="cpu-activation",
    )
    assert (
        exp.post_task_reflection(rule, good, closed=False, matched_facts=["verified", "adopted"])
        is None
    )
    assert (
        exp.post_task_reflection(rule, good, closed=True, matched_facts=["verified", "adopted"])[
            "change"
        ]
        == "UPVOTE"
    )
    assert (
        exp.post_task_reflection(rule, good, closed=True, matched_facts=["tracked_no_product"])[
            "change"
        ]
        == "CONTRADICT"
    )
    save(
        ART / "library.json",
        dict(
            version=lib.digest,
            events=lib.events,
            rules=lib.rules,
            freeze="No policy changes based on future development scores. Records refer only to training task receipts.",
        ),
    )
    save(
        ART / "review.json",
        dict(
            cases=cases,
            counts=dict(Counter(c["result"] for c in cases)),
            unique_rules=len(lib.rules),
            eligible_rules=sum(
                r["active"] and r["observation_strength"] == "E1" for r in lib.rules.values()
            ),
            deployable_families=sorted(
                {
                    r["family"]
                    for r in lib.rules.values()
                    if r["active"] and r["observation_strength"] == "E1"
                }
            ),
            retrieve_on_saved_states=checks,
            ledger_mutations=len(branch.events) - len(lib.events),
            api_calls=0,
            limits="Re-adjudication of same 15 proposals. Offline retrieval, six maintenance actions controlled, no new OSA or worker actions.",
        ),
    )
    return lib


if __name__ == "__main__":
    review()
