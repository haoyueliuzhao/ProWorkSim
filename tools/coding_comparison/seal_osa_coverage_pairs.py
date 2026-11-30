"""Export completed paired scores, checksum bindings, trajectories and physical costs."""

from hashlib import sha256
import json
from pathlib import Path
from report_osa_coverage_pair import ART, OUT, RUN, ROOT, VERSION, report
from trace_osa_products import summarize


def reference(path):
    return {"path": str(path.relative_to(ROOT)), "sha256": sha256(path.read_bytes()).hexdigest()}


def seal():
    status = report()
    for iid, arms in status["cases"].items():
        if any(
            type(arms[a][k]) != bool
            for a in ("current", "coverage")
            for k in ("official_code", "delivery")
        ):
            continue
        dest = ART / (iid + "-paired-result.json")
        if dest.exists():
            continue
        cp = OUT / "checkpoints" / iid / "checkpoint/manifest.json"
        saved = json.loads(cp.read_bytes())
        case = dict(
            task=iid,
            checkpoint=reference(cp),
            identity=saved["identity"],
            prefix_tokens=saved["prefix_tokens"],
            prefix_costs=arms["prefix"]["costs"],
            arms={},
        )
        for arm in ("current", "coverage"):
            branch = arms[arm]
            assert branch["checkpoint"] == saved["identity"]
            episode = OUT / arm / iid / "episode"
            result = json.loads((episode / "result.json").read_bytes())
            prediction = json.loads((episode.parent / "prediction.json").read_bytes())
            locked = reference(episode / "candidate-lock.json")
            case["arms"][arm] = dict(
                code=branch["official_code"],
                delivery=branch["delivery"],
                logical_tokens=result["logical_tokens"],
                incremental_usage=branch["costs"],
                prediction_sha256=sha256(prediction["model_patch"].encode()).hexdigest(),
                candidate_lock=locked,
                decisions=result["decisions"],
                product_receipts=summarize(episode),
                code_score=reference(RUN / "scores" / VERSION / arm / iid / "score.json"),
                delivery_score=reference(
                    RUN / "scores" / VERSION / (arm + "-delivery") / iid / "score.json"
                ),
            )
        case["identical_code_patch"] = (
            case["arms"]["current"]["prediction_sha256"]
            == case["arms"]["coverage"]["prediction_sha256"]
        )
        dest.write_text(json.dumps(case, indent=2) + "\n")
        print(iid, case["identical_code_patch"])


if __name__ == "__main__":
    seal()
