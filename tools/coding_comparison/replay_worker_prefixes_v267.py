"""Measure adjacent same-worker message prefixes before/after resolving moving historical references."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim.software_context_builder_v230 import compact, identity
from proworksim.software_stable_history_reference import stabilize, restore_marker


def shared_prefix(a, b):
    total = 0
    for left, right in zip(a, b):
        if left == right:
            total += len(left)
            continue
        low, high = 0, min(len(left), len(right))
        while low < high:
            mid = (low + high + 1) // 2
            if left[:mid] == right[:mid]:
                low = mid
            else:
                high = mid - 1
        return total + low
    return total


def test_task(stage):
    streams = {}
    sent = {}
    for f in (stage / "api").glob("*/request.json"):
        req = json.loads(f.read_bytes())
        p = req["payload"]
        if p["usage_id"] == "agent" and f.with_name("response.json").is_file():
            sorted_tools = json.dumps(
                p["wire"]["tools"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
            )
            sent[p["request_id"]] = (
                req["time"],
                identity(p["wire"]),
                sha256(sorted_tools.encode()).hexdigest(),
            )
    for path in (stage / "telemetry/worker").glob("*/manifest.json"):
        data = json.loads(path.read_bytes())
        if data.get("role") == "worker" and data.get("request_id") in sent:
            time, wire, tools = sent.pop(data["request_id"])
            assert wire == data["shown_wire"]
            streams.setdefault(data["actor"], []).append((time, tools, path))
    assert not sent
    result = Counter()
    for actor, paths in streams.items():
        prev = None
        for _, tools, filename in sorted(paths):
            data = json.loads(filename.read_bytes())
            raw = json.loads(filename.with_name("original.json").read_bytes())
            shown = json.loads(filename.with_name("shown.json").read_bytes())
            assert identity(shown) == data["shown_wire"]
            content = [m.get("content") for m in shown["messages"]]
            before = [compact(m).encode() for m in shown["messages"]]
            stabilize(raw, shown, data, actor)
            restored = data.get("worker_static_references", [])
            for record in restored:
                i = record["index"]
                assert restore_marker(shown["messages"][i]["content"], record) == content[i]
            after = [compact(m).encode() for m in shown["messages"]]
            result.update(
                requests=1, rewritten_requests=bool(restored), restored_references=len(restored)
            )
            if prev and tools == prev[0]:
                old = shared_prefix(prev[1], before)
                new = shared_prefix(prev[2], after)
                result.update(
                    stable_tool_pairs=1,
                    before_shared_bytes=old,
                    after_shared_bytes=new,
                    before_bytes=sum(map(len, before)),
                    after_bytes=sum(map(len, after)),
                    longer_prefix=new > old,
                    shorter_prefix=new < old,
                    same_prefix=new == old,
                )
            prev = tools, before, after
    return result


if __name__ == "__main__":
    panel = json.loads((ROOT / "artifacts/osa-full25-v265/results.json").read_bytes())
    rows = {
        r["task"]: test_task((ROOT / r["records"]["episode"]["path"]).parent) for r in panel["rows"]
    }
    totals = sum(rows.values(), Counter())
    paired = json.loads((ROOT / "artifacts/osa-contract-v267/paired25.json").read_bytes())[
        "worker_prefixes"
    ]
    assert totals["stable_tool_pairs"] == sum(
        v["calls"] for k, v in paired.items() if k.startswith("stable_tools_")
    )
    assert totals["requests"] == sum(v["calls"] for v in paired.values())
    report = dict(
        method="Each original provider-bound worker request, grouped by task and actor. Exact emitted message JSON bytes (no tools, provider template or delimiter) in adjacent pairs with identical tools. Request-local audit records invert every transformed marker. No provider replay or cache measurement for the revision.",
        totals=totals,
        tasks=rows,
    )
    (ROOT / "artifacts/osa-contract-v267/worker-prefix-replay.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(totals)
