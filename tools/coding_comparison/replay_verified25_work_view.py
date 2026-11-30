"""Count paired, fixed worker requests. Never contacts a model or grader."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
import hashlib
import json
from multiprocessing import get_context
from pathlib import Path
from proworksim.software_worker_work_view import present
from proworksim.software_graph_context import checked_projection
from proworksim.software_context_builder_v230 import identity
from proworksim.software_benchmark_deepseek_tokenizer_v055 import OfficialDeepSeekCounter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/coding-baselines-25-20261130"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/r3/OSA-P2.2"


@cache
def counter():
    p = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    return OfficialDeepSeekCounter(p, manifest_sha256=hashlib.sha256(p.read_bytes()).hexdigest())


def replay(job):
    iid, expected = job
    totals = Counter()
    for p in sorted((RUN / iid).glob("episode/telemetry/worker/*/manifest.json")):
        meta = json.loads(p.read_bytes())
        shown = json.loads(p.with_name("shown.json").read_bytes())
        key = identity(shown)
        assert key == meta["shown_wire"]
        actor = meta["actor"]
        raw = json.loads(p.with_name("original.json").read_bytes())
        base, _ = checked_projection(shown, actor)
        n = expected.pop(key)
        totals.update(requests=1, baseline=n)
        for mode in ("audit", "view", "tools"):
            new, receipt = present(raw, base, actor, mode)
            if mode != "tools":
                assert new["tools"] == base["tools"]
            assert all(
                m == new["messages"][i]
                for i, m in enumerate(base["messages"])
                if m["role"] != "user" or mode == "tools"
            )
            totals[mode] += (
                counter().measure(new)["local_encoded_prompt_tokens"] if new != base else n
            )
            totals[mode + "_fallback"] += int("fallback" in receipt)
    assert not expected
    return iid, totals


if __name__ == "__main__":
    tasks = {}
    for row in json.loads((OUT / "graph-context-replay.json").read_bytes())["rows"]:
        tasks.setdefault(row["instance"], {})[row["source_sha256"]] = row["after"]
    with ProcessPoolExecutor(4, mp_context=get_context("fork")) as pool:
        rows = dict(pool.map(replay, tasks.items()))
    totals = sum(rows.values(), Counter())
    (OUT / "work-view-replay.json").write_text(
        json.dumps(dict(totals=totals, tasks=rows), indent=2) + "\n"
    )
    print(totals)
