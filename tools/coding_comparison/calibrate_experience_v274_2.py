"""One receipt-grounded anomaly reflection, then paired decision replays on unused held-out tasks."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_experience_v274 import Paid, GATE, state_for, reduced, sample, REPLAY
from prepare_initial_panel_v266 import ROOT, read, save
from initial_budget_v266 import usage
from proworksim import software_initial_organization_v266 as form
from proworksim import software_organization_experience as exp

ART = ROOT / "artifacts/osa-experience-v274-2"
FIRST = ROOT / "artifacts/osa-experience-v274"
PREV = ROOT / "artifacts/osa-experience-v274-1"
FAMILY = "anomaly_response"


def freeze():
    path = ART / "protocol.json"
    if path.exists():
        return read(path)
    data = read(FIRST / "evidence.json")
    used = {c["task"] for c in read(FIRST / "results.json")["cases"]}
    records = data["records"]
    cases = []
    held = sorted(set(data["holdout_tasks"]) - used)
    for task in held:
        choices = [c for c in records if c["task"] == task and "dynamic" == c["phase"]]
        if choices:
            cases.append(
                min(choices, key=lambda c: exp.identity(["v274.2-unused", c["ref"]]))["ref"]
            )
    train = [
        {**c, "ended_delivery": data["runs"][c["outcome_ref"]]["delivery"]}
        for c in records
        if c["split"] == "train"
        and c["phase"] == "dynamic"
        and set(c["signals"]) & {"trigger_failure", "trigger_stalled"}
        and set(c["facts"]) & {"recorded_keep", "recorded_change"}
    ]
    history = [reduced(c) for c in sample(train, 12)]
    plan = dict(
        sources=history,
        holdout=cases,
        unused_tasks=held,
        base_library=read(PREV / "library.json")["version"],
        model="deepseek-flash",
        max_calls=1 + 2 * len(cases),
        scope="one missing-family reflection. An observed action associated with an observed fact is not evidence that the action caused the outcome. Use all previously unused held-out tasks with a recorded public dynamic state, including a no-card case if encountered. No worker dispatch.",
    )
    save(path, plan)
    return plan


def observed(advice, case):
    if advice == "keep":
        return "recorded_keep" in case["facts"]
    return set(exp.ADVICE[advice][1]) <= set(case["operations"])


def generation(plan, lib, sources):
    dest = ART / "reflection.json"
    label = "anomaly-reflection"
    arm = "v274.2-reflect"
    if dest.exists():
        result = read(dest)
    else:
        facts = plan["sources"]
        ids = [c["ref"] for c in facts]
        rule = form.obj(
            dict(
                when=form.array(form.enum(tuple(exp.SIGNALS)), minimum=1),
                advice=form.enum(tuple(exp.ADVICE)),
                observation=form.enum(tuple(sorted(exp.OBSERVATIONS))),
                sources=form.array(form.enum(ids), minimum=1),
            )
        )
        spec = form.obj(dict(rules=dict(type="array", items=rule, minItems=0, maxItems=2)))
        client = Paid(1, label, arm, "reflect_organization")
        result = dict(accepted=[], rejected=[])
        try:
            value = client.call(
                "You reflect on completed organizational decisions. Choose up to two practices that were actually tried. Every cited case must have EACH selected signal, the observation and the proposed operation; KEEP requires a recorded KEEP. Distinguish a receipt from a benefit. Include unsuccessful or KEEP evidence when relevant. Return an empty list if unsupported. Do not write code or use task details.",
                dict(
                    cases=facts,
                    actions={
                        k: {"meaning": v[0], "operations": v[1]} for k, v in exp.ADVICE.items()
                    },
                ),
                spec,
                "reflect",
            )
            for item in value["rules"]:
                try:
                    r = exp.vetted(dict(item, family=FAMILY), sources)
                    if r["observation_strength"] != "E1" or not all(
                        observed(r["advice"], sources[k]) for k in r["sources"]
                    ):
                        raise ValueError("Advice not recorded in all cited episodes")
                    result["accepted"].append(r)
                except ValueError as e:
                    result["rejected"].append(dict(proposal=item, reason=str(e)))
        except Exception as e:
            result["error"] = str(e)[:450]
        result["usage"] = usage(label, arm, path=ROOT / read(GATE)["ledger"])
        save(dest, result)
    for r in result["accepted"]:
        if r["id"] in lib.rules and not lib.rules[r["id"]]["active"]:
            # Keep the old deprecation visible. Reviving a retired rule needs separate review.
            continue
        lib.apply(dict(change="UPVOTE" if r["id"] in lib.rules else "ADD", rule=r))
    return result


def run_case(index, case, branch, lib):
    dest = ART / "replay" / (case["ref"] + "-" + branch + ".json")
    if dest.exists():
        return read(dest)
    state, public, options = state_for(case)
    cards = lib.retrieve(state, validate_resources=True) if branch == "Exp" else []
    label = case["ref"]
    arm = "v274.2-" + branch
    client = Paid(index, label, arm, "select_organization")
    spec = form.obj(
        dict(
            choice=form.enum(list(options)),
            used_experience_ids=form.array(form.TEXT),
            public_reason=form.TEXT,
        )
    )
    out = dict(
        case=label,
        task=case["task"],
        branch=branch,
        shown=[r["rule_id"] for r in cards],
        state=exp.identity([public, options]),
    )
    try:
        answer = client.call(
            REPLAY, dict(public=public, feasible_options=options, experiences=cards), spec, "choose"
        )
        ids = list(dict.fromkeys(answer["used_experience_ids"]))
        if set(ids) - set(out["shown"]):
            raise ValueError("Reference not presented")
        choice = answer["choice"]
        ops = set(options[choice])
        out.update(
            choice=choice,
            cited=ids,
            aligned=[
                i
                for i in ids
                if (
                    choice == "KEEP"
                    if lib.rules[i]["advice"] == "keep"
                    else set(exp.ADVICE[lib.rules[i]["advice"]][1]) <= ops
                )
            ],
            reason=answer["public_reason"],
        )
    except Exception as e:
        out["error"] = str(e)[:450]
    out["usage"] = usage(label, arm, path=ROOT / read(GATE)["ledger"])
    save(dest, out)
    return out


def run():
    plan = freeze()
    sources = {c["ref"]: c for c in read(FIRST / "evidence.json")["records"]}
    lib = exp.Library(sources, read(PREV / "library.json")["events"])
    if lib.digest != plan["base_library"]:
        raise ValueError("Library changed")
    reflection = generation(plan, lib, sources)
    save(ART / "library.json", dict(version=lib.digest, events=lib.events, rules=lib.rules))
    jobs = [(i, sources[k], b, lib) for i, k in enumerate(plan["holdout"]) for b in ("Base", "Exp")]
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda x: run_case(*x), jobs))
    pairs = []
    for key in plan["holdout"]:
        base, exam = [
            next(r for r in replies if r["case"] == key and r["branch"] == b)
            for b in ("Base", "Exp")
        ]
        assert base["state"] == exam["state"] and not base["shown"]
        pairs.append(
            dict(
                task=exam["task"],
                baseline=base.get("choice"),
                experience=exam.get("choice"),
                shown=exam["shown"],
                cited=exam.get("cited"),
                aligned=exam.get("aligned"),
                errors=[r["error"] for r in (base, exam) if "error" in r],
            )
        )
    bills = [r.get("usage", {}).get("settled", {}) for r in [reflection, *replies]]
    active = [v for v in lib.rules.values() if v["active"] and v["observation_strength"] == "E1"]
    save(
        ART / "results.json",
        dict(
            pairs=pairs,
            library_version=lib.digest,
            eligible_rules=len(active),
            families=sorted({v["family"] for v in active}),
            formation_effect=None,
            worker_actions=0,
            usage={k: sum(r.get(k, 0) for r in bills) for k in ("calls", "tokens", "nanoyuan")},
        ),
    )


def audit_anomaly_sources():
    """Describe only what was actually observed in the training split; no new rules or model calls."""
    from collections import Counter

    records = [
        v
        for v in read(FIRST / "evidence.json")["records"]
        if v["split"] == "train"
        and v["phase"] == "dynamic"
        and {"trigger_failure", "trigger_stalled"} & set(v["signals"])
    ]
    decisions = Counter()
    groups = {}
    for rec in records:
        decision = read(ROOT / rec["source"])["status"]
        decisions[decision] += 1
        if decision != "CHANGE":
            continue
        ops = tuple(rec["operations"])
        group = groups.setdefault(ops, dict(refs=[], tasks=set(), formed=0, adopted=0, verified=0))
        group["refs"].append(rec["ref"])
        group["tasks"].add(rec["task"])
        for name in ("formed", "adopted", "verified"):
            group[name] += int(name in rec["facts"])
    save(
        ART / "anomaly-sources.json",
        dict(
            tasks=len({r["task"] for r in records}),
            opportunities=len(records),
            decisions=dict(decisions),
            groups=[
                dict(
                    operations=list(ops),
                    **{k: v for k, v in g.items() if k != "tasks"},
                    distinct_tasks=len(g["tasks"]),
                )
                for ops, g in sorted(groups.items())
            ],
            scope="Only held-in, pre-existing receipt types. Missing formal product or verification is not evidence of no real contribution. Multiple decisions can belong to the same task.",
            library_modified=False,
            model_calls=0,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["audit-sources"]:
        audit_anomaly_sources()
    else:
        run()
