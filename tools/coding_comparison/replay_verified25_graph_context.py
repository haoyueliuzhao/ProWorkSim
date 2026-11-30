"""All locked worker dispatches of each task, ordered by opportunity."""

import json
from pathlib import Path
from collections import Counter
from hashlib import sha256
from proworksim.software_graph_context import graph_context, checked_projection
from proworksim.software_benchmark_deepseek_tokenizer_v055 import OfficialDeepSeekCounter
from proworksim.software_context_builder_v230 import identity

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/r3/OSA-P2.2"
OUT = ROOT / "artifacts/coding-baselines-25-20261130/graph-context-replay.json"


def main():
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    count = OfficialDeepSeekCounter(
        manifest, manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )
    rows = []
    prefixes = {}
    comparisons = equal_prefixes = 0
    for task in sorted(RUN.iterdir()):
        sites = []
        for path in task.glob("episode/telemetry/worker/*/manifest.json"):
            meta = json.loads(path.read_bytes())
            sites.append(
                (
                    meta["opportunity"],
                    meta["request_id"],
                    path,
                    meta["actor"],
                    meta["shown_wire"],
                    meta["local_input"],
                )
            )
        sites.sort()
        for idx in range(len(sites)):
            op, rid, path, actor, digest, original_count = sites[idx]
            wire = json.loads(path.with_name("shown.json").read_bytes())
            assert identity(wire) == digest
            new, evidence = checked_projection(wire, actor)
            refs = evidence["references"]
            key = task.name, actor
            prefix = identity([new["messages"][0], new["tools"]])
            if key in prefixes:
                comparisons += 1
                equal_prefixes += prefix == prefixes[key]
            prefixes[key] = prefix
            restored, expanded = graph_context(new, actor, restore=True)
            assert restored == wire and expanded == refs
            assert wire["tools"] == new["tools"] and wire["messages"][0] == new["messages"][0]
            measured = count.measure(new)["local_encoded_prompt_tokens"]
            if idx == 0:
                assert count.measure(wire)["local_encoded_prompt_tokens"] == original_count
            rows.append(
                dict(
                    instance=task.name,
                    opportunity=op,
                    request=rid,
                    actor=actor,
                    source_sha256=digest,
                    before=original_count,
                    after=measured,
                    references=refs,
                    fallback=evidence["fallback"],
                )
            )
    totals = Counter()
    for row in rows:
        totals.update({k: row[k] for k in ("before", "after", "references")})
    OUT.write_text(
        json.dumps(
            dict(
                selection="all archived worker dispatches",
                adjacent_prefix_pairs=comparisons,
                equal_prefix_pairs=equal_prefixes,
                totals=dict(totals),
                rows=rows,
            ),
            indent=2,
        )
        + "\n"
    )
    print(dict(totals))


if __name__ == "__main__":
    main()
