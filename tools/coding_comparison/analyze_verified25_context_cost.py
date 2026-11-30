"""Read-only, matched 25-task cost decomposition, after applying graph references offline."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from statistics import median

from proworksim.software_collaboration_observation_v141 import load_official_content_counter
from proworksim.software_context_builder_v230 import compact, identity, object_text
from proworksim.software_graph_context import graph_context

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
OUT = ROOT / "artifacts/coding-baselines-25-20261130"
read = lambda p: json.loads(p.read_bytes())


def analyze():
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    encode, _ = load_official_content_counter(
        manifest, manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )
    cached = lru_cache(maxsize=2048)(encode)

    def count(text):
        return cached(text) if len(text) <= 32768 else encode(text)

    ledger = {}
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        for method in ("MAGIS", "OSA-P2.2"):
            data = defaultdict(Counter)
            for iid, raw, cost in db.execute(
                "SELECT task,usage,amount FROM calls WHERE method=? AND status='settled'",
                ("r3/" + method,),
            ):
                u = json.loads(raw)
                data[iid].update(
                    calls=1,
                    input=u["prompt_tokens"],
                    output=u["completion_tokens"],
                    hit=u["prompt_cache_hit_tokens"],
                    miss=u["prompt_cache_miss_tokens"],
                    nanoyuan=cost,
                )
            ledger[method] = dict(data)
    graph = read(OUT / "graph-context-replay.json")
    matching = {row["source_sha256"]: row for row in graph["rows"]}
    stats, fields, meta_fields = Counter(), Counter(), Counter()
    bands = defaultdict(list)
    by_task = defaultdict(Counter)
    for iid in ledger["MAGIS"]:
        root = RUN / "generation/r3/OSA-P2.2" / iid / "episode/telemetry/worker"
        sites = sorted((read(p)["opportunity"], str(p)) for p in root.glob("*/manifest.json"))
        for rank, (_, name) in enumerate(sites):
            p = Path(name)
            w = read(p.with_name("shown.json"))
            r = matching[identity(w)]
            wire, _ = graph_context(w, r["actor"])
            observations = []
            for m in wire["messages"]:
                if m.get("role") != "user":
                    continue
                o = object_text(m.get("content"))
                if o and ("observation" in o or "observation_delta" in o):
                    observations.append((m["content"], o))
            bands[min(3, rank * 4 // len(sites))].append(r["after"])
            stats["dispatches"] += 1
            stats["schema"] += count(compact(wire["tools"]))
            for i, (text, o) in enumerate(observations):
                n = count(text)
                key = "latest" if i == len(observations) - 1 else "older"
                stats[key] += n
                by_task[iid][key] += n
                if key != "older":
                    continue
                delta = o.get("observation_delta", {})
                for k, v in o.get("observation", delta.get("changed", {})).items():
                    fields[k] += count(v if isinstance(v, str) else compact(v))
                for k, v in {
                    **{k: v for k, v in o.items() if k not in {"observation", "observation_delta"}},
                    **{k: v for k, v in delta.items() if k != "changed"},
                }.items():
                    meta_fields[k] += count(v if isinstance(v, str) else compact(v))
            stats["messages_observations"] += len(observations)
    assert stats["dispatches"] == len(graph["rows"])
    summary = dict(
        ledger=ledger,
        projected_worker_tokens=graph["totals"]["after"],
        projected_worker_components=stats,
        older_fields=fields,
        older_metadata=meta_fields,
        task_observations=by_task,
        within_task_quarters={
            k + 1: dict(
                requests=len(v), mean_tokens=round(sum(v) / len(v)), median_tokens=median(v)
            )
            for k, v in bands.items()
        },
    )
    (OUT / "context-cost-design.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    )
    print(stats, fields.most_common(8), meta_fields.most_common(6), summary["within_task_quarters"])


if __name__ == "__main__":
    analyze()
