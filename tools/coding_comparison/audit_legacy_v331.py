"""CPU-only v331 audit. Do not infer alternate actions from fixed-input token differences."""

from collections import Counter, defaultdict
import json
import sys
import os
from pathlib import Path
from functools import lru_cache

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local

ROOT = local.ROOT
ART = ROOT / "artifacts/local-v331"
DATA = ROOT / "runs/local-v331/generation/Q-D"
OMIT = {
    "organization_protocol",
    "organization_decision",
    "organization_choice",
    "dynamic_contract",
    "fixed_organization",
    "dynamic_organization",
    "actor_delivery_checklist",
}
EXTRA = {"work_product", "work_disposition", "finding", "finding_response", "fixed_reference"}


def read(path):
    return json.loads(path.read_bytes())


def compact(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


@lru_cache(8192)
def tokens(s):
    return len(local.tokenizer("Q").encode(s, add_special_tokens=False))


def render(w):
    return local.tokenizer("Q").apply_chat_template(
        w["messages"],
        tools=w["tools"],
        add_generation_prompt=True,
        tokenize=False,
        **w["chat_template_kwargs"],
    )


def calc(w):
    return len(local.tokenizer("Q").encode(render(w), add_special_tokens=False))


def profile(task):
    td = DATA / task
    calls = [x for x in read(td / "local-calls.json") if x["role"] == "worker"]
    outcomes = [
        s
        for s in read(td / "episode/boundary.json")["outcomes"]
        if s["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
    ]
    seen = Counter()
    tools = Counter()
    by_field = Counter()
    usage = Counter()
    dispatch = Counter()
    accepted = Counter()
    args_used = Counter()
    raw_fields = Counter()
    errors = Counter()
    item_rows = []
    for n, (c, e) in enumerate(zip(calls, outcomes, strict=True), 1):
        q = td / "episode/api" / c["request"]
        w = read(q / "http_request.raw")
        assert e["worker_id"] == c["member"]
        for m in w["messages"]:
            for call in m.get("tool_calls") or []:
                fn = call["function"]
                if isinstance(fn["arguments"], str):
                    fn["arguments"] = json.loads(fn["arguments"])
        row = Counter(requests=1, actual=c["input_tokens"])
        row["rendered"] = calc(w)
        row["abs_difference"] = abs(row["rendered"] - row["actual"])
        row["matching"] = int(row["abs_difference"] == 0)
        user = json.loads(w["messages"][-1]["content"])
        org = user["organization_context"]
        version = org["organization_version"]
        signer = c["member"] == org["final_signer"]
        ctx = user["decision_context"]
        row["no_edit_options"] = int(isinstance(ctx.get("edit_scope"), str))
        row["no_edit_implementer"] = int(
            bool(
                row["no_edit_options"]
                and any("implement" in a["member_assignment"]["duties"] for a in org["assignments"])
            )
        )
        row["signer"] = int(signer)
        for m in w["messages"][:-1]:
            s = m.get("content") or ""
            if m["role"] != "user":
                continue
            if s.startswith("Current work order "):
                order = json.loads(s[len("Current work order ") :])
                row["orders"] += 1
                row["order_status_first"] += order.get("first_action") == "dynamic_status"
                if order["graph_version"] < version:
                    row["old_orders"] += 1
                    row["old_order_fragment_tokens"] += tokens(s)
                continue
            if not s.startswith("{"):
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            if "observation" in obj:
                row["full_snapshots"] += 1
                row["full_with_legacy"] += bool(set(obj["observation"]) & OMIT)
            delta = obj.get("observation_delta")
            if not delta:
                continue
            row["deltas"] += 1
            changed = delta["changed"]
            removed = set(changed) & OMIT
            if not removed:
                continue
            row["legacy_deltas"] += 1
            assert compact(obj) == s
            for key in sorted(removed):
                seen[key] += 1
                old = changed.pop(key)
                if key != "dynamic_organization":
                    continue
                role = old.get("organization_context", {})
                if role.get("organization_version", version) < version:
                    row["older_delta_graphs"] += 1
                    current = {
                        x["package"]["id"]: x["package"]["owner"] for x in org["assignments"]
                    }
                    if any(
                        k in current and v.get("owner") != current[k]
                        for k, v in old.get("work", {}).items()
                    ):
                        row["prior_owner_conflicts"] += 1
                for k, v in old.items():
                    by_field[k] += tokens(compact({k: v}))
            m["content"] = compact(obj)
        row["requests_with_legacy"] = int(row["legacy_deltas"] > 0)
        row["requests_prior_owner_conflicts"] = int(row["prior_owner_conflicts"] > 0)
        row["requests_old_orders"] = int(row["old_orders"] > 0)
        after = calc(w) if row["legacy_deltas"] else row["rendered"]
        row["removed_delta_tokens"] = row["rendered"] - after
        for tool in w["tools"]:
            f = tool["function"]
            tools[f["name"]] += 1
            if f["name"] != "send_message":
                continue
            params = f["parameters"]
            if not set(params["properties"]) & EXTRA:
                continue
            row["messages_with_extra_schema"] += 1
            for key in EXTRA:
                params["properties"].pop(key, None)
            params["allOf"] = [
                cond
                for cond in params.get("allOf", [])
                if not any('"' + key + '"' in compact(cond) for key in EXTRA)
            ]
            if not params["allOf"]:
                params.pop("allOf")
        row["removed_extra_schema_tokens"] = (
            after - calc(w) if row["messages_with_extra_schema"] else 0
        )
        raw = read(q / "http_response.raw")["choices"][0]["message"].get("tool_calls") or []
        for tool in raw:
            fn = tool["function"]
            if fn["name"] == "send_message":
                row["raw_messages"] += 1
                try:
                    payload = json.loads(fn["arguments"])
                except (TypeError, ValueError):
                    row["malformed_message"] += 1
                    continue
                if isinstance(payload, dict):
                    raw_fields.update(payload.keys())
        action = e.get("decision") or {}
        tool = action.get("action")
        if tool:
            dispatch[tool] += 1
            if tool == "send_message":
                args_used.update(action["arguments"].keys())
        resp = e.get("response") or {}
        if resp.get("ok") and tool:
            accepted[tool] += 1
        if resp.get("error"):
            reason = (resp["error"].get("rejection") or {}).get("code") or resp["error"].get("code")
            errors[reason] += 1
            row["error_request_tokens"] += c["total_tokens"]
        if not tool:
            row["no_action"] += 1
        if tool == "submit_integration":
            row["submit_ok"] += bool(resp.get("ok"))
        if (ctx.get("budget") or {}).get("submission_decision") and signer:
            row["sign_windows"] += 1
            row["sign_windows_changed"] += bool(ctx["workspace"]["changed_count"])
        usage.update(row)
        item_rows.append(dict(step=n, request=c["request"], **{k: v for k, v in row.items() if v}))
    return dict(
        task=task,
        counts=usage,
        legacy_fields=seen,
        parts_standalone=by_field,
        offered=tools,
        actions=dispatch,
        accepted=accepted,
        sent_fields=args_used,
        raw_fields=raw_fields,
        errors=errors,
        requests=item_rows,
    )


def main():
    totals = defaultdict(Counter)
    rows = []
    for t in read(ART / "protocol.json")["pilot"]:
        row = profile(t)
        for key, obj in row.items():
            if key not in ("task", "requests"):
                totals[key].update(obj)
        rows.append(row)
        print(
            t,
            row["counts"]["matching"],
            row["counts"]["requests"],
            row["counts"]["removed_delta_tokens"],
            flush=True,
        )
    out = dict(totals=totals, rows=rows)
    (ART / "legacy-exposure.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(totals["counts"])


if __name__ == "__main__":
    main()
