"""Two natural decisions per archived public request. Never execute a fabricated continuation."""

from inputs_v381 import ART, CACHE, PREV, r, read, fixed, digest
from proworksim_coding.decision_contract import unique
from jsonschema import Draft7Validator
import json
import sys
from collections import Counter


def prepare():
    data = read(ART / "retrieval.json")
    cards = read(PREV / "libraries.json")["MA"]
    plan = {}
    (CACHE / "decisions").mkdir(exist_ok=True)
    for q, v in sorted(data["confirmation"].items()):
        old = read(r.DATA / "runs" / v["request"])
        s = json.loads(old["messages"][1]["content"])
        assert "experience" not in s and len(old["messages"]) == 2
        ids = data["heldout"][q]["hybrid"]["display"]
        for condition in ["B", "A"] if int(q[1:]) % 2 else ["A", "B"]:
            x = dict(s)
            if condition == "A" and ids:
                x["experience"] = [cards[i] for i in ids]
            payload = dict(
                messages=[
                    old["messages"][0],
                    dict(role="user", content=json.dumps(x, ensure_ascii=False)),
                ],
                tools=old["tools"],
                tool_choice=old["tool_choice"],
                max_tokens=old["max_tokens"],
            )
            key = q + condition
            fixed(CACHE / f"decisions/{key}.json", payload)
            plan[key] = dict(
                sha=digest(payload),
                seed=old["seed"],
                advice=ids if condition == "A" else [],
                group=v["group"],
            )
    fixed(ART / "pairs.json", plan)


def accepted(req, response, *, include_suspended=True):
    if len(response.get("choices", [])) != 1:
        return "choices", None
    choice = response["choices"][0]
    if choice["finish_reason"] == "length":
        return "truncated", None
    calls = choice["message"].get("tool_calls") or []
    if len(calls) != 1:
        return "empty" if not calls else "multiple", None
    definitions = {t["function"]["name"]: t["function"]["parameters"] for t in req["tools"]}
    try:
        fn = calls[0]["function"]
        name = fn["name"]
        args = json.loads(fn["arguments"], object_pairs_hook=unique)
        if name not in definitions or not Draft7Validator(definitions[name]).is_valid(args):
            return "schema", None
    except (ValueError, TypeError, KeyError):
        return "schema", None
    state = json.loads(req["messages"][1]["content"])
    if name == "ROUTE" and args["delivery"] not in state["routable"]:
        return "route", None
    if name in ("ADD_MEMBER", "REVISE_ASSIGNMENT"):
        proposed = [
            (w["job"], w["input_case"])
            for w in (args["assignments"] if name == "ADD_MEMBER" else [args])
        ]
        active = {
            (v["task"].get("focus"), v["task"].get("input_case"))
            for k, v in state["members"].items()
            if k != "A"
            and (
                v["status"] == "active"
                or (include_suspended and name == "REVISE_ASSIGNMENT" and k == args["member"])
            )
            and v["task"].get("basis_tree") == state["owner_tree"]
        }
        if len(set(proposed)) != len(proposed) or active.intersection(proposed):
            return "duplicate", None

    def strip(x):
        if isinstance(x, list):
            return [strip(el) for el in x]
        if isinstance(x, dict):
            return {k: strip(val) for k, val in x.items() if k != "reason"}
        return x

    return "valid", dict(operation=name, arguments=strip(args))


def report():
    plan = read(ART / "pairs.json")
    stats = {k: Counter() for k in "AB"}
    rows = {}
    pairs = Counter()
    for k, v in plan.items():
        req = read(CACHE / f"decisions/{k}.json")
        p = r.DATA / "runs/local-v381o/generation/OSA" / k
        summary = read(p / "summary.json")
        (path,) = p.glob("calls/OSA/*/response.json")
        wire = read(path.with_name("request.json"))
        assert (
            digest(req) == v["sha"]
            and wire["seed"] == v["seed"]
            and all(req[t] == wire[t] for t in req)
        )
        status, op = accepted(req, read(path))
        sc = stats[k[-1]]
        sc.update({status: 1})
        sc.update(
            {t: summary["usage"][t] for t in ("total_tokens", "prompt_tokens", "completion_tokens")}
        )
        if op:
            sc[op["operation"]] += 1
        rows[k] = dict(
            group=v["group"],
            status=status,
            action=op,
            advice=v["advice"],
            total=summary["usage"]["total_tokens"],
        )
    for k in sorted(rows):
        if not k.endswith("A"):
            continue
        a, b = rows[k], rows[k[:-1] + "B"]
        tag = "shown" if a["advice"] else "same_input"
        if a["action"] and b["action"]:
            delta = (
                "same"
                if a["action"] == b["action"]
                else "args"
                if a["action"]["operation"] == b["action"]["operation"]
                else "operation"
            )
        else:
            delta = "only_A" if a["action"] else "only_B" if b["action"] else "both_invalid"
        pairs[tag + "_" + delta] += 1
    out = dict(stats={k: dict(x) for k, x in stats.items()}, rows=rows, pairs=dict(pairs))
    fixed(ART / "decisions.json", out)
    print(stats, pairs)


if __name__ == "__main__":
    {"prepare": prepare, "report": report}[sys.argv[1]]()
