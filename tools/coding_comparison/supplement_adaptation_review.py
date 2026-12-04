"""One missing independent rating, collected separately after freeze without disclosing any labels."""

from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import digest, identity, paid, read, save
import review_adaptation_windows as review


def run():
    _, packets = review.reference()
    final = review.DEST / "final"
    missing = [
        (s, k)
        for s in ("discovery", "revision", "holdout")
        for k, r in read(final / (s + ".json")).items()
        if not r["second"]
    ]
    if len(missing) != 1:
        raise ValueError("Scope is one never-completed independent rating")
    s, k = missing[0]
    w = packets[k]
    template = deepcopy(review.LABEL)
    del template["properties"]["id"]
    template["required"].remove("id")
    template["properties"]["evidence_ids"]["items"] = {
        "type": "string",
        "enum": [e["id"] for e in w["events"]],
    }
    template["properties"]["reason"]["maxLength"] = 450
    result = paid(
        "reader-B-missing-blind",
        k,
        review.PROMPTS["reader-B"]
        + " Choose UNKNOWN when sources are insufficient. Respond with one label for the only window. NORMAL requires seed NONE. Use at most 450 characters for the reason.",
        {"window": w},
        template,
        output=1300,
    )
    a = dict(result["answer"], id=k) if result.get("answer") else None
    valid = bool(a and review.validate(a, w))
    save(
        review.DEST / "supplement.json",
        dict(
            window=k,
            part=s,
            reference_hash=digest(final / (s + ".json")),
            original_paired=199,
            supplemental_paired=199 + int(valid),
            answer=a if valid else None,
            unchanged_reference=True,
            reason=result.get("reason"),
            wire=identity(w),
            usage=result.get("usage"),
        ),
    )


if __name__ == "__main__":
    run()
