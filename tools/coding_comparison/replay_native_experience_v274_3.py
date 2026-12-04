"""Task-disjoint, decision-only replay through the archived OSA writer and candidate validator."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, RUN, read, save
from initial_budget_v266 import usage
from validate_experience_v274 import Paid, GATE
from run_experience_panel_v275 import load_library, strategy_wire
from proworksim import software_osa_decision_v264 as policy
from proworksim import software_organization_experience as rules
from jsonschema import Draft202012Validator

REV = "osa-experience-v274-3"
ART = ROOT / "artifacts" / REV
PLAN = ART / "protocol.json"
ARCHIVES = ("osa-react-v264", "osa-react-v264-1")
ARMS = ("Base", "Exp")


def freeze():
    if PLAN.exists():
        return read(PLAN)
    corpus = read(ROOT / "artifacts/osa-experience-v274/evidence.json")
    excluded = set(corpus["train_tasks"] + corpus["holdout_tasks"] + corpus["excluded_development"])
    candidates = []
    unavailable = []
    seen = set()
    lib = load_library()
    for archive in ARCHIVES:
        # Only the roster is used to recruit. Decisions and task scores are not passed to the new writer.
        tasks = sorted(
            {
                r["task"]
                for r in read(ROOT / "artifacts" / archive / "results.json")["rows"]
                if r["arm"] == "O2"
            }
        )
        for t in tasks:
            if t in excluded or t in seen:
                continue
            seen.add(t)
            folder = RUN / "generation" / archive / t / "O2/episode/decisions"
            src = next(iter(sorted(folder.glob("*/state.json"))), None)
            if src is None:
                unavailable.append(dict(task=t, reason="no archived O2 decision state"))
                continue
            state = read(src)
            wire = policy.wire(state)
            cards = lib.retrieve(state, validate_resources=True)
            a = strategy_wire(wire, [])
            b = strategy_wire(wire, cards)
            assert (
                a["tools"] == b["tools"] == wire["tools"] and a["messages"][0] == b["messages"][0]
            )
            before = json.loads(a["messages"][1]["content"])
            after = json.loads(b["messages"][1]["content"])
            assert (
                before.pop("organization_experience") == []
                and after.pop("organization_experience") == cards
                and before == after
            )
            candidates.append(
                dict(
                    task=t,
                    archive=archive,
                    opportunity=int(src.parent.name),
                    source=str(src.relative_to(ROOT)),
                    source_sha256=sha256(src.read_bytes()).hexdigest(),
                    public_state_digest=rules.identity(wire),
                    options=len(state["candidates"]),
                    base_wire=rules.identity(a),
                    exp_wire=rules.identity(b),
                    shown=[c["rule_id"] for c in cards],
                )
            )
    previous = read(GATE)
    plan = dict(
        revision=REV,
        model="deepseek-flash",
        thinking=False,
        library=lib.digest,
        cases=candidates,
        absent_states=unavailable,
        roster=len(seen),
        max_provider_calls=len(candidates) * 2,
        selection="All distinct O2 tasks in the two named historical archives outside the 47 library/holdout and 12 prospective tasks. First chronological actual decision state, regardless of retrieval or prior outcome.",
        contrast="Paired native v264 proposal, identical schema and public state. Exp alone receives optional frozen cards with a shared instruction. One call each, no critic, repair or worker rollout. Count invalid proposals on the planned denominator.",
        primary="Native schema and candidate compiler acceptance; among accepted pairs compare exact choices and executable changes, and any explicitly cited card with a matching action direction.",
        interpretation="Historical choice is joined only after replay. It is agreement, not a target label. No claim about actual application, delivered artifacts, or official task scores.",
        ledger=previous["ledger"],
        cash_ceiling_nanoyuan=previous["cash_ceiling_nanoyuan"],
    )
    save(PLAN, plan)
    return plan


def one(index, case, arm, plan, lib):
    t = case["task"]
    label = REV + "-" + arm
    out = ART / "replies" / arm / (t + ".json")
    if out.exists():
        return read(out)
    src = ROOT / case["source"]
    if (
        sha256(src.read_bytes()).hexdigest() != case["source_sha256"]
        or lib.digest != plan["library"]
    ):
        raise ValueError("Frozen replay inputs changed")
    st = read(src)
    cards = lib.retrieve(st, validate_resources=True) if arm == "Exp" else []
    wire = strategy_wire(policy.wire(st), cards)
    if rules.identity(wire) != case[arm.lower() + "_wire"]:
        raise ValueError("Wire changed")
    client = Paid(index, t, label, "activate_organization")
    rec = dict(
        task=t,
        arm=arm,
        shown=[c["rule_id"] for c in cards],
        wire=rules.identity(wire),
        status="technical_unknown",
    )
    with (client.folder / "native-replay.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if out.exists():
            return read(out)
        rid = client.meter.slot + ":native-proposal"
        recorded = next(
            (
                p
                for p in (client.folder / "api").glob("*/request.json")
                if read(p)["payload"]["request_id"] == rid
            ),
            None,
        )
        try:
            if recorded:
                if (
                    read(recorded)["payload"]["wire"] != wire
                    or not recorded.with_name("response.json").exists()
                ):
                    raise RuntimeError("Prior paid response unmatched; do not redispatch")
                body = read(recorded.with_name("response.json"))
            else:
                body = client.backend.post(
                    "/chat/completions",
                    dict(
                        team_slot_id=client.meter.slot,
                        member_id="member_001",
                        usage_id="agent",
                        request_id=rid,
                        wire=wire,
                    ),
                )
            rec["response_id"] = body["id"]
            rec["status"] = "invalid_proposal"
            d = policy.initial.parse(body)
            Draft202012Validator(wire["tools"][0]["function"]["parameters"]).validate(d)
            candidate = policy.checked(st, d)
            compiled = policy.compile_choice(st, d)
            operations = (candidate or {}).get("operations", [])
            ops = {v["operation"] for v in operations}
            # Never count a reference echoed from the input; examine the writer's complete chosen proposal only.
            mentions = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])", json.dumps(d)))
            cited = [card["rule_id"] for card in cards if card["rule_id"] in mentions]
            aligned = [
                c
                for c in cited
                if (
                    d["choice"] == "KEEP"
                    if lib.rules[c]["advice"] == "keep"
                    else bool(candidate) and set(rules.ADVICE[lib.rules[c]["advice"]][1]) <= ops
                )
            ]
            rec.update(
                status="compiled",
                choice=d["choice"],
                decision_kind="CHANGE" if candidate else d["choice"],
                operations=operations,
                compiled_digest=rules.identity(compiled),
                comparison=d["comparison"],
                cited=cited,
                direction_matched=aligned,
            )
        except Exception as e:
            rec["error"] = str(e).splitlines()[0][:450] or type(e).__name__
        rec["usage"] = usage(t, label, path=ROOT / plan["ledger"])
        save(out, rec)
    return rec


def run():
    plan = read(PLAN)
    lib = load_library()
    jobs = [(i, c, a, plan, lib) for i, c in enumerate(plan["cases"]) for a in ARMS]
    with ThreadPoolExecutor(5) as pool:
        replies = [f.result() for f in as_completed([pool.submit(one, *job) for job in jobs])]
    pairs = []
    for c in plan["cases"]:
        t = c["task"]
        a, b = [next(r for r in replies if r["task"] == t and r["arm"] == arm) for arm in ARMS]
        valid = all(r["status"] == "compiled" for r in (a, b))
        past = read((ROOT / c["source"]).with_name("decision.json"))
        pairs.append(
            dict(
                task=t,
                compiled_pair=valid,
                base=a.get("choice"),
                experience=b.get("choice"),
                same_choice=a["choice"] == b["choice"] if valid else None,
                same_operations=(
                    a["operations"] == b["operations"] and a["decision_kind"] == b["decision_kind"]
                )
                if valid
                else None,
                original_decision=past.get("status"),
                shown=b["shown"],
                cited=b.get("cited"),
                direction_matched=b.get("direction_matched"),
            )
        )
    paid = [r.get("usage", {}).get("settled", {}) for r in replies]
    save(
        ART / "results.json",
        dict(
            eligible=len(pairs),
            absent_states=plan["absent_states"],
            pairs=pairs,
            compiled={
                arm: sum(r["status"] == "compiled" for r in replies if r["arm"] == arm)
                for arm in ARMS
            },
            covered=sum(bool(x["shown"]) for x in pairs),
            cited=sum(bool(x["cited"]) for x in pairs),
            matched=sum(bool(x["direction_matched"]) for x in pairs),
            library=lib.digest,
            worker_runs=0,
            official_scores=None,
            usage={k: sum(v.get(k, 0) for v in paid) for k in ("calls", "tokens", "nanoyuan")},
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
