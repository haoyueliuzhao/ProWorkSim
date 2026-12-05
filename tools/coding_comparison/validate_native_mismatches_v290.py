"""Secondary blinded mismatch assessment of the same independently collected native prefixes."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate_pattern_retrieval_v288 as study
from collect_pattern_sites_v288 import OUT
from organization_learning_v280 import read, save, digest, identity
from proworksim import software_graph_mismatch_candidates as observer
from jsonschema import Draft202012Validator

DEST = OUT / "v290/native"
CATS = ("project", "organization", "project_organization", "none", "unknown")
PROMPT = """Assess this anonymous live software team state for a checkable inconsistency. Compare project facts, work obligations and organization. CONFIRMED needs a specific mismatch that actually impedes a named obligation, citing public fields. A missing optional reviewer, an early search, or an isolated failed test does not establish a contradiction. NORMAL means evidence of ordinary progress without a demonstrated inconsistency, UNKNOWN when relevant evidence cannot decide. Distinguish project state inconsistency, organization inconsistency, and mismatch between the two. Give a short mechanism description and the strongest normal alternative. Independently say whether organizational intervention is warranted. No hidden outcome or detector output is available."""
SCHEMA = study.prev.OBJ(
    verdict=study.prev.ENUM(["CONFIRMED", "NORMAL", "UNKNOWN"]),
    category=study.prev.ENUM(CATS),
    fields=study.prev.eng.design.array({"type": "string"}, uniqueItems=True),
    reason=study.prev.TXT,
    intervention=study.prev.ENUM(["yes", "no", "unknown"]),
)


def prep():
    f = DEST / "protocol.json"
    if not f.exists():
        save(
            f,
            dict(
                planned_sites=40,
                source=digest(study.intake.PLAN),
                observer=digest(Path(observer.__file__)),
                prompt=PROMPT,
                design="Same paid prefixes as v288 but independent blinded mismatch assessment, no extra workers. One state per task. Presence of a candidate is broader than confirmation; a category match is a screen only. Novel mechanisms need independent cross-task evidence and counterexamples. No automatic organization actions.",
            ),
        )
    for file in (study.DEST / "predictions").glob("*.json"):
        p = read(file)
        k = p["site"]
        target = DEST / "predictions" / (k + ".json")
        if target.exists():
            continue
        s = read(study.DEST / "states" / file.name)
        g = s["project_graph"]
        pk = dict(
            site=k,
            project=g,
            obligations=s["obligation_graph"],
            organization=s["organization_graph"],
            access=s.get("execution_access"),
            resources=s["resources"],
        )
        # Include the public issue without boilerplate crowding out the actual state.
        if isinstance(g.get("coverage"), dict):
            pk["project"] = {
                **g,
                "coverage": {**g["coverage"], "issue": g["coverage"].get("issue", "")[:1300]},
            }
        save(DEST / "blind-inputs" / (k + ".json"), pk)
        save(
            target,
            dict(
                site=k,
                candidates=observer.candidates(s),
                original_state=identity(s),
                packet=identity(pk),
            ),
        )


def refs():
    prep()

    def one(f):
        p = read(f)
        k = p["site"]
        out = DEST / "deepseek" / (k + ".json")
        if out.exists():
            return
        valid = None
        for phase in ("mismatch-blind", "mismatch-format"):
            r = study.paid(phase, k, PROMPT, p, SCHEMA, 1050)
            v = r.get("answer")
            if v and (v["verdict"] != "CONFIRMED" or v["category"] in CATS[:3] and v["fields"]):
                valid = v
                break
        save(out, dict(ballot=valid, source=identity(p)))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, (DEST / "blind-inputs").glob("*.json")))


def finish(files):
    ballots = {}
    for f in files:
        d = read(f)
        if d.keys() & ballots.keys():
            raise ValueError("Duplicated reference sites")
        ballots.update(d)
    rows = []
    ct = Counter()
    matrix = Counter()
    for f in (DEST / "predictions").glob("*.json"):
        p = read(f)
        k = p["site"]
        c = ballots[k]
        Draft202012Validator(SCHEMA).validate(c)
        d = read(DEST / "deepseek" / f.name)["ballot"]
        if c["verdict"] == "CONFIRMED" and (not c["fields"] or c["category"] not in CATS[:3]):
            raise ValueError("Unsupported blind label")
        dv = d["verdict"] if d else "MISSING"
        matrix[dv + "/" + c["verdict"]] += 1
        same = d and dv == c["verdict"] == "CONFIRMED" and d["category"] == c["category"]
        normal = dv == c["verdict"] == "NORMAL"
        cats = {v["category"] for v in p["candidates"]}
        ct.update(
            sites=1,
            candidate_sites=bool(cats),
            candidate_records=len(p["candidates"]),
            both_normal=normal,
            alerts_on_both_normal=bool(cats) and normal,
            both_confirm_same_category=bool(same),
            detected_at_category_level=bool(same and c["category"] in cats),
            both_see_need_to_change=bool(same and d["intervention"] == c["intervention"] == "yes"),
        )
        rows.append(dict(site=k, primary=d, independent=c, categories=sorted(cats)))
    if set(ballots) != {r["site"] for r in rows}:
        raise ValueError("Unassigned site")
    save(
        DEST / "results.json",
        dict(
            counts=ct,
            pairing=matrix,
            rows=rows,
            confirmed_new_modes=[],
            actual_interventions=0,
            official_scores=0,
            interpretation="Agreement on a broad category is insufficient to certify novelty or match a specific mechanism. No inferred intervention or success.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prep()
    elif sys.argv[1] == "refs":
        refs()
    else:
        finish([Path(f) for f in sys.argv[2:]])
