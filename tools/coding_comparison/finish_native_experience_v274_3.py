"""Complete the archived OSA review path from the already paid paired drafts, without worker actions."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import fcntl
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_native_experience_v274_3 as study
from prepare_initial_panel_v266 import ROOT, read, save
from validate_experience_v274 import Paid, GEN
from initial_budget_v266 import usage
from proworksim import software_organization_experience as rules

ART = study.ART / "native-review"
PLAN = ART / "protocol.json"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    parent = read(study.PLAN)
    lib = study.load_library()
    slots = []
    for i, c in enumerate(parent["cases"]):
        state = read(ROOT / c["source"])
        for arm in study.ARMS:
            label = study.REV + "-" + arm
            folder = GEN / label / c["task"] / "api"
            (q,) = sorted(folder.glob("*/request.json"))
            res = q.with_name("response.json")
            v = read(q)
            cards = lib.retrieve(state, validate_resources=True) if arm == "Exp" else []
            expected = study.strategy_wire(study.policy.wire(state), cards)
            if (
                v["payload"]["wire"] != expected
                or rules.identity(expected) != c[arm.lower() + "_wire"]
                or not res.is_file()
            ):
                raise ValueError("Original proposal or presented public snapshot changed")
            slots.append(
                dict(
                    index=i,
                    task=c["task"],
                    arm=arm,
                    source=c["source"],
                    state_hash=c["source_sha256"],
                    request=str(q.relative_to(ROOT)),
                    response=str(res.relative_to(ROOT)),
                    draft_wire=rules.identity(expected),
                    response_sha256=sha256(res.read_bytes()).hexdigest(),
                    cards=cards,
                )
            )
    plan = dict(
        slots=slots,
        ledger=parent["ledger"],
        library=lib.digest,
        base_study=study.REV,
        followup="All original paid drafts retained and replayed exactly. Run unmodified archived policy.assess for subsequent critic and targeted repair; at most one of each phase and at most three additional calls per slot. Distinguish controller fallback from genuine model decisions. No Worker, activation, score or library update.",
        max_new_calls=3 * len(slots),
    )
    save(PLAN, plan)
    return plan


def complete(s, plan, lib):
    t = s["task"]
    arm = s["arm"]
    out = ART / "results" / arm / (t + ".json")
    if out.exists():
        return read(out)
    st = read(ROOT / s["source"])
    resp = ROOT / s["response"]
    if (
        sha256(resp.read_bytes()).hexdigest() != s["response_sha256"]
        or sha256((ROOT / s["source"]).read_bytes()).hexdigest() != s["state_hash"]
    ):
        raise ValueError("Original frozen material changed")
    label = study.REV + "-full-" + arm
    client = Paid(s["index"], t, label, "activate_organization")
    phases = []
    billed = []
    logical = 0

    def ask(wire, phase):
        nonlocal logical
        w = study.strategy_wire(wire, s["cards"])
        if phase in phases:
            raise ValueError("Repeated live review phase")
        phases.append(phase)
        if phase == "draft":
            if (
                rules.identity(w) != s["draft_wire"]
                or w != read(ROOT / s["request"])["payload"]["wire"]
            ):
                raise ValueError("Different paid draft")
            body = read(resp)
        else:
            if phase not in {"critic", "targeted_repair", "repair_review"}:
                raise ValueError("Unexpected phase")
            # Replay only what would fit in this public state's remaining total allowance.
            measure = client.backend.counter.measure(w)
            if (
                logical + measure["prompt_tokens"] + w["max_tokens"]
                > st["resources"]["available_tokens"]
            ):
                raise ValueError("Archived state resource ceiling")
            rid = client.meter.slot + ":" + phase
            p = next(
                (
                    q
                    for q in (client.folder / "api").glob("*/request.json")
                    if read(q)["payload"]["request_id"] == rid
                ),
                None,
            )
            if p:
                if read(p)["payload"]["wire"] != w or not p.with_name("response.json").is_file():
                    raise ValueError("Prior phase has no matching receipt")
                body = read(p.with_name("response.json"))
            else:
                body = client.backend.post(
                    "/chat/completions",
                    dict(
                        team_slot_id=client.meter.slot,
                        member_id="member_001",
                        usage_id="agent",
                        request_id=rid,
                        wire=w,
                    ),
                )
            billed.append(phase)
        logical += body["usage"]["total_tokens"]
        return body

    with (client.folder / "review-run.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if out.exists():
            return read(out)
        first = read(study.ART / "replies" / arm / (t + ".json"))
        rec = dict(
            task=t,
            arm=arm,
            draft_status=first["status"],
            draft_unchanged=True,
            status="technical_unknown",
        )
        try:
            proposal, trace = study.policy.assess(st, ask)
            candidate = study.policy.checked(st, proposal)
            fallback = next((v for v in trace if v["phase"] == "controller_abstention"), None)
            ops = (candidate or {}).get("operations", [])
            mentions = set(
                re.findall(r"(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])", json.dumps(proposal))
            )
            cited = [v["rule_id"] for v in s["cards"] if v["rule_id"] in mentions]
            op_names = {v["operation"] for v in ops}
            same_direction = [
                c
                for c in cited
                if (
                    proposal["choice"] == "KEEP"
                    if lib.rules[c]["advice"] == "keep"
                    else bool(candidate)
                    and set(rules.ADVICE[lib.rules[c]["advice"]][1]) <= op_names
                )
            ]
            rec.update(
                status="controller_fallback" if fallback else "valid_model_choice",
                choice=proposal["choice"],
                operations=ops,
                decision_kind="CHANGE" if candidate else proposal["choice"],
                fallback=fallback,
                cited=cited,
                direction_matched=same_direction,
                trace_phases=[v["phase"] for v in trace],
            )
        except Exception as e:
            rec.update(error=str(e).splitlines()[0][:450] or type(e).__name__)
        rec.update(
            phases=phases,
            additional_phases=billed,
            logical_tokens_including_original=logical,
            usage=usage(t, label, path=ROOT / plan["ledger"]),
        )
        save(out, rec)
    return rec


def run():
    plan = read(PLAN)
    lib = study.load_library()
    if lib.digest != plan["library"]:
        raise ValueError("Frozen library changed")
    with ThreadPoolExecutor(5) as pool:
        records = list(pool.map(lambda s: complete(s, plan, lib), plan["slots"]))
    pairs = []
    for c in read(study.PLAN)["cases"]:
        a, b = [
            next(r for r in records if r["task"] == c["task"] and r["arm"] == arm)
            for arm in study.ARMS
        ]
        valid = all(x["status"] == "valid_model_choice" for x in (a, b))
        pairs.append(
            dict(
                task=c["task"],
                two_model_choices=valid,
                base=a.get("choice"),
                exp=b.get("choice"),
                base_provenance=a["status"],
                exp_provenance=b["status"],
                same_choice=a["choice"] == b["choice"] if valid else None,
                same_operations=a["operations"] == b["operations"] if valid else None,
                cited=b.get("cited", []),
                direction_matched=b.get("direction_matched", []),
            )
        )
    bills = [r.get("usage", {}).get("settled", {}) for r in records]
    stats = {
        a: {
            k: sum(r["arm"] == a and r["status"] == k for r in records)
            for k in ("valid_model_choice", "controller_fallback", "technical_unknown")
        }
        for a in study.ARMS
    }
    save(
        ART / "summary.json",
        dict(
            stats=stats,
            pairs=pairs,
            additional_usage={
                k: sum(r.get(k, 0) for r in bills) for k in ("calls", "tokens", "nanoyuan")
            },
            reused_drafts=len(records),
            worker_runs=0,
            task_quality_effect=None,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        run()
