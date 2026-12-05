"""Mask proposals and score per-task paired factorial effects, keeping unavailable judgments explicit."""

from collections import Counter, defaultdict
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_openings_v281 as trial
import organization_learning_v280 as eng
from organization_learning_v280 import ROOT, GEN, digest, identity, read, save
from proworksim.software_fixed_organization_clone_v131 import clone_function

DEST = trial.DEST / "blind"
PROMPT = """Independently review four anonymous organization proposals for the same public software task. Judge the eight dimensions: requirement coverage, work decomposition, accountability, dependency accuracy, team size, verification and integration, resource fit, and native executability. Score 0 for materially unsupported or incorrect, 1 for partial or plausible, 2 for specific, evidenced and suitable, -1 for not assessable. A single owner with contributors or a reviewer is often appropriate. Do not reward splitting or staffing merely for their count. A coding order is not necessarily a work-package dependency. Apply the same score to identical plans. Mark only clear problems as faults. A pure parse failure supplies no plan; unsupported dimensions can be unknown. Each rationale must cite a concrete obligation, proposed operation or absent safeguard. Do not use hidden tests, task scores or guessing the experimental condition."""
LABELS = ("p", "q", "r", "s")


def rubric():
    return eng.design.object_of(
        ratings=eng.design.object_of(
            **{
                label: eng.design.object_of(
                    scores=eng.design.object_of(
                        **{
                            d: {"type": "integer", "minimum": -1, "maximum": 2}
                            for d in trial.RUBRIC
                        }
                    ),
                    faults=eng.design.array(eng.design.strings(trial.FAULTS), uniqueItems=True),
                    reason=eng.design.TEXT,
                )
                for label in LABELS
            }
        )
    )


def prepare():
    if len(list((trial.DEST / "decisions").glob("*/*.json"))) != 80:
        raise ValueError("Wait for every original slot")
    f = DEST / "packets.json"
    if f.exists():
        return read(f)
    keypath = trial.RUN / "blind-key.json"
    if not keypath.exists():
        save(keypath, dict(salt=secrets.token_hex(24)))
    salt = read(keypath)["salt"]
    pack = {}
    mapping = {}
    for row in trial.final_panel()["rows"]:
        pk = read(ROOT / row["packet"])
        pk.pop("task", None)
        pk.pop("base_commit", None)
        rnd = random.Random(int(identity([salt, row["index"]]), 16))
        arms = list(trial.ARMS)
        rnd.shuffle(arms)
        key = identity([salt, row["task"]])[:12]
        options = {}
        for label, a in zip(LABELS, arms):
            r = read(trial.DEST / "decisions" / a / (str(row["index"]) + ".json"))
            offer = r["phases"][-1].get("offered")
            # Free-form rationale can mention a critique or cards and reveal the arm.
            if isinstance(offer, dict):
                offer = {k: v for k, v in offer.items() if k != "reason"}
            options[label] = dict(graph=offer, native_executability=r["status"])
        pack[key] = dict(site=key, public_project=pk, options=options)
        mapping[key] = dict(index=row["index"], repo=row["repo"], labels=dict(zip(LABELS, arms)))
    save(trial.RUN / "blind-mapping.json", mapping)
    save(f, pack)
    save(
        DEST / "protocol.json",
        dict(
            packets=digest(f),
            prompt=identity(PROMPT),
            rubric=rubric(),
            roles="One blinded DeepSeek reviewer plus a separate commissioned reading; no condition labels or generation history.",
        ),
    )
    return pack


def paid(role, key, system, material, schema, output=2400):
    backend = clone_function(
        eng.campaign.paid,
        {**vars(eng.campaign), "GEN": GEN, "V": "osa-organization-learning", "PLAN": eng.CONTRACTS},
    )
    return backend(role, key, system, material, schema, output=output)


def review():
    packets = prepare()

    def one(item):
        key, material = item
        result = paid("v281-blind", key, PROMPT, material, rubric(), 3500)
        return key, result.get("answer")

    with ThreadPoolExecutor(8) as pool:
        ratings = dict(pool.map(one, packets.items()))
    save(DEST / "deepseek.json", ratings)


def evaluate(votes):
    live_mapping = trial.RUN / "blind-mapping.json"
    mapping = read(live_mapping if live_mapping.exists() else DEST / "released-mapping.json")
    packets = prepare()
    by_repo = defaultdict(list)
    totals = defaultdict(Counter)
    raw = []
    for key, meta in mapping.items():
        site = {}
        for label, arm in meta["labels"].items():
            opt = packets[key]["options"][label]
            score = ((votes.get(key) or {}).get("ratings") or {}).get(label)
            valid = opt["native_executability"] == "valid"
            dims = score["scores"] if score else {}
            observed = len(dims) == len(trial.RUBRIC) and all(0 <= x <= 2 for x in dims.values())
            quality = (
                sum(dims.values())
                if observed and valid
                else 0
                if opt["native_executability"] == "invalid"
                else None
            )
            faults = score["faults"] if score else None
            harm = (
                None
                if faults is None
                else sum(c in faults for c in ("role_conflict", "clear_resource_waste"))
            )
            site[arm] = dict(
                valid=valid,
                status=opt["native_executability"],
                quality=quality,
                dimensions=dims,
                faults=faults,
                harm=harm,
            )
            totals[arm]["valid"] += int(valid)
            totals[arm]["known"] += quality is not None
            if faults is not None:
                totals[arm].update({s: int(s in faults) for s in trial.FAULTS})
        by_repo[meta["repo"]].append(site)
        raw.append(dict(site=key, repo=meta["repo"], ratings=site))
    factors = {}
    for name, sets in (
        ("refine", (("B", "D"), ("A", "C"))),
        ("experience", (("C", "D"), ("A", "B"))),
    ):
        effects = {}
        for field, upper in (("quality", 16), ("harm", 2)):
            repo_values = []
            for sites in by_repo.values():
                bounds = []
                for site in sites:
                    signed = [[site[a][field] for a in side] for side in sets]
                    lo = sum(x or 0 for x in signed[0]) - sum(
                        upper if x is None else x for x in signed[1]
                    )
                    hi = sum(upper if x is None else x for x in signed[0]) - sum(
                        x or 0 for x in signed[1]
                    )
                    bounds.append([lo / 2, hi / 2])
                repo_values.append([sum(x[i] for x in bounds) / len(bounds) for i in (0, 1)])
            effects[field] = [sum(x[i] for x in repo_values) / len(repo_values) for i in (0, 1)]
        effects["positive_with_no_added_harm"] = (
            effects["quality"][0] > 0 and effects["harm"][1] <= 0
        )
        factors[name] = effects
    return dict(
        planned_sites=len(mapping),
        planned_slots=4 * len(mapping),
        conditions=totals,
        effects=factors,
        by_site=raw,
    )


def recover_review():
    from jsonschema import Draft202012Validator

    votes = read(DEST / "deepseek.json")
    packets = prepare()
    recovered = {}
    for key, ballot in votes.items():
        if ballot is not None:
            continue
        parent = GEN / "decisions/v281-blind" / key
        response = next((parent / "api").glob("*/response.json"))
        s = read(response)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
        try:
            value, end = json.JSONDecoder().raw_decode(s)
            if s[end:].strip() not in ("", "}") or not Draft202012Validator(rubric()).is_valid(
                value
            ):
                raise ValueError("No unique complete ballot")
            votes[key] = value
            recovered[key] = dict(
                method="complete original ballot with one trailing closing delimiter",
                source=digest(response),
            )
        except (ValueError, KeyError, TypeError):
            rec = paid(
                "v281-blind-format",
                key,
                PROMPT + " Return all four p/q/r/s entries, each once, inside one ratings object.",
                packets[key],
                rubric(),
                4000,
            )
            votes[key] = rec.get("answer")
            recovered[key] = dict(
                method="new blind review of the same locked proposals",
                source=digest(response),
                status=rec["status"],
            )
    save(DEST / "review-recovery.json", recovered)
    save(DEST / "deepseek-final.json", votes)


def result():
    available = {}
    for who in ("deepseek", "independent"):
        f = DEST / (
            (
                "deepseek-final"
                if who == "deepseek" and (DEST / "deepseek-final.json").exists()
                else who
            )
            + ".json"
        )
        if f.exists():
            available[who] = evaluate(read(f))
    common = [
        s
        for s in ("refine", "experience")
        if len(available) == 2
        and all(j["effects"][s]["positive_with_no_added_harm"] for j in available.values())
    ]
    v = dict(
        reviewers=available,
        common_supported_factors=common,
        gate=bool(common),
        state="pending_independent_reference"
        if len(available) < 2
        else "passed"
        if common
        else "no_common_qualifying_improvement",
        comparison="Two separately reported opinions; no assertion of human adjudication or of downstream code performance.",
    )
    save(trial.DEST / "results.json", v)
    return v


if __name__ == "__main__":
    {"packets": prepare, "review": review, "result": result}[sys.argv[1]]()
