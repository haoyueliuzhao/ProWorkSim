"""Post-review diagnostic. Flag ambiguity without changing the predeclared votes."""

from copy import deepcopy
import re
from inputs_v380 import ART, CACHE, read, fixed, digest

LABEL = "owner_code_differs_from_base"
INTENTS = {
    "ADD_MEMBER": r"(?:add|recruit|hire) (?:a |an |another )?(?:new |independent )?(?:worker|partner|peer|member|reviewer)\b",
    "END": r"(?:end|terminate|retire) (?:a |the )?(?:current )?(?:worker|peer|assignment|investigation)\b",
    "PAUSE": r"(?:pause|suspend) (?:a |the )?(?:worker|peer|assignment|investigation)\b",
    "REVISE_ASSIGNMENT": r"(?:reassign|repurpose) (?:a |the )?(?:worker|peer|assignment|reviewer)\b",
}


def flags(card):
    out = []
    for op, pattern in INTENTS.items():
        # Only flag direct imperative mismatches; do not auto-correct a conditional alternative.
        if op != card["action"] and re.match(pattern, card["advice"].strip(), re.I):
            out.append("check_operation_vs_advice")
    if "owner_changed" in card["preconditions"] and re.search(
        r"\b(?:ownership|owner|responsibility) (?:shift|transfer|chang|switch)\w*\b",
        card["situation"],
        re.I,
    ):
        out.append("check_ownership_claim")
    return out


def present(packet):
    """The delivery owner is invariant. Only this writer-facing vocabulary changes."""
    p = deepcopy(packet)
    p["BEFORE"]["facts"] = [LABEL if f == "owner_changed" else f for f in p["BEFORE"]["facts"]]
    p["BEFORE"]["delivery_owner"] = "A"
    return p


def main():
    review = read(ART / "review.json")
    pending = {review["records"][k]["w"]: flags(v) for k, v in review["accepted"].items()}
    # No automatic promotion. A subsequent reviewer can accept or reject each warning.
    candidates = {
        w: present(read(CACHE / f"inputs/{w}.json")) for w in read(ART / "source.json")["cases"]
    }
    fixed(CACHE / "next-inputs.json", candidates)
    fixed(
        ART / "semantics.json",
        dict(
            scope="post-hoc; does not change scores or activate advice",
            warnings=pending,
            input_hash=digest(candidates),
            renamed=sum(LABEL in v["BEFORE"]["facts"] for v in candidates.values()),
            activated=[],
        ),
    )
    print(pending)


if __name__ == "__main__":
    main()
