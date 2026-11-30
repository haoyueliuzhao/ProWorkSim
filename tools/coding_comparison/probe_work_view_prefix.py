"""Offline comparison on the frozen 25-task traces; no changes to the live endpoint."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from proworksim.software_context_builder_v230 import compact, object_text, identity
from proworksim.software_graph_context import checked_projection
from proworksim.software_worker_work_view import present
from proworksim.software_benchmark_deepseek_tokenizer_v055 import OfficialDeepSeekCounter

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/coding-baselines-25-20261130"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/r3/OSA-P2.2"


def project(wire):
    messages = list(wire["messages"])
    views = []
    markers = []
    for i, m in enumerate(messages):
        d = object_text(m.get("content")) if m["role"] == "user" else None
        if d and "current_work_view" in d:
            views.append((i, d))
        if d and "static_fields_from_observation" in d:
            markers.append((i, d))
    if len(views) != 1:
        return wire, 0, 0
    anchor, d = views[0]
    moved = repeats = 0
    for i, old in markers:
        if old["static_fields_from_observation"] == anchor:
            old["static_fields_from_observation"] = "current_work_view"
            messages[i] = {**messages[i], "content": compact(old)}
            moved += 1
    # Retain one literal contract; only rewrite audited exact matches.
    view = d["current_work_view"]
    contract = view.get("delivery_readiness", {}).get("delivery_contract")
    if isinstance(contract, str) and len(contract) > 180:
        for group, key in (
            ("delivery_status", "delivery_contract"),
            ("organization_protocol", "dynamic_contract"),
        ):
            if view.get(group, {}).get(key) == contract:
                view[group][key] = {
                    "same_as": "current_work_view.delivery_readiness.delivery_contract"
                }
                repeats += 1
        messages[anchor] = {**messages[anchor], "content": compact(d)}
    return {**wire, "messages": messages}, moved, repeats


def prefix(a, b):
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def main():
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    count = OfficialDeepSeekCounter(
        manifest, manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )
    total = Counter()
    tasks = {}
    for task in sorted(RUN.iterdir()):
        sites = []
        for p in task.glob("episode/telemetry/worker/*/manifest.json"):
            m = json.loads(p.read_bytes())
            sites.append((m["opportunity"], m["request_id"], m["actor"], p))
        previous = {}
        metric = Counter()
        for rank, (_, _, actor, p) in enumerate(sorted(sites)):
            raw = json.loads(p.with_name("original.json").read_bytes())
            shown = json.loads(p.with_name("shown.json").read_bytes())
            graph, _ = checked_projection(shown, actor)
            view, evidence = present(raw, graph, actor, "view")
            assert not evidence.get("fallback")
            new, markers, copies = project(view)
            metric.update(requests=1, markers=markers, copies=copies)
            # Verify both transformations by independently restoring the original wire.
            restored = json.loads(json.dumps(new))
            views = [
                i
                for i, m in enumerate(restored["messages"])
                if m["role"] == "user"
                and "current_work_view" in (object_text(m.get("content")) or {})
            ]
            if len(views) == 1:
                for m in restored["messages"]:
                    d = object_text(m.get("content")) if m["role"] == "user" else None
                    if not d:
                        continue
                    if d.get("static_fields_from_observation") == "current_work_view":
                        d["static_fields_from_observation"] = views[0]
                        m["content"] = compact(d)
                    if "current_work_view" in d:
                        v = d["current_work_view"]
                        for g, k in (
                            ("delivery_status", "delivery_contract"),
                            ("organization_protocol", "dynamic_contract"),
                        ):
                            if v.get(g, {}).get(k) == {
                                "same_as": "current_work_view.delivery_readiness.delivery_contract"
                            }:
                                v[g][k] = v["delivery_readiness"]["delivery_contract"]
                                m["content"] = compact(d)
            assert restored == view
            pair = [compact(w["messages"]).encode() for w in (view, new)]
            if actor in previous:
                a, b = [prefix(x, y) for x, y in zip(previous[actor], pair)]
                metric.update(
                    pairs=1, old_bytes=a, new_bytes=b, improved=int(b > a), shorter=int(b < a)
                )
            previous[actor] = pair
            if rank in {0, len(sites) // 2, len(sites) - 1}:
                metric.update(
                    sample=1,
                    before=count.measure(view)["local_encoded_prompt_tokens"],
                    after=count.measure(new)["local_encoded_prompt_tokens"],
                )
        total.update(metric)
        tasks[task.name] = metric
    print(total)
    (ART / "work-view-prefix-probe.json").write_text(
        json.dumps(dict(total=total, tasks=tasks), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
