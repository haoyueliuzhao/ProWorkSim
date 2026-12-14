"""Read-only audit of local Worker requests and optional, non-executing prefix probes."""

import sys
import json
import re
import hashlib
from collections import Counter
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local

OUT = local.ROOT / "artifacts/local-v318/tool-audit"
GEN = local.WORK / "generation"
CASE = "pydata__xarray-6599"
SAMPLES = (12, 13, 19, 23, 30)
HINTS = {
    "unchanged": "",
    "list_only": "Use exactly one function from the declared tool list. Never invent or rename a tool.",
    "boundary": "No direct script, shell or Python interpreter is available. Do not try another name or argument for that capability.",
    "alternative": "No direct script, shell or Python interpreter is available. To check behavior, use create_file or replace_file to make a discoverable test function with an assertion. Use run_tests with the disclosed test frontend and the exact repository-relative test path. Zero collected tests are not evidence.",
}


def read(f):
    return json.loads(f.read_bytes())


def calls(folder):
    return [x for x in read(folder / "local-calls.json") if x["role"] == "worker"]


def wire(folder, c):
    d = folder / "episode/api" / c["request"]
    return read(d / "http_request.raw"), read(d / "http_response.raw")


def replay(shortlist=False):
    """Only evaluate the function identifier. No SDK, no execution, no trial mutations."""
    local.configure("G")
    tok = local.tokenizer("G")
    folder = GEN / "G-S" / CASE
    original = calls(folder)
    out = OUT / ("shortlist.json" if shortlist else "prefixes.json")
    if out.exists():
        raise FileExistsError(out)
    variants = (
        {
            "final_names": "Choose exactly one tool name from the complete list below. For behavior checks use a test function with assertions and run_tests. A plain script cannot be run directly. Callable names: "
        }
        if shortlist
        else HINTS
    )
    items = []
    for step in SAMPLES:
        c = original[step - 1]
        q, resp = wire(folder, c)
        allowed = {t["function"]["name"] for t in q["tools"]}
        for label, hint in variants.items():
            if shortlist:
                hint += ", ".join(t["function"]["name"] for t in q["tools"])
            payload = deepcopy(q)
            if hint:
                payload["messages"].append(dict(role="user", content=hint))
            payload.update(return_token_ids=True, max_tokens=128)
            body = local.request("G", "/v1/chat/completions", payload)
            choice = body["choices"][0]
            # Inspect only the decoded function name, not arbitrary generated text.
            raw = tok.decode(choice["token_ids"], skip_special_tokens=False)
            match = re.search(r"<function=([^>\s]+)>", raw)
            name = match.group(1) if match else None
            parsed = [t["function"]["name"] for t in choice["message"].get("tool_calls") or []]
            if body["model"] != c["model"]:
                raise ValueError("Routing mismatch")
            item = dict(
                step=step,
                variant=label,
                request=c["request"],
                original=resp["choices"][0]["message"]["tool_calls"][0]["function"]["name"],
                decoded=name,
                parsed=parsed,
                declared=name in allowed if name else None,
                finish=choice["finish_reason"],
                input=body["usage"]["prompt_tokens"],
                output=body["usage"]["completion_tokens"],
            )
            if shortlist:
                rendered = tok.decode(body["prompt_token_ids"], skip_special_tokens=False)
                menu = rendered.partition("<tools>")[2].partition("</tools>")[0]
                item["rendered_tools"] = sum(f'"{name}"' in menu for name in allowed)
                item["rejection_in_prompt"] = "Unknown tool name" in rendered
            items.append(item)
            print(step, label, name, parsed, flush=True)
    local.dump(
        out,
        dict(
            model=local.model("G"),
            task=CASE,
            seed=local.SEED,
            cap=128,
            notes="function prefix only; no tool is executed",
            hints=variants,
            items=items,
        ),
    )


def audit():
    import ast
    from datetime import datetime, timezone, timedelta

    folder = GEN / "G-S" / CASE
    cutoff = calls(folder)[38]["finished"]
    rejected = {}
    results = {}
    step_by_id = {}
    with (folder / "episode/runtime/experience.jsonl").open() as f:
        for line in f:
            if not line.endswith("\n"):
                break
            ev = json.loads(line)
            a = ev["payload"]
            if ev["kind"] == "model_response":
                step_by_id[a["call_id"]] = int(a["opportunity_id"].rsplit("-", 1)[1])
            if ev["kind"] == "preexecution_action_rejection":
                rejected[a["original_response_id"]] = a
            if ev["kind"] == "model_tool_result":
                results[step_by_id[a["call_id"]]] = a.get("world_response") or {}
    summary = []
    trace = []
    menus = set()
    episode = [c for c in read(folder / "local-calls.json") if c["finished"] <= cutoff]
    all_unknown = []
    for d in sorted(GEN.glob("?-S/*")):
        if not (d / "local-calls.json").exists():
            continue
        subset = [c for c in calls(d) if c["finished"] <= cutoff]
        if not subset:
            continue
        unknown = Counter()
        for n, c in enumerate(subset, 1):
            q, response = wire(d, c)
            assert c["provider_response_id"] == response["id"]
            fns = [x["function"] for x in response["choices"][0]["message"].get("tool_calls") or []]
            menu = [t["function"]["name"] for t in q["tools"]]
            missing = [f["name"] for f in fns if f["name"] not in menu]
            unknown.update(missing)
            if d != folder:
                continue
            menus.add(hashlib.sha256(json.dumps(q["tools"], sort_keys=True).encode()).hexdigest())
            text = [m.get("content") or "" for m in q["messages"]]
            a = dict(
                step=n,
                request=c["request"],
                menu_size=len(menu),
                tools=[f["name"] for f in fns],
                undeclared=missing,
                input=c["input_tokens"],
                output=c["output_tokens"],
                seconds=round(c["seconds"], 3),
                rerun_hints=sum(s.count("Rerun this selection.") for s in text),
            )
            if missing:
                r = rejected[c["provider_response_id"]]
                assert (
                    not r["world_action_executed"]
                    and not r["tool_name_rewritten"]
                    and r["tool_name"] == missing[0]
                )
                assert (
                    r["call_id"] in step_by_id
                    and step_by_id[r["call_id"]] == n
                    and n not in results
                )
                nxt = wire(d, subset[n])[0]
                msg = [m["content"] for m in nxt["messages"]]
                feedback = [
                    j
                    for j, s in enumerate(msg)
                    if s and "public_format_feedback" in s and r["call_id"] in s
                ]
                a.update(
                    rejected_before_execution=True,
                    appears_in_input=any(missing[0] in s for s in text),
                    next_receives_reason=any("Unknown tool name" in msg[j] for j in feedback),
                    later_input_chars=sum(len(t or "") for t in msg[feedback[-1] + 1 :])
                    if feedback
                    else None,
                    argument_keys=list(json.loads(fns[0]["arguments"])),
                )
                all_unknown.append(c)
            if a["tools"] == ["create_file"]:
                args = json.loads(fns[0]["arguments"])
                nodes = list(ast.walk(ast.parse(args["text"])))
                a.update(
                    created=args["path"],
                    test_functions=sum(
                        isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and x.name.startswith("test")
                        for x in nodes
                    ),
                    assertions=sum(isinstance(x, ast.Assert) for x in nodes),
                )
            if a["tools"] == ["run_tests"]:
                resp = results[n]
                out = resp.get("result") or {}
                a.update(
                    selection=json.loads(fns[0]["arguments"]).get("selection"),
                    error=(resp.get("error") or {}).get("message"),
                    executed=out.get("executed"),
                    counts=out.get("counts"),
                    version=(out.get("source_reference") or {}).get("version_id"),
                )
            trace.append(a)
        summary.append(
            dict(model=d.parent.name, task=d.name, calls=len(subset), undeclared=dict(unknown))
        )

    def stats(records):
        return dict(
            calls=len(records),
            input=sum(x["input_tokens"] for x in records),
            output=sum(x["output_tokens"] for x in records),
            total=sum(x["total_tokens"] for x in records),
            cached_input=sum(x["cache_hit_tokens"] or 0 for x in records),
            seconds=round(sum(x["seconds"] for x in records), 2),
        )

    full_runs = []
    for f in sorted((folder / "episode/actor/rpc").glob("*-response.json")):
        if int(f.name.split("-")[0]) > 27:
            continue
        count = f.read_text().count(
            "ImportError: cannot import name 'UndefinedVariableError' from 'pandas.core.computation.ops'"
        )
        if count:
            full_runs.append(dict(receipt=f.name, pandas_import_errors=count))
    record = dict(
        as_of=datetime.fromtimestamp(cutoff, tz=timezone(timedelta(hours=8))).isoformat(),
        coverage=summary,
        task=CASE,
        tool_menu_sha256=sorted(menus),
        worker=stats([x for x in episode if x["role"] == "worker"]),
        including_summary=stats(episode),
        rejected=stats(all_unknown),
        feedback=sum(x.get("next_receives_reason", False) for x in trace),
        full_runs=full_runs,
        steps=trace,
    )
    local.dump(OUT / "trace.json", record)
    print({k: v for k, v in record.items() if k not in ("steps", "coverage")})


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if sys.argv[1:] in (["replay"], ["shortlist"]):
        replay(sys.argv[1] == "shortlist")
    elif sys.argv[1:] == ["audit"]:
        audit()
    else:
        raise SystemExit("Choose audit, replay or shortlist")
