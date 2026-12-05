"""External half of the two-source anomaly study; native efficacy is not identifiable from it."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assess_organization_anomalies_v282 as baseline
import recover_anomaly_ballots_v282 as old_reference
import prepare_native_external_anomalies_v286 as dataset
import study_response_retrieval_v284 as current
from organization_learning_v280 import read, save, digest, identity
from proworksim.software_fixed_organization_clone_v131 import clone_function

OUT = dataset.OUT
PLAN = OUT / "external-protocol.json"
ADD = " Relate a failure to a concrete public work obligation and a consequence. Treat a participant claim as a claim. Native permissions and private versions cannot be inferred; uncertainty is allowed."


def freeze():
    if PLAN.exists():
        return read(PLAN)
    cash = current.eng.campaign.account()
    manifest = read(OUT / "panel.json")
    p = dict(
        panel=digest(OUT / "panel.json"),
        inputs={k: digest(OUT / (k + "-packets.json")) for k in manifest["windows"]},
        opening_account=cash,
        spending_ceiling=min(
            current.eng.freeze()["spending_ceiling"], cash["paid"] + 5_000_000_000
        ),
        counts={k: len(v) for k, v in manifest["windows"].items()},
        source=digest(Path(__file__)),
        detector=digest(Path(baseline.__file__)),
        design="External study only. Discover with residual LLM and short sequences on discovery, fit on revision; freeze predictions before primary masked holdout labels. Do not promote a candidate on a lone reviewer or merge observations with native data.",
        native_target=75,
        external_target=75,
        shared_native_outcomes=None,
    )
    save(PLAN, p)
    return p


def paid(role, key, system, data, schema, output=1400):
    call = clone_function(
        current.eng.campaign.paid,
        {
            **vars(current.eng.campaign),
            "V": "osa-external-v286",
            "GEN": current.RUN / "v286-review",
            "PLAN": PLAN,
        },
    )
    return call(role.replace("v282", "v286"), key, system, data, schema, output=output)


def labels(part):
    f = OUT / (part + "-reference.json")
    if f.exists():
        return
    if part == "holdout" and not (OUT / "holdout-predictions.json").is_file():
        raise ValueError("Unsealed predictions")
    path = OUT / (part + "-packets.json")
    if digest(path) != freeze()["inputs"][part]:
        raise ValueError("Evidence changed")

    def one(item):
        k, pk = item
        schema = old_reference.schema(pk)
        result = paid(
            "v286-reference",
            k,
            baseline.REVIEW + ADD + " Return the single verdict directly.",
            pk,
            schema,
            950,
        )
        value = result.get("answer")
        if not old_reference.valid(value, pk):
            result = paid(
                "v286-reference-format",
                k,
                baseline.REVIEW
                + ADD
                + " Use a single record tool call with the fields specified. Cite focus IDs for a CONFIRMED verdict.",
                pk,
                schema,
                1150,
            )
            value = result.get("answer")
        return k, value if old_reference.valid(value, pk) else dict(
            finding="UNKNOWN",
            family="UNKNOWN",
            layer="unknown",
            evidence=[],
            change_warranted="unknown",
            reason="No admissible blind vote.",
        )

    with ThreadPoolExecutor(10) as pool:
        rows = dict(pool.map(one, read(path).items()))
    save(
        f,
        dict(
            rows=rows,
            missing=sum(v["reason"] == "No admissible blind vote." for v in rows.values()),
            reviewer="DeepSeek blind to detector output; provisional agreement only",
        ),
    )


def run():
    p = freeze()
    if any(
        digest(f) != h
        for f, h in [(Path(__file__), p["source"]), (Path(baseline.__file__), p["detector"])]
    ):
        raise ValueError("Frozen protocol changed")
    scope = {
        **vars(baseline),
        "OUT": OUT,
        "corp": SimpleNamespace(**{**vars(dataset.corpus), "RAW": dataset.RAW}),
        "protocol": freeze,
        "paid": paid,
        "INDUCE": baseline.INDUCE + ADD,
    }
    induce = clone_function(baseline.induce, scope)
    fit = clone_function(baseline.fit, scope)
    if not (OUT / "induction.json").exists():
        induce()
    labels("discovery")
    labels("revision")
    if not (OUT / "holdout-predictions.json").exists():
        clone_function(baseline.predict, {**scope, "fit": fit})()
    labels("holdout")
    clone_function(baseline.evaluate, scope)()


if __name__ == "__main__":
    run()
