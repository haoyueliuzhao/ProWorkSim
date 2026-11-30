"""Lossless, model-facing table for repeated public file attributes on the frozen 75 requests."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_work_view_prefix import ART, ROOT, RUN, project
from proworksim.software_benchmark_deepseek_tokenizer_v055 import OfficialDeepSeekCounter
from proworksim.software_context_builder_v230 import compact, object_text
from proworksim.software_graph_context import checked_projection
from proworksim.software_worker_work_view import present


def directory(wire, *, restore=False):
    msgs = list(wire["messages"])
    pages = 0
    for i, m in enumerate(msgs):
        if m["role"] not in ("tool", "user"):
            continue
        d = object_text(m.get("content"))
        if not d:
            continue
        fields = d.get("observation", d.get("observation_delta", {}).get("changed", {}))
        page = fields.get("file_directory") if m["role"] == "user" else d.get("result")
        if not isinstance(page, dict):
            continue
        rows = page.get("files")
        if restore:
            if not isinstance(rows, dict) or set(rows) != {"columns", "rows"}:
                continue
            page["files"] = [dict(zip(rows["columns"], r, strict=True)) for r in rows["rows"]]
            if fields.get("editable_paths") == {
                "from": "file_directory.files",
                "where": "editable=true",
                "column": "path",
            }:
                fields["editable_paths"] = [r["path"] for r in page["files"] if r["editable"]]
        else:
            if (
                not isinstance(rows, list)
                or len(rows) < 3
                or not all(isinstance(r, dict) for r in rows)
            ):
                continue
            cols = list(rows[0])
            if set(cols) != {"path", "kind", "mode", "encoding", "editable"} or not all(
                list(r) == cols and type(r["editable"]) == bool for r in rows
            ):
                continue
            page["files"] = {"columns": cols, "rows": [list(r.values()) for r in rows]}
            if fields.get("editable_paths") == [r["path"] for r in rows if r["editable"]]:
                fields["editable_paths"] = {
                    "from": "file_directory.files",
                    "where": "editable=true",
                    "column": "path",
                }
        msgs[i] = {**m, "content": compact(d)}
        pages += 1
    return {**wire, "messages": msgs}, pages


if __name__ == "__main__":
    manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    counter = OfficialDeepSeekCounter(
        manifest, manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )
    results = []
    for task in sorted(RUN.iterdir()):
        sites = sorted(
            (meta["opportunity"], meta["request_id"], meta["actor"], p)
            for p in task.glob("episode/telemetry/worker/*/manifest.json")
            for meta in [json.loads(p.read_bytes())]
        )
        for index in sorted({0, len(sites) // 2, len(sites) - 1}):
            _, rid, actor, p = sites[index]
            graph, _ = checked_projection(json.loads(p.with_name("shown.json").read_bytes()), actor)
            base, _ = present(
                json.loads(p.with_name("original.json").read_bytes()), graph, actor, "view"
            )
            packed, n = directory(base)
            assert directory(packed, restore=True)[0] == base
            combined, n2 = directory(project(base)[0])
            results.append(
                dict(
                    task=task.name,
                    request=rid,
                    pages=n,
                    **{
                        k: counter.measure(w)["local_encoded_prompt_tokens"]
                        for k, w in (
                            ("current", base),
                            ("directory", packed),
                            ("combined", combined),
                        )
                    },
                )
            )
    totals = {k: sum(r[k] for r in results) for k in ("pages", "current", "directory", "combined")}
    (ART / "work-view-directory-probe.json").write_text(
        json.dumps(dict(totals=totals, rows=results), indent=2) + "\n"
    )
    print(totals)
