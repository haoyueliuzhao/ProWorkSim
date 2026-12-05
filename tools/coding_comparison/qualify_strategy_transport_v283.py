"""Complete only previously unobserved follow-ups to the original cross-version transport witness."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_memory_v283 as study
from organization_learning_v280 import GEN, ROOT, digest, identity, read, save
from proworksim import software_organization_decision_transport as adapter

OUT = study.OUT / "transport-qualification"
RUN = GEN / "v283-transport-check"


def freeze():
    dest = OUT / "protocol.json"
    if dest.exists():
        return read(dest)
    source = study.OUT / "strategy-transport-replay.json"
    all_records = read(source)
    cases = [
        {
            "arm": r["arm"],
            "site": r["site"],
            "first_new_phase": r["replayed"].removeprefix("requires_new_"),
        }
        for r in all_records["rows"]
        if r["replayed"].startswith("requires_new_")
    ]
    start = study.eng.campaign.account()
    worst = len(cases) * study.CAP * 8000
    if start["pending"] or start["paid"] + worst > study.eng.freeze()["spending_ceiling"]:
        raise ValueError("Diagnostic batch cannot reserve all new phases")
    p = dict(
        source=digest(source),
        formal_results=digest(study.OUT / "results.json"),
        cases=cases,
        original_population=len(all_records["rows"]),
        rule="Reuse only byte-identical original wires and outputs. No new first draft, maximum one genuinely changed critic and one genuinely changed targeted repair for each listed record. No new worker or grading. Original trial unchanged.",
        cash_cap=start["paid"] + worst,
        escrow=worst,
        implementation=digest(Path(__file__)),
        adapter=digest(Path(adapter.__file__)),
    )
    save(dest, p)
    return p


def complete(c, p, sources):
    arm, site = c["arm"], c["site"]
    out = OUT / arm / (site + ".json")
    if out.exists():
        return read(out)
    base = read(study.OUT / "decisions" / arm / (site + ".json"))
    row = sources[base["task"]]
    state = read(ROOT / row["input"])
    engine = study.old.managed.policy if "execution_access" in state else study.old.historical
    client = study.old.DecisionClient(
        RUN / arm / site,
        dict(index=site, instance_id=base["task"]),
        "v283-transport-check-" + arm,
        study.CAP,
        p["cash_cap"],
    )
    calls = []
    new = set()

    def ask(wire, phase):
        original = GEN / "v283" / arm / site / phase / "api"
        submitted = study.old.add_memories(wire, base["cards"])
        prior = list(original.glob("*/response.json"))
        if len(prior) == 1 and identity(submitted) == identity(
            read(prior[0].with_name("request.json"))["payload"]["wire"]
        ):
            body = read(prior[0])
            origin = "identical_original"
        else:
            if (
                phase not in ("critic", "targeted_repair")
                or phase in new
                or (not new and phase != c["first_new_phase"])
            ):
                raise ValueError("Unexpected new phase")
            new.add(phase)
            body = client.ask(submitted, phase)
            origin = "newly_observed"
        reply = adapter.strategy_response(submitted, body)
        calls.append(
            dict(
                phase=phase,
                origin=origin,
                wire=identity(submitted),
                response=identity(body),
                converted=body is not reply,
                usage=body["usage"],
            )
        )
        return reply

    result = dict(
        arm=arm,
        site=site,
        task=base["task"],
        former=base["status"],
        status="technical_unknown",
        calls=calls,
    )
    try:
        proposal, trace = engine.assess(state, ask)
        engine.compile_choice(state, proposal)
        result.update(
            status="controller_fallback"
            if any(x.get("phase") == "controller_abstention" for x in trace)
            else "valid",
            choice=proposal["choice"],
        )
    except Exception as exc:
        result["reason"] = str(exc)[:500]
    save(out, result)
    return result


def run():
    p = freeze()
    if p["implementation"] != digest(Path(__file__)) or p["adapter"] != digest(
        Path(adapter.__file__)
    ):
        raise ValueError("Changed frozen diagnostic")
    sources = {r["task"]: r for r in read(study.OUT / "protocol.json")["rows"]}
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(lambda c: complete(c, p, sources), p["cases"]))
    old = read(study.OUT / "strategy-transport-replay.json")["rows"]
    closed = Counter(r["replayed"] for r in old if not r["replayed"].startswith("requires_new_"))
    closed.update(r["status"] for r in rows)
    usage = Counter()
    for r in rows:
        for call in r["calls"]:
            usage[call["origin"] + "_calls"] += 1
            usage[call["origin"] + "_tokens"] += call["usage"]["total_tokens"]
    save(
        OUT / "results.json",
        dict(
            previously_unobserved_slots=len(rows),
            new_results=Counter(r["status"] for r in rows),
            composed_original_population=closed,
            usage=usage,
            official_task_scores=0,
            changes_to_original_results=0,
            scope="Post-trial diagnostic holding every original first draft fixed. Only novel policy follow-ups are independently generated; no task-solving result.",
        ),
    )


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
