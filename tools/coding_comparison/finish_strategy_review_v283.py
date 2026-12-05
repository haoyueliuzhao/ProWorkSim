"""Close a changed proposal's native post-repair review without reissuing its earlier calls."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qualify_strategy_transport_v283 as check
from organization_learning_v280 import GEN, ROOT, read, save, identity, digest


def run():
    summary = read(check.OUT / "results.json")
    unknowns = [
        j for f in check.OUT.glob("*/*.json") if (j := read(f)).get("status") == "technical_unknown"
    ]
    rows = {r["task"]: r for r in read(check.study.OUT / "protocol.json")["rows"]}
    plan = read(check.OUT / "protocol.json")
    receipts = []
    totals = dict(summary["composed_original_population"])
    for orig in unknowns:
        if orig.get("reason") != "Unexpected new phase":
            raise ValueError("Unexpected recovery category")
        arm, site = orig["arm"], orig["site"]
        row = rows[orig["task"]]
        base = read(check.study.OUT / "decisions" / arm / (site + ".json"))
        state = read(ROOT / row["input"])
        engine = (
            check.study.old.managed.policy
            if "execution_access" in state
            else check.study.old.historical
        )
        client = check.study.old.DecisionClient(
            check.RUN / "final" / arm / site,
            dict(index=site, instance_id=row["task"]),
            "v283-transport-check-final-" + arm,
            check.study.CAP,
            plan["cash_cap"],
        )
        new = []

        def ask(wire, phase):
            submitted = check.study.old.add_memories(wire, base["cards"])
            for parent in (check.RUN / arm / site, GEN / "v283" / arm / site):
                for f in (parent / phase / "api").glob("*/response.json"):
                    if identity(read(f.with_name("request.json"))["payload"]["wire"]) == identity(
                        submitted
                    ):
                        return check.adapter.strategy_response(submitted, read(f))
            if new or phase != "repair_review":
                raise ValueError("Only the native final assessment is admitted")
            dispatch = check.OUT / "followup-protocol.json"
            spec = dict(
                site=site,
                arm=arm,
                phase=phase,
                wire=identity(submitted),
                original_record=identity(orig),
                implementation=digest(Path(__file__)),
                cash_cap=plan["cash_cap"],
            )
            if dispatch.exists() and read(dispatch) != spec:
                raise ValueError("Different final request")
            save(dispatch, spec)
            body = client.ask(submitted, phase)
            new.append(
                dict(
                    phase=phase,
                    wire=identity(submitted),
                    usage=body["usage"],
                    response=identity(body),
                )
            )
            return check.adapter.strategy_response(submitted, body)

        result, trace = engine.assess(state, ask)
        engine.compile_choice(state, result)
        disposition = (
            "controller_fallback"
            if any(v["phase"] == "controller_abstention" for v in trace)
            else "valid"
        )
        if len(new) != 1:
            raise ValueError("Required final assessment not observed")
        totals["technical_unknown"] -= 1
        totals[disposition] = totals.get(disposition, 0) + 1
        receipts.append(
            dict(task=row["task"], arm=arm, status=disposition, choice=result["choice"], new=new)
        )
    save(
        check.OUT / "final.json",
        dict(
            former_summary=digest(check.OUT / "results.json"),
            post_repair=receipts,
            counts=totals,
            original_results_unchanged=True,
            new_drafts=0,
            official_scores=0,
        ),
    )


if __name__ == "__main__":
    run()
