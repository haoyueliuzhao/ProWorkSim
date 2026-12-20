"""Blind review packet. Presentation labels, policy outputs, later work and grading absent."""

from pathlib import Path
import json
import random
import sys

sys.path[:0] = [
    str(Path(__file__).resolve().parent),
    str(Path(__file__).resolve().parents[2] / "src"),
]
from points_v341 import SAVE, ART, KEYS, point
from proworksim_coding.windows import facts, critical, exchange, LABELS


def make():
    rows = {}
    order = list(KEYS)
    random.Random(341).shuffle(order)
    lookup = {}
    for i, k in enumerate(order):
        t, left = point(k)
        data = facts(t, left)
        label = f"X{i + 1:02}"
        lookup[label] = k
        data.update(
            events=critical(t),
            columns="seq,event,actor,target,status,finding,tree_prefix",
            receipt_links=exchange(t),
            last_action=t.last_action,
            estimated_one_turn={m: t.turnaround([m]) for m in t.package},
        )
        rows[label] = data
    (ART / "blind-index.json").write_text(json.dumps(lookup, indent=2) + "\n")
    (SAVE / "blind.json").write_text(
        json.dumps(
            dict(
                labels=LABELS,
                extra_operations=[
                    "none",
                    "abstain_product",
                    "abstain_version",
                    "abstain_coverage",
                    "abstain_recipient",
                    "abstain_cost",
                    "abstain_validation",
                ],
                cases=rows,
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    make()
