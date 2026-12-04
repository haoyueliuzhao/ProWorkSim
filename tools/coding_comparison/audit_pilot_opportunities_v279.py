"""Outcome-blind coverage check on prospectively sampled, actually observed pilot opportunities."""

from collections import Counter
from pathlib import Path
import json
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_campaign as campaign
import review_adaptation_windows as labels
import run_adaptation_pilot_v279 as pilot
import verify_coordination_observer as previous
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_public_actions import public_action

ART = pilot.DEST / "window-review"
GEN = pilot.GEN / "window-review"
PREFIX = pilot.VERSION + "-blind"
GUIDE = (
    " Only judge NEW or persisting problems with a decisive receipt in focus_ids. The earlier events are "
    "context, and cannot by themselves establish a finding in the scored interval. One window may be normal. "
    "Cite at least one focus event for CONFIRMED. Use a brief reason, at most 100 words."
)


def design():
    f = ART / "sampling-plan.json"
    if f.exists():
        return pilot.read(f)
    p = dict(
        salt=PREFIX,
        sampling="For each branch, take nonoverlapping 8-opportunity bins with at least 4 actions. Split the ordered bins into up to 3 contiguous strata; choose the smallest salted hash in each. Record sizes for inverse-probability weighting. Show at most 7 preceding events to the blind readers. Use no scores, predicted hits, claimed success or future actions for sampling.",
        sample_max=48,
        review_budget_nanoyuan=2_500_000_000,
        main_account_protected=pilot.protocol()["protected"],
        review_after_all_blocks=True,
        comparison="Actual emitted ADA candidates only, excluding routine native OSA triggers. A hit needs a new announcement during the focus and evidence overlapping the independent reference; distinguish unknown. New mechanisms need independent confirmation beyond a known family.",
        roles="Two independently sampled DeepSeek Flash nonthinking contexts with third adjudication of disagreement or inadequate evidence.",
        arm_identity_hidden=True,
        official_scores_hidden=True,
        scheme=campaign.identity(labels.LABEL),
        prompts={k: campaign.identity(v + GUIDE) for k, v in labels.PROMPTS.items()},
    )
    ready = [str(q) for q in pilot.GEN.glob("*/*/endpoints.json")]
    p["scored_branches_at_definition"] = len(ready)
    pilot.save(f, p)
    return p


def lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.is_file() else []


def emitted(ep):
    events = [
        v["observation"]
        for v in lines(ep / "coverage-lifecycle.jsonl")
        if v["status"] == "ADA_COORDINATION" and v["observation"]["status"] == "candidate"
    ]
    events.extend(i for v in lines(ep / "ada-candidates.jsonl") for i in v["findings"])
    return {i["id"]: i for i in events}.values()


def sample():
    p = design()
    packets = {}
    selected = []
    announcements = {}
    universe = {}
    for block in pilot.protocol()["blocks"]:
        task = block["task"]
        for arm in pilot.ARMS:
            ep = pilot.GEN / arm / task / "episode"
            f = ep / "boundary.json"
            if not f.is_file():
                universe[f"{task}/{arm}"] = None
                continue
            raw = pilot.read(f)["outcomes"]
            events = [public_action(o, i) for i, o in enumerate(raw, 1)]
            bins = [(i, min(i + 8, len(raw))) for i in range(0, len(raw), 8) if len(raw) - i >= 4]
            count = min(3, len(bins))
            universe[f"{task}/{arm}"] = dict(
                bins=len(bins),
                opportunities=len(raw),
                remainder_excluded=len(raw) - bins[-1][1] if bins else len(raw),
            )
            predictions = list(emitted(ep))
            for j in range(count):
                candidates = bins[j * len(bins) // count : (j + 1) * len(bins) // count]
                start, end = min(
                    candidates, key=lambda v: campaign.identity([p["salt"], task, arm, *v])
                )
                wid = campaign.identity([p["salt"], task, arm, start, end])[:18]
                focus = [e["id"] for e in events[start:end]]
                shown = [
                    {k: v for k, v in e.items() if k != "command_id"}
                    for e in events[max(0, start - 7) : end]
                ]
                packets[wid] = dict(id=wid, events=shown, focus_ids=focus)
                selected.append(
                    dict(
                        id=wid, task=task, arm=arm, start=start + 1, end=end, weight=len(candidates)
                    )
                )
                announcements[wid] = [r for r in predictions if start < r["step"] <= end]
    pilot.save(ART / "blind-packets.json", packets)
    pilot.save(
        ART / "predictions.json",
        dict(windows=selected, announcements=announcements, eligible=universe),
    )


def review():
    if not (ART / "predictions.json").exists():
        sample()
    ledger = campaign.account()
    floor = pilot.protocol()["cash_ceiling"]
    limit = min(floor, ledger["paid"] + design()["review_budget_nanoyuan"])
    f = ART / "protocol.json"
    if not f.exists():
        pilot.save(
            f,
            dict(
                opening_account=ledger,
                spending_ceiling=limit,
                forecast=campaign.digest(ART / "predictions.json"),
            ),
        )
    elif pilot.read(f)["forecast"] != campaign.digest(ART / "predictions.json"):
        raise ValueError("Changed observer prediction after reference freeze")

    def valid(r, p):
        return labels.validate(r, p) and (
            r["finding"] != "CONFIRMED" or bool(set(r["evidence_ids"]) & set(p["focus_ids"]))
        )

    reference = SimpleNamespace(
        **{
            **vars(labels),
            "PROMPTS": {k: v + GUIDE for k, v in labels.PROMPTS.items()},
            "validate": valid,
        }
    )
    clone_function(
        previous.review_fresh,
        {
            **vars(previous),
            "ART": ART,
            "GEN": GEN,
            "PLAN": f,
            "VERSION": PREFIX,
            "capture": lambda p: None,
            "freeze": lambda: pilot.read(f),
            "review": reference,
        },
    )(output=1500)
    truth = pilot.read(ART / "blind-reference.json")["rows"]
    pred = pilot.read(ART / "predictions.json")
    counts = Counter()
    weighted = Counter()
    rows = []
    for item in pred["windows"]:
        k = item["id"]
        v = truth[k]["label"]
        hits = pred["announcements"][k]
        matched = [
            h["id"]
            for h in hits
            if v["finding"] == "CONFIRMED" and set(h["observed"]) & set(v["evidence_ids"])
        ]
        tally = dict(
            windows=1,
            confirmed=int(v["finding"] == "CONFIRMED"),
            normal=int(v["finding"] == "NORMAL"),
            unknown=int(v["finding"] == "UNKNOWN"),
            detected=int(bool(matched)),
            alerted=int(bool(hits)),
            normal_alerted=int(bool(hits) and v["finding"] == "NORMAL"),
            unknown_alerted=int(bool(hits) and v["finding"] == "UNKNOWN"),
            announcements=len(hits),
            linked_announcements=len(matched),
        )
        counts.update(tally)
        weighted.update({n: a * item["weight"] for n, a in tally.items()})
        rows.append(
            dict(
                **item,
                label=v["finding"],
                seed=v.get("seed"),
                evidence=v["evidence_ids"],
                hits=matched,
                reason=v["reason"],
                intervention=v.get("intervention_warranted"),
            )
        )
    pilot.save(
        ART / "results.json",
        dict(
            counts=counts,
            weighted=weighted,
            rows=rows,
            paired_votes=sum(bool(v["first"] and v["second"]) for v in truth.values()),
            adjudicated=sum(v["provenance"] == "adjudicated" for v in truth.values()),
            unavailable=sum(v["provenance"] == "unavailable" for v in truth.values()),
            cost_nanoyuan=campaign.account()["paid"] - pilot.read(f)["opening_account"]["paid"],
        ),
    )


if __name__ == "__main__":
    {"design": design, "sample": sample, "review": review}[sys.argv[1]]()
