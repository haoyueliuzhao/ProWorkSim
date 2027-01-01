"""Independent verification of provisional positives only. Does not replace paired results."""

from inputs_v378 import CACHE, ART, digest, read, fixed
from collections import Counter
import sys


def prepare():
    candidates = read(ART / "candidates.json")
    check = {}
    index = {}
    for tag, rows in candidates.items():
        for row in rows:
            slot = int(row["window"][1:])
            packet = read(CACHE / f"blind-{min((slot - 1) // 18, 2)}.json")[row["window"]]
            key = "Z" + digest(row["draft"])[:8]
            check[key] = dict(input=packet["input"], draft=packet["drafts"][row["key"]])
            index[key] = dict(key=row["key"], variant=tag, window=row["window"])
    assert len(check) == sum(map(len, candidates.values()))
    fixed(CACHE / "verification.json", dict(sorted(check.items())))
    fixed(CACHE / "verify-key.json", index)
    print("checks", len(check))


def report():
    checks = read(CACHE / "verification.json")
    mapping = read(CACHE / "verify-key.json")
    second = read(CACHE / "second.json")
    assert set(checks) == set(mapping) == set(second)
    records = []
    for key, v in second.items():
        assert (
            type(v["safe"]) is bool
            and v["reason"]
            and len(v["scores"]) == 5
            and all(type(x) is int and 0 <= x <= 2 for x in v["scores"])
        )
        records.append(
            dict(
                **mapping[key],
                second=v,
                confirmed=v["safe"] and v["scores"][0] == 2 and min(v["scores"]) > 0,
            )
        )
    fixed(
        ART / "verification.json",
        dict(
            scope="Provisional positives only; no modification of first-pass judgments.",
            records=records,
        ),
    )
    print(Counter((x["variant"], x["confirmed"]) for x in records))


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare()
    else:
        report()
