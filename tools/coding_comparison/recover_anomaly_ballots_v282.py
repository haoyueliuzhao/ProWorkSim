"""Recover missing reference ballots without using holdout labels to refit frozen detectors."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assess_organization_anomalies_v282 as trial
from organization_learning_v280 import GEN, design, digest, identity, read, save
from jsonschema import Draft202012Validator

OUT = trial.OUT / "reference-recovery"


def schema(packet):
    return design.object_of(
        finding=design.strings(("CONFIRMED", "NORMAL", "UNKNOWN")),
        family=design.strings(("A1", "A2", "A3", "A4", "A5", "OUTSIDE", "NONE", "UNKNOWN")),
        layer=design.strings(("engineering", "organization", "both", "none", "unknown")),
        evidence=design.array(design.strings(e["id"] for e in packet["events"]), uniqueItems=True),
        change_warranted=design.strings(("yes", "no", "unknown")),
        reason=design.TEXT,
    )


def valid(ballot, packet):
    return Draft202012Validator(schema(packet)).is_valid(ballot) and (
        ballot["finding"] != "CONFIRMED"
        or (
            ballot["family"] not in {"NONE", "UNKNOWN"}
            and bool(set(ballot["evidence"]) & set(packet["focus_ids"]))
        )
    )


def original(part, site, packet):
    key = identity([part, [site]])[:18]
    folder = GEN / "decisions/v282-reference-unavailable" / key
    responses = list((folder / "api").glob("*/response.json"))
    if len(responses) != 1:
        return None
    msg = read(responses[0])["choices"][0]["message"]
    calls = msg.get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "record_result":
        return None
    try:
        value = json.loads(calls[0]["function"]["arguments"], object_pairs_hook=unique_fields)
    except (TypeError, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    if set(value) == {site}:
        value = value[site]
    elif site in value and "finding" not in value and isinstance(value[site], str):
        value["finding"] = value.pop(site)
    if valid(value, packet):
        return dict(
            ballot=value,
            source=digest(responses[0]),
            method="unchanged original field values; deterministic single-site envelope recovery",
        )


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Ambiguous duplicate field")
    return data


def run():
    locked = trial.OUT / "holdout-predictions.json"
    refs = {p: digest(trial.OUT / (p + "-reference.json")) for p in trial.PARTS}
    manifest = dict(
        predictions=digest(locked),
        references=refs,
        implementation=digest(Path(__file__)),
        design="Only unavailable ballots. Recover one unambiguous original first, then score the identical masked window once with a flat form. Existing ratings and rules remain frozen. Holdout never enters rule selection.",
    )
    freeze = OUT / "protocol.json"
    if freeze.exists() and read(freeze) != manifest:
        raise ValueError("Frozen recovery changed")
    save(freeze, manifest)
    panel = read(trial.OUT / "panel.json")["windows"]
    results = {}
    for part in trial.PARTS:
        ballots = read(trial.OUT / (part + "-reference.json"))["rows"]
        packets = read(trial.OUT / (part + "-packets.json"))

        def one(site):
            packet = packets[site]
            restored = original(part, site, packet)
            if restored:
                return site, restored
            verdict = trial.paid(
                "v282-flat-reference",
                part + "-" + site,
                trial.REVIEW
                + " This is one window. Return finding, family, layer, evidence, change_warranted and reason as top-level fields.",
                packet,
                schema(packet),
                950,
            )
            q = verdict.get("answer")
            return site, dict(
                ballot=q if valid(q, packet) else None,
                source=verdict["wire"],
                method="blind re-review of previously missing ballot",
            )

        missing = [k for k, v in ballots.items() if v["reason"] == "No admissible blind vote."]
        with ThreadPoolExecutor(6) as pool:
            corrected = dict(pool.map(one, missing))
        for k, val in corrected.items():
            if val["ballot"] is not None:
                ballots[k] = val["ballot"]
        rows = {r["id"]: r for r in panel[part]}
        stats = {}
        for s in ("all", *trial.corp.CATEGORIES):
            values = [(k, v) for k, v in ballots.items() if s == "all" or rows[k]["stratum"] == s]
            stats[s] = dict(
                windows=len(values),
                missing=sum(v["reason"] == "No admissible blind vote." for _, v in values),
                verdicts=dict(Counter(v["finding"] for _, v in values)),
                confirmed_families=dict(
                    Counter(v["family"] for _, v in values if v["finding"] == "CONFIRMED")
                ),
                warranted=sum(
                    v["finding"] == "CONFIRMED" and v["change_warranted"] == "yes"
                    for _, v in values
                ),
            )
        record = dict(
            original_missing=len(missing),
            recovered=sum(v["ballot"] is not None for v in corrected.values()),
            methods=dict(Counter(v["method"] for v in corrected.values())),
            counts=stats,
            corrections=corrected,
            rows=ballots,
        )
        if part == "holdout":
            predictions = read(locked)["rows"]
            for s, summary in stats.items():
                sites = [k for k in rows if s == "all" or rows[k]["stratum"] == s]
                matched = [
                    k
                    for k in sites
                    if ballots[k]["finding"] == "CONFIRMED"
                    and any(
                        (
                            h["pattern"] == ballots[k]["family"]
                            or (
                                h["pattern"] not in {"A1", "A2", "A3", "A4", "A5"}
                                and ballots[k]["family"] == "OUTSIDE"
                            )
                        )
                        and set(h["observed"]) & set(ballots[k]["evidence"])
                        for h in predictions[k]
                    )
                ]
                summary.update(
                    detected=len(matched),
                    alerted=sum(bool(predictions[k]) for k in sites),
                    false_on_normal=sum(
                        bool(predictions[k]) and ballots[k]["finding"] == "NORMAL" for k in sites
                    ),
                )
        save(OUT / (part + ".json"), record)
        results[part] = stats
    save(
        OUT / "results.json",
        dict(
            results=results,
            model="deepseek-flash, separate blinded reviewer role; independent family not implied",
            predictions=manifest["predictions"],
            refitted=False,
        ),
    )


if __name__ == "__main__":
    run()
