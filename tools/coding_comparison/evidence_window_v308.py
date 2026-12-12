"""Replay a fixed public decision prefix. No scoring inputs or private notes in the export."""

import json
import sys
from audit_v308 import ROOT, coordination, stream, workers, read


def snapshot(batch, task, stop):
    ep = ROOT / "runs/coding-baselines-25-20261130/generation" / batch / "C" / task / "episode"
    mapping = {}
    for w in workers(ep, "C"):
        f = ROOT / w["request"]
        reply = read(f.parent / "http_response.raw")
        if reply:
            mapping[reply["id"]] = f
    calls = {}
    actions = []
    response = {}
    for row in stream(ep / "runtime/experience.jsonl"):
        p = row["payload"]
        if row["kind"] == "model_response":
            step = int(p["opportunity_id"].rsplit("-", 1)[1])
            if step > stop:
                break
            response[p["call_id"]] = p
            for choice in p["response"]["choices"]:
                for t in choice["message"].get("tool_calls") or []:
                    calls[p["call_id"], t["id"]] = (step, t["function"], p["service_completion_id"])
        if row["kind"] == "model_format_error":
            model = response.get(p["call_id"])
            if model:
                file = mapping[model["service_completion_id"]]
                schemas = {
                    t["function"]["name"]: t["function"]["parameters"]
                    for t in read(file)["payload"]["wire"]["tools"]
                }
                names = []
                excess = []
                for c in model["response"]["choices"][0]["message"].get("tool_calls") or []:
                    fn = c["function"]
                    names.append(fn["name"])
                    try:
                        args = json.loads(fn["arguments"])
                    except (ValueError, TypeError):
                        continue
                    fields = schemas.get(fn["name"], {}).get("properties", {})
                    if isinstance(args, dict):
                        for k, v in args.items():
                            cap = fields.get(k, {}).get("maxLength")
                            if isinstance(v, str) and cap is not None and len(v) > cap:
                                excess.append(dict(field=k, limit=cap, length=len(v)))
                actions.append(
                    dict(
                        step=int(p["opportunity_id"].rsplit("-", 1)[1]),
                        actor=row["worker_id"],
                        operation="pre_dispatch_rejection",
                        attempted=names,
                        ok=False,
                        request=str(file.relative_to(ROOT)),
                        reason=p.get("reason"),
                        excess=excess,
                    )
                )
        if row["kind"] != "model_tool_result":
            continue
        step, fn, rid = calls[p["call_id"], p["model_tool_call_id"]]
        args = json.loads(fn["arguments"])
        w = p.get("world_response") or {}
        result = w.get("result") or {}
        rec = dict(
            step=step,
            actor=row["worker_id"],
            operation=fn["name"],
            ok=w.get("ok"),
            request=str(mapping[rid].relative_to(ROOT)),
            world_event=row["sequence"],
        )
        if fn["name"] in {"run_tests", "run_patch_review_tests"}:
            rec.update(
                selection=args.get("selection"),
                executed=result.get("executed"),
                report=result.get("report_id"),
                source=result.get("source_reference"),
                counts=result.get("counts"),
            )
        if fn["name"] in {
            "read_test_result",
            "search_repository",
            "read_file",
            "complete_evidence",
            "send_message",
        }:
            rec.update(
                {
                    k: args[k]
                    for k in ("text", "report_id", "path", "recipient", "test_sequence", "task_id")
                    if k in args
                }
            )
        actions.append(rec)
    if not actions or actions[-1]["step"] != stop:
        raise ValueError("Incomplete window")
    journal = coordination(ep, "C", {"actions": []})
    reports = []
    indexed = {x["step"]: x for x in actions}
    for d in journal["decisions"]:
        if d["step"] > stop:
            continue
        matches = sorted(v for v in d["matched_advice"] if v is not None and d["step"] < v <= stop)
        d["matched_advice"] = matches
        if matches and matches[0] in indexed:
            first = indexed[matches[0]]
            assert first["actor"] == d["proposed_next"]["actor"]
            q = read(ROOT / first["request"])["payload"]["wire"]
            d["first_response"] = first["operation"]
            d["available_tools"] = [t["function"]["name"] for t in q["tools"]]
        reports.append(d)
    return dict(
        batch=batch,
        task=task,
        arm="C",
        through=stop,
        decisions=reports,
        actions=actions,
        attribution="Only visible advice and subsequent actions. No automatic adoption or causal credit.",
    )


if __name__ == "__main__":
    batch, task, step = sys.argv[1:]
    data = snapshot(batch, task, int(step))
    target = ROOT / "artifacts" / batch / f"{task}-through-{step}.json"
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print([(d["step"], d["final"], d.get("first_response")) for d in data["decisions"]])
