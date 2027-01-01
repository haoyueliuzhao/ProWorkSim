"""Arm decoding comes after complete blind review. Do not mix reports and patch actions."""

from inputs_v378 import ART, CACHE, PREV, read, fixed, digest
from evidence_v376 import rates
from collections import Counter


def summarize():
    idx = read(ART / "blind-index.json")
    all_rows = []
    seen = set()
    labels = {iid: f"C{j:02d}" for j, iid in enumerate(read(PREV / "panel.json")["pro"], 1)}
    audit = read(ART / "G2-audit.json")
    report_counts = Counter()
    for j in range(6):
        packets = read(CACHE / f"messages-{j}.json")
        grades = read(CACHE / f"assessment-{j}.json")
        assert set(packets) == set(grades) and not seen.intersection(packets)
        seen.update(packets)
        for name, items in grades.items():
            meta = idx[name]
            shots = {x["id"]: x["seen_by_A"] for x in packets[name]["messages"]}
            got = {k for x in items for k in x["refs"]}
            assert set(shots) == set(meta["reports"]) == got, (name, got ^ set(shots))
            report_counts[meta["arm"]] += len(shots)
            for x in items:
                presented = min((shots[k] for k in x["refs"] if shots[k] is not None), default=None)
                if "excluded" not in x:
                    for k in ("effective", "timely", "usage", "issue_closed"):
                        assert x[k] is None or type(x[k]) is bool
                    if x["usage"] and x["effective"]:
                        assert presented
                all_rows.append(
                    dict(
                        x,
                        presented=presented,
                        batch=name,
                        shard=j,
                        arm=meta["arm"],
                        seed=meta["seed"],
                        cluster=labels[meta["iid"]],
                    )
                )
    assert seen == set(idx)
    out = {}
    for group in ("D0", "D+A"):
        m = audit["metrics"][group]
        assert report_counts[group] == m["reports"] - m["patches"]
        entries = [v for v in all_rows if v["arm"] == group]
        atoms = [v for v in entries if "excluded" not in v]
        adopted = [x for x in atoms if x["effective"] and x["usage"]]
        out[group] = dict(
            reports=report_counts[group],
            campaigns=len({x["batch"] for x in entries}),
            atomic=len(atoms),
            excluded=len(entries) - len(atoms),
            rates=rates(atoms),
            effective_runs=len({x["batch"] for x in atoms if x["effective"]}),
            adoption_runs=len({x["batch"] for x in adopted}),
            direct_evidence=adopted,
            by_reviewer=[rates([x for x in atoms if x["shard"] == j]) for j in range(6)],
        )
        print(group, out[group]["rates"], out[group]["effective_runs"], out[group]["adoption_runs"])
    fixed(CACHE / "all-ratings.json", all_rows)
    fixed(
        ART / "information.json",
        dict(
            by_arm=out,
            judgments_sha=digest(all_rows),
            method="Six anonymous Codex shards, one per run. Counts include uncertain atomic findings. Excludes automatic drafts. Earliest exposure is the first visible ID within grouped records.",
        ),
    )


if __name__ == "__main__":
    summarize()
