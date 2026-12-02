"""Replay each newly observed truncated OSA draft and change only its single permitted repair request."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_access_cuts_v264_1 as audit
import run_react_access_v264_1 as batch

V = "osa-access-repair-wire-v264-1-r1"
ART = batch.ART / "repair-replay"
OUT = batch.cash.RUN / "generation" / V
LIMIT = 80_000


def evidence(site):
    task = site["task"]
    row = next(c for c in batch.read(batch.PLAN)["cases"] if c["task"] == task)
    projection = batch.clone_function(
        batch.panel.screen.public_checkpoint,
        {
            **vars(batch.panel.screen),
            "OUT": OUT / "projection",
            "bank": lambda *_: (row["task_row"], row["bank"]),
        },
    )
    state, _, _ = projection(batch.ROOT / site["source"], task, site["cut"]["trigger"])
    state["resources"]["available_tokens"] = batch.TEAM - site["cut"]["logical_prefix"]
    original = {}
    for response in sorted((audit.OUT / task / "api").glob("*/response.json")):
        record = batch.read(response.with_name("request.json"))["payload"]
        original[record["request_id"].rsplit(":", 1)[-1]] = (record["wire"], response)
    return state, original


def freeze():
    assert not (ART / "protocol.json").exists()
    prior = {r["task"]: r for r in batch.read(audit.ART / "outcomes.json")}
    selected = []
    for site in batch.read(audit.ART / "protocol.json")["sites"]:
        data = prior[site["task"]]
        if not data.get("controller_abstention") or not any(
            r["phase"] == "draft" and "error" in r for r in data["phases"]
        ):
            continue
        state, original = evidence(site)
        old, draft = original["draft"]
        answer = batch.read(draft)
        assert old == batch.policy.wire(state) and answer["choices"][0]["finish_reason"] == "length"
        oldrepair, reply = original["targeted_repair"]
        schema = oldrepair["tools"][0]["function"]["parameters"]
        orig = batch.policy.initial.parse(batch.read(reply))
        if orig.get("choice") not in state["candidates"] or {"product", "cost"} & set(
            schema["properties"]
        ):
            continue
        review = batch.clone_function(batch.policy.initial.repair_wire, batch.policy.ctx)
        repaired = review(
            state, {}, [{"field": "choice", "reason": "first draft could not be parsed"}]
        )
        batch.validate_payload(repaired, {"activate_organization"}, "agent")
        current = repaired["tools"][0]["function"]["parameters"]
        assert {"product", "cost"} <= current["properties"].keys()
        validator = batch.Draft202012Validator(current)
        assert not validator.is_valid(orig)
        assert validator.is_valid({**orig, "choice": "KEEP"})
        scoped = review(state, orig, [{"field": "cost", "reason": "incomplete estimate"}])
        assert set(scoped["tools"][0]["function"]["parameters"]["properties"]) == {"cost"}
        switch = review(state, orig, [{"field": "choice", "reason": "unavailable option"}])
        assert set(switch["tools"][0]["function"]["parameters"]["properties"]) == {
            "choice",
            "product",
            "cost",
        }
        selected.append(
            dict(
                **site,
                original_draft=str(draft.relative_to(batch.ROOT)),
                draft_sha256=batch.file_hash(draft),
                original_completion_tokens=answer["usage"]["completion_tokens"],
                original_repair_absent_fields=["product", "cost"],
                cpu_rules_checked=True,
            )
        )
    batch.save(
        ART / "protocol.json",
        dict(
            version=V,
            sites=selected,
            driver_sha256=batch.file_hash(Path(__file__)),
            policy_sha256=batch.file_hash(Path(batch.policy.initial.__file__)),
            design="Reuse the identical paid draft and test the revised single repair with identical public state and 2048 output cap. At most one repair and one conditional critic. No newly generated draft, worker or official score. Include every new truncated draft for which the previous repair tool made CHANGE unrepresentable. Full potential triad plus the limited retry must fit the same ledger.",
        ),
    )
    print("Frozen replay cases", len(selected), flush=True)


def run():
    proto = batch.read(ART / "protocol.json")
    assert proto["driver_sha256"] == batch.file_hash(Path(__file__)) and proto[
        "policy_sha256"
    ] == batch.file_hash(Path(batch.policy.initial.__file__))
    assert not (ART / "outcomes.json").exists()
    results = []
    for site in proto["sites"]:
        t = site["task"]
        state, old = evidence(site)
        wire, draft = old["draft"]
        assert batch.file_hash(draft) == site["draft_sha256"]
        new = batch.clone_function(
            batch.cash.admit_block,
            {
                **vars(batch.cash),
                "LIMIT": state["resources"]["available_tokens"] + (LIMIT + 2) // 3,
            },
        )
        if not new(t, arms=3, version=V, cap=batch.CAP):
            results.append(dict(task=t, status="whole_block_budget_unavailable"))
            continue
        meter = None
        phases = []
        try:
            meter = batch.panel.MeteredCalls(t, site["billing_index"], V, LIMIT, OUT / t)

            def ask(request, phase):
                if phase == "draft":
                    if request != wire:
                        raise ValueError("First decision request changed")
                    return batch.read(draft)
                if phase not in {"targeted_repair", "critic"} or phase in phases:
                    raise ValueError("Only one repair and its conditional critic are permitted")
                phases.append(phase)
                return meter.ask(request, phase)

            decision, trace = batch.policy.assess(state, ask)
            batch.policy.compile_choice(state, decision)
            results.append(
                dict(
                    task=t,
                    status="decision_checked",
                    choice=decision["choice"],
                    controller_abstention=any(x["phase"] == "controller_abstention" for x in trace),
                    decision=decision,
                    trace=trace,
                    new_calls=phases,
                    new_tokens=meter.spent,
                    activated=False,
                )
            )
        except Exception as e:
            results.append(
                dict(
                    task=t,
                    status="technical_unknown",
                    error=type(e).__name__ + ": " + str(e),
                    calls=phases,
                )
            )
        finally:
            with batch.cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (batch.cash.hold(t, V),),
                )
    batch.save(ART / "outcomes.json", results)
    print([(r["task"], r["status"], r.get("choice")) for r in results], flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("freeze | run")
