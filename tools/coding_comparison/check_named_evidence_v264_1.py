"""One critic-only comparison on the identical fixed proposal, with two public node receipts added."""

from copy import deepcopy
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_react_access_v264_1 as batch
import replay_truncated_osa_v264_1 as replay
from report_access_v264_1 import software_events

ART = batch.ART / "evidence-critic"
OUT_NAME = "osa-access-evidence-critic-v264-1"
OUT = batch.cash.RUN / "generation" / OUT_NAME
LIMIT = 32_000


def prepare(site, response):
    state, _ = replay.evidence(site)
    task = site["task"]
    proposal = next(p["reply"] for p in response["trace"] if p["phase"] == "targeted_repair")
    source = next(
        f
        for f in (replay.OUT / task / "api").glob("*/request.json")
        if batch.read(f)["payload"]["request_id"].endswith(":critic")
    )
    original = batch.read(source)["payload"]["wire"]
    build = batch.clone_function(batch.policy.initial.critic_wire, batch.policy.ctx)
    revised = build(state, proposal)
    copied = deepcopy(revised)
    body = json.loads(copied["messages"][1]["content"])
    project = body["state"]["project"]
    card = project.pop("test_outcome_comparison")
    project["evidence_keys"].remove("test_outcome_comparison")
    saved = json.loads(original["messages"][1]["content"])
    assert saved == body and original["messages"][0] == revised["messages"][0]
    assert {k: v for k, v in original.items() if k != "messages"} == {
        k: v for k, v in revised.items() if k != "messages"
    }
    assert card["earlier"]["node_outcome"] == "passed" and card["later"]["node_outcome"] == "failed"
    assert card["earlier"]["journal_evidence_sha256"] and card["later"]["journal_evidence_sha256"]
    metadata = software_events(batch.ROOT / site["source"] / "world/control/state.json")
    trig = site["cut"]["trigger"]
    for wrong in (
        {**trig, "target": "not-an-executed-test"},
        {**trig, "member": "unrelated-worker"},
        {**trig, "source": trig["previous"]["source"]},
    ):
        assert batch.public_tests.named_outcome_comparison(metadata, wrong) is None
    return revised, card, source


def freeze():
    assert not (ART / "protocol.json").exists()
    previous = {r["task"]: r for r in batch.read(replay.ART / "outcomes.json")}
    cases = []
    for site in batch.read(replay.ART / "protocol.json")["sites"]:
        data = previous[site["task"]]
        if (
            not any(r["phase"] == "critic" for r in data.get("trace", []))
            or site["proof"]["kind"] != "same_named_node"
        ):
            continue
        req, card, old = prepare(site, data)
        batch.validate_payload(req, {"activate_organization"}, "agent")
        cases.append(
            dict(
                site=site,
                card=card,
                wire_sha=batch.panel.screen.digest(req),
                original_critic_request=batch.file_hash(old),
                only_added_information_checked=True,
            )
        )
    batch.save(
        ART / "protocol.json",
        dict(
            version=OUT_NAME,
            cases=cases,
            driver_sha256=batch.file_hash(Path(__file__)),
            design="One independent critic call for each previously reviewed proposal with a corroborated named test flip, once. The previous proposal, messages excluding this public evidence card and index entry, tool, model and sampling are identical. No generator, patch activation or scoring. Interpret any change descriptively; the critic is sampled independently.",
        ),
    )
    print("Frozen same-proposal critic controls", len(cases), flush=True)


def run():
    plan = batch.read(ART / "protocol.json")
    assert (
        plan["driver_sha256"] == batch.file_hash(Path(__file__))
        and not (ART / "outcomes.json").exists()
    )
    previous = {r["task"]: r for r in batch.read(replay.ART / "outcomes.json")}
    results = []
    for c in plan["cases"]:
        site = c["site"]
        t = site["task"]
        reserve = batch.clone_function(
            batch.cash.admit_block,
            {
                **vars(batch.cash),
                "LIMIT": batch.TEAM - site["cut"]["logical_prefix"] + (LIMIT + 2) // 3,
            },
        )
        if not reserve(t, arms=3, version=OUT_NAME, cap=batch.CAP):
            results.append(dict(task=t, status="whole_block_budget_unavailable"))
            continue
        try:
            wire, _, _ = prepare(site, previous[t])
            assert batch.panel.screen.digest(wire) == c["wire_sha"]
            meter = batch.panel.MeteredCalls(t, site["billing_index"], OUT_NAME, LIMIT, OUT / t)
            verdict = batch.policy.initial.parse(meter.ask(wire, "critic"))
            batch.Draft202012Validator(wire["tools"][0]["function"]["parameters"]).validate(verdict)
            results.append(
                dict(
                    task=t,
                    status="critic_checked",
                    new_tokens=meter.spent,
                    findings=verdict["findings"],
                    original_findings=next(
                        x["reply"]["findings"]
                        for x in previous[t]["trace"]
                        if x["phase"] == "critic"
                    ),
                    activated=False,
                )
            )
        except Exception as e:
            results.append(dict(task=t, status="technical_unknown", error=str(e)))
        finally:
            with batch.cash.db() as db:
                db.execute(
                    "update calls set status='released',amount=0 where id=? and status='block_hold'",
                    (batch.cash.hold(t, OUT_NAME),),
                )
    batch.save(ART / "outcomes.json", results)
    print([(x["task"], x["status"]) for x in results], flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("freeze | run")
