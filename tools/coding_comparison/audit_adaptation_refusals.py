"""Identify information lost in the frozen projection using the same original public tool response."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, digest, read, save
from freeze_adaptation_windows import legacy_action as action
from proworksim.software_open_anomalies import seeds


def sourced_action(outcome, step):
    event = action(outcome, step)
    err = (outcome.get("response") or {}).get("error") or {}
    rejection = err.get("rejection") if isinstance(err, dict) else None
    if (
        event["status"] != "refused"
        or not isinstance(rejection, dict)
        or not isinstance(rejection.get("code"), str)
    ):
        return event
    return dict(
        event,
        error=rejection["code"],
        exception_family=event.get("error"),
        error_source="response.error.rejection.code",
    )


def run():
    base = ART / "history"
    index = read(base / "index.json")
    runs = read(base / "archives.json")
    grouped = {}
    for item in index["windows"]:
        grouped.setdefault(item["run"], []).append(item)
    total = Counter()
    native = Counter()
    by_split = {}
    rows = []
    for run, windows in grouped.items():
        archive = runs[run]
        path = ROOT / archive["episode"] / "boundary.json"
        if digest(path) != archive["boundary_sha256"]:
            raise ValueError("Historical action file differs")
        originals = read(path)["outcomes"]
        for w in windows:
            subset = originals[w["first"] - 1 : w["last"]]
            ordinary = [action(v, i) for i, v in enumerate(subset, w["first"])]
            mapped = [sourced_action(v, i) for i, v in enumerate(subset, w["first"])]
            reasons = Counter(
                o["error"]
                for o, e in zip(mapped, ordinary, strict=True)
                if o.get("error_source") and o["error"] != e["error"]
            )
            totals = Counter(
                actions=len(mapped),
                refused=sum(x["status"] == "refused" for x in mapped),
                typed_recovered=sum(reasons.values()),
                windows=1,
                flags_frozen=int(bool(seeds(ordinary))),
                flags_with_native_codes=int(bool(seeds(mapped))),
            )
            total.update(totals)
            native.update(reasons)
            by_split.setdefault(w["split"], Counter()).update(totals)
            rows.append(
                dict(
                    id=w["id"],
                    task=w["task"],
                    batch=archive["batch"],
                    run=run,
                    first=w["first"],
                    last=w["last"],
                    changed_reasons=dict(reasons),
                    source=archive["episode"] + "/boundary.json",
                    observed_native_decision_states_in_run=archive["native_states"],
                    original_seed_hits=seeds(ordinary),
                    with_native_codes=seeds(mapped),
                )
            )
    labels = read(ART / "blind-review/final/holdout.json")
    confirmed = [
        x for x in rows if x["id"] in labels and labels[x["id"]]["label"]["finding"] == "CONFIRMED"
    ]
    save(
        ART / "history/refusal-projection-audit.json",
        dict(
            total=total,
            splits=by_split,
            native_codes=native,
            confirmed_holdout=confirmed,
            untouched_reference=digest(ART / "blind-review/final/holdout.json"),
            boundary="Retrospective instrumentation audit. Only the original member-visible error and one source path are restored; seed logic, class definitions, original predictions and labels remain frozen. These corrected inputs were not used to claim out-of-sample performance.",
            windows=rows,
        ),
    )


if __name__ == "__main__":
    run()
