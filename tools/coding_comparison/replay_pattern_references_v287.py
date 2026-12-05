"""Regression on the two already-exposed response panels, never an independent confirmation."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate_pattern_retrieval_v288 as trial
from organization_learning_v280 import ROOT, read, save
from collect_pattern_sites_v288 import OUT
from proworksim import software_organization_pattern_index as idx

FAMILY = {
    "3f62474ad7223814": "retain",
    "4725d502aa387507": "handoff",
    "a30ba3bd4f832c91": "responsibility",
    "db2c17b03fe12f41": "diagnosis",
    "ece3a098363808e3": "validate",
}


def run():
    p = ROOT / "artifacts/osa-response-retrieval-v284"
    r = read(OUT / "v287/registry.json")
    bank = read(ROOT / r["objects"])
    out = {}
    for label, parent, filename in (
        ("previous_main", p, "reference.json"),
        ("previous_confirmation", p / "task-disjoint-confirmation", "result.json"),
    ):
        source = read(parent / filename)
        labels = source.get("labels", source)
        results = []
        for row in read(parent / "protocol.json")["rows"]:
            s = read(ROOT / row.get("input", row.get("file")))
            episode = {k: e for k, e in bank["episodes"].items() if e["repo"] != row["repo"]}
            pat, _ = idx.patterns(list(episode.values()))
            fold = dict(episodes=episode, patterns=pat)
            mapping = labels[row["id"]]["labels"]
            hits = {a: [v["family"] for v in idx.retrieve(fold, s, a)] for a in trial.ARMS}
            results.append(
                dict(
                    site=row["id"],
                    task=row["task"],
                    repo=row["repo"],
                    arms={a: [f for f in v if f in FAMILY.values()] for a, v in hits.items()},
                    outside_previous_rubric={
                        a: [f for f in v if f not in FAMILY.values()] for a, v in hits.items()
                    },
                    consensus={FAMILY[c]: label for c, label in mapping.items()},
                )
            )
        out[label] = dict(
            sites=len(results),
            scores={a: trial.metrics(results, a) for a in trial.ARMS},
            rows=results,
        )
    save(
        OUT / "v287/old-panel-regression.json",
        dict(
            studies=out,
            scope="Uncapped family retrieval diagnostics on the earlier five-family reference. Both panels informed design; no new labels, calls or new effectiveness claims. Additional native families not previously assessed are unscored.",
        ),
    )


if __name__ == "__main__":
    run()
