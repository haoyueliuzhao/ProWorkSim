"""Arm-blind quality review of four frozen decisions at each of twelve historical sites."""

from collections import Counter, defaultdict
from pathlib import Path
import re, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import digest, identity, jobs, obj, paid, read, save, ROOT
import validate_adaptation_decisions as experiment

AREA = experiment.DEST / "quality"
OPEN = (
    "public_work_coverage",
    "accountability",
    "dependency_accuracy",
    "capability_fit",
    "resource_fit",
    "verification_and_delivery_path",
)
DYN = (
    "correct_reading_of_evidence",
    "need_to_intervene",
    "response_fit",
    "feasible_producer_receiver_and_check",
)
PROMPT = """You are a blind independent reviewer of four proposed arrangements for the same public coding task. The authors and experience conditions are hidden. Grade each dimension 0=contradicted or missing, 1=partly supported, 2=specific and supported, -1=not assessable. Equal choices should receive equal scores. A simple KEEP can be best when the existing owner has a viable next step. A controller abstention is not a positive policy decision. A planned check, changed graph or asserted benefit is not an actual useful product. Use only the source material and cite an observable reason for each reviewed proposal. You do not execute any action."""


def rubric(phase):
    return obj(
        dict(
            ratings=dict(
                type="array",
                minItems=4,
                maxItems=4,
                items=obj(
                    dict(
                        label=dict(type="string", enum=["p", "q", "r", "s"]),
                        scores=obj(
                            {
                                x: {"type": "integer", "minimum": -1, "maximum": 2}
                                for x in (OPEN if phase == "opening" else DYN)
                            }
                        ),
                        reason={"type": "string"},
                    )
                ),
            )
        )
    )


def freeze():
    plan = read(experiment.DEST / "protocol.json")
    p = AREA / "protocol.json"
    if not p.exists():
        save(
            p,
            dict(
                source=digest(experiment.DEST / "protocol.json"),
                rubrics={s: rubric(s) for s in ("opening", "dynamic")},
                prompt=identity(PROMPT),
                arms_masked="Per-task digest permutation; no terminal grading, cost, cards, formal slot labels or future actions. Opening dimensions are rated by an independent model and reported apart from structural validator checks. Dynamic offspring, adoption and correct delivery remain unobserved.",
                execution=digest(__file__),
            ),
        )


def clean(obj_):
    if isinstance(obj_, list):
        return [clean(x) for x in obj_]
    if isinstance(obj_, dict):
        return {
            k: clean(v)
            for k, v in obj_.items()
            if k
            not in {
                "cited",
                "organization_experience",
                "reason",
                "simpler_alternative",
                "historical_contract",
            }
        }
    if isinstance(obj_, str):
        return re.sub(r"\b[0-9a-f]{16,64}\b", "[ref]", obj_)
    return obj_


def score(row):
    task = row["task"]
    phase = row["phase"]
    state = read(ROOT / row["source"])
    if phase == "opening":
        context = {
            k: state[k]
            for k in (
                "issue",
                "code",
                "relations",
                "confirmed_prerequisites",
                "obligations",
                "team_tokens",
                "member_pool",
                "candidate_member",
            )
        }
    else:
        context = {
            k: state[k]
            for k in ("project_graph", "obligation_graph", "organization_graph", "resources")
        }
    arms = sorted(experiment.ARMS, key=lambda a: identity(["v278-arm-mask", task, a]))
    mask = dict(zip(("p", "q", "r", "s"), arms))
    choices = []
    for label, a in mask.items():
        d = read(experiment.DEST / "results" / a / (task + ".json"))
        if phase == "opening":
            proposed = clean(d.get("plan", {}))
        else:
            proposed = dict(
                choice=d.get("choice"),
                operations=d.get("operations"),
                product=(d.get("proposal") or {}).get("product", {}),
            )
        choices.append(dict(label=label, disposition=d["status"], proposed=proposed))
    res = paid(
        "v278-blind-quality",
        task,
        PROMPT,
        dict(phase=phase, public_state=context, choices=choices),
        rubric(phase),
        output=3600,
    )
    ratings = res.get("answer", {}).get("ratings", [])
    if set(mask) != {x["label"] for x in ratings}:
        ratings = []
    scored = {mask[x["label"]]: dict(scores=x["scores"], reason=x["reason"]) for x in ratings}
    save(
        AREA / "sites" / (task + ".json"),
        dict(
            task=task,
            phase=phase,
            mapping=mask,
            status="rated" if len(scored) == 4 else "review_unknown",
            scored=scored,
        ),
    )
    return scored


def report():
    p = read(experiment.DEST / "protocol.json")
    data = []
    q = []
    stats = {}
    pairs = []
    for row in p["rows"]:
        t = row["task"]
        phase = row["phase"]
        rs = {}
        quality = read(AREA / "sites" / (t + ".json"))
        for a in experiment.ARMS:
            r = read(experiment.DEST / "results" / a / (t + ".json"))
            u = r["usage"].get("settled", {})
            scores = quality["scored"].get(a, {}).get("scores", {})
            val = sum(scores.values()) if scores and all(x >= 0 for x in scores.values()) else None
            rs[a] = val
            ops = [x.get("operation") for x in r.get("operations", [])]
            data.append(
                dict(
                    task=t,
                    arm=a,
                    phase=phase,
                    status=r["status"],
                    shown=r["shown"],
                    cited=r.get("cited", []),
                    action=r.get("choice"),
                    ops=ops,
                    quality=val,
                    dimensions=scores,
                    workers=r.get("quality", {}).get("workers"),
                    calls=u.get("calls", 0),
                    tokens=u.get("tokens", 0),
                    nanoyuan=u.get("nanoyuan", 0),
                )
            )
        # Matched active minus inactive memory, keeping stage-irrelevant replication strata visible.
        contrasts = [("B", "A"), ("D", "C")] if phase == "opening" else [("C", "A"), ("D", "B")]
        for on, off in contrasts:
            pairs.append(
                dict(
                    task=t,
                    phase=phase,
                    contrast=on + "-" + off,
                    delta=rs[on] - rs[off] if rs[on] is not None and rs[off] is not None else None,
                )
            )
    for phase in ("opening", "dynamic"):
        stats[phase] = {}
        for a in experiment.ARMS:
            rows = [r for r in data if r["phase"] == phase and r["arm"] == a]
            vals = [r["quality"] for r in rows if r["quality"] is not None]
            stats[phase][a] = dict(
                planned=len(rows),
                dispositions=dict(Counter(r["status"] for r in rows)),
                experience_shown=sum(bool(r["shown"]) for r in rows),
                cited=sum(bool(r["cited"]) for r in rows),
                quality_known=len(vals),
                mean_quality=sum(vals) / len(vals) if vals else None,
                mean_dimension={
                    k: sum(v) / len(v) if v else None
                    for k in (OPEN if phase == "opening" else DYN)
                    for v in [[r["dimensions"][k] for r in rows if r["dimensions"].get(k, -1) >= 0]]
                },
                tokens=sum(r["tokens"] for r in rows),
                calls=sum(r["calls"] for r in rows),
                nanoyuan=sum(r["nanoyuan"] for r in rows),
            )
    qualified = (
        all(
            any(r["phase"] == ph and r["arm"] == a and r["status"] == "model_valid" for r in data)
            for ph in stats
            for a in experiment.ARMS
        )
        and all(any(r["shown"] and r["phase"] == ph for r in data) for ph in stats)
        and all(r["status"] != "technical_unknown" for r in data)
    )
    save(
        experiment.DEST / "results.json",
        dict(
            planned=48,
            states=12,
            stats=stats,
            rows=data,
            paired_quality=pairs,
            decision_feasibility_gate=qualified,
            physical_changes_in_replay=0,
            worker_outcomes=None,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    elif sys.argv[1:] == ["run"]:
        if read(AREA / "protocol.json")["execution"] != digest(__file__):
            raise ValueError("Changed quality rubric")
        jobs(read(experiment.DEST / "protocol.json")["rows"], score)
        report()
