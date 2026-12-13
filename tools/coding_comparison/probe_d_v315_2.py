"""One fresh OSA draft at each original evaluated public state. No graph or Worker execution."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import sys, json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retest_d_v315_2 as batch
from retest_d_v315_2 import base, old, revision
from validate_adaptation_decisions import DecisionClient, token_counter
from proworksim.software_benchmark_deepseek_contract_v105 import MISS_NANOYUAN, OUTPUT_NANOYUAN
from initial_budget_v266 import usage

mid = revision.mid
V = "osa-315-2-draft"
PLAN = batch.DEST / "matched-probe-plan.json"
RESULT = batch.DEST / "matched-probe.json"
ROOT = batch.GEN / "matched-probe"
D = base.GEN / "D"
ORIGINAL = base.DEST / "decision-format-audit.json"
PANEL = old.read(batch.PLAN)
ROWS = {r["instance_id"]: r for r in PANEL["rows"]}


def source(t, n):
    raw = D / t / "episode/osa-api" / n / "http_request.raw"
    w = old.read(raw)
    data = json.loads(w["messages"][-1]["content"])
    assert "repair" not in data
    f = w["tools"][0]["function"]
    options = {k: f["parameters"]["properties"][k]["enum"] for k in mid.FIELDS}
    wire = mid.request(options, data)
    wire["tools"][0]["function"]["name"] = f["name"]
    assert wire["messages"][-1] == w["messages"][-1]
    assert f["name"] == "activate_organization"
    assert all(
        wire[k] == w[k]
        for k in ("temperature", "top_p", "thinking", "model", "tool_choice", "max_tokens")
    )
    base.r.validate_payload(wire, {"activate_organization"}, "agent")
    return wire, options, data["project"]["trigger"]["step"]


def freeze():
    rows = []
    for record in old.read(ORIGINAL)["rows"]:
        task = record["task"]
        if task not in PANEL["paired"] or not record["attempts"]:
            continue
        first = record["attempts"][0]
        wire, _, step = source(task, first["request"])
        assert step == record["step"]
        upper = token_counter().measure(wire)["prompt_tokens"]
        rows.append(
            dict(
                task=task,
                step=step,
                request=first["request"],
                wire=old.identity(wire),
                upper=upper + wire["max_tokens"],
                prior_error=first["error"],
                prior_final=record["status"],
                max_nanoyuan=upper * MISS_NANOYUAN + wire["max_tokens"] * OUTPUT_NANOYUAN,
            )
        )
    bound = sum(x["max_nanoyuan"] for x in rows)
    assert (
        len(rows) == len(set((x["task"], x["step"]) for x in rows)) == 76 and bound <= 3_500_000_000
    )
    old.freeze_file(
        PLAN,
        dict(
            rows=rows,
            implementation=old.digest(Path(__file__)),
            revision=old.digest(Path(mid.__file__)),
            scope="Supplementary paired first replies only. No Workers or graph mutations. Historical control, no redecision.",
            estimated_max_nanoyuan=bound,
            cap=batch.CAP,
        ),
    )
    print(len(rows), bound)


def one(r):
    task, step = r["task"], r["step"]
    lane = V + "-" + str(step)
    wire, options, at = source(task, r["request"])
    if old.identity(wire) != r["wire"] or at != step:
        raise ValueError("Changed request")
    c = DecisionClient.__new__(DecisionClient)
    c.folder = ROOT / task / str(step)
    c.folder.mkdir(parents=True, exist_ok=True)
    c.row = ROWS[task]
    c.arm = lane
    c.ledger = base.CASH
    c.meter = batch.Meter(c.row, lane, r["upper"], path=c.ledger, cash_limit=batch.CAP, version=V)
    record = dict(task=task, step=step, prior_error=r["prior_error"], prior_final=r["prior_final"])
    try:
        incoming = c.ask(wire, "organization")
        call = incoming["choices"][0]["message"].get("tool_calls") or []
        for tool in call:
            fn = tool["function"]
            fn["name"] = "organization" if fn["name"] == "activate_organization" else "invalid"
        action, error, _ = mid.inspect_response(incoming, options, {})
        record.update(status="received", error=error, action=action)
    except Exception as e:
        record.update(status="technical_unknown", error=type(e).__name__)
    record["usage"] = usage(task, lane, path=c.ledger)
    return record


def main():
    if sys.argv[1:] == ["freeze"]:
        return freeze()
    if sys.argv[1:] != ["probe"]:
        raise ValueError("freeze or probe")
    plan = old.read(PLAN)
    if (
        old.digest(Path(__file__)) != plan["implementation"]
        or old.digest(Path(mid.__file__)) != plan["revision"]
    ):
        raise ValueError("Revision drift")
    token_counter()
    with ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(one, plan["rows"]))
    result = dict(
        rows=rows,
        counts=Counter(
            (r["error"] or "valid") if r["status"] == "received" else "unknown" for r in rows
        ),
        tokens=sum(r["usage"].get("settled", {}).get("tokens", 0) for r in rows),
        nanoyuan=sum(r["usage"].get("settled", {}).get("nanoyuan", 0) for r in rows),
    )
    old.save(RESULT, result)
    print(result["counts"], result["tokens"], result["nanoyuan"])


if __name__ == "__main__":
    main()
