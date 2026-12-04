"""Zero-provider controls for the current managed SDK, plus the frozen historical closeout."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_osa_closeout_v271 as archive
import check_osa_coordination_v268 as coordinated
import check_closeout_v272 as closeout
from proworksim import software_assignment_contract as contract, software_delivery_steps as delivery
from proworksim import software_work_lifecycle as lifecycle
from proworksim.software_fixed_organization_clone_v131 import clone_function

ART = archive.ROOT / "artifacts/osa-organization-v273"


def sdk():
    budget = dict(records={})
    assert delivery.opening_reserve(budget, [archive.A, archive.B]) == 400000
    for n in range(1, 22):
        budget["records"][str(n)] = dict(
            member=archive.A,
            status="settled",
            reservation=dict(input_token_reservation=n * 1000, output_token_reservation=32768),
        )
    budget["records"]["aux"] = dict(
        member=archive.A,
        status="settled",
        usage_id="condenser",
        reservation=dict(input_token_reservation=2, output_token_reservation=1),
    )
    assert delivery.request_bounds(budget)[archive.A] == 20000 + 32768
    captured = {}

    def install(prepared, owner):
        captured["world"] = contract.install(prepared, owner)
        return captured["world"]

    binding = SimpleNamespace(**{**vars(contract), "install": install})
    run = clone_function(coordinated.sdk, {**vars(coordinated), "contract": binding})
    scratch = archive.base.RUN / "generation/osa-organization-v273/scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="v273-work-sdk-") as folder:
        control = run(Path(folder))
        world = captured["world"]
        world.state = world.store.load()
        rows = lifecycle.summarize(world, history=True)
        orders = world.assignment_ledger()
        assert any("HANDED_OFF" in r["milestones"] for r in rows.values())
        assert any("INTEGRATED" in r["milestones"] for r in rows.values())
        assert any(r["state"] == "COMPLETED" for r in rows.values())
        verified = [x for r in rows.values() for x in r["history"] if x["stage"] == "VERIFIED"]
        assert verified and all(x["requirement"] == "behavior" for x in verified)
        assert any(o.get("receiver_knowledge_before") for o in orders)
        published = [
            p for o in orders for p in o["native_products"] if p["handoffs"] and p["adoptions"]
        ]
        assert published
        assert published[0]["formed"] < published[0]["handoffs"][0] < published[0]["adoptions"][0]
        assert all(o["counterfactual_gain"] is None for o in orders)
        budget_events = []
        with (Path(folder) / "runtime/experience.jsonl").open() as stream:
            for line in stream:
                if "delivery_budget_v273" in line:
                    budget_events.append(json.loads(line))
        assert budget_events and "400000" in str(budget_events[0])
        archive.base.save(
            ART / "sdk-controls.json",
            dict(
                passed=True,
                model_calls=0,
                public_sdk=control,
                opening_reserve=400000,
                nearest_rank_p95=delivery.request_bounds(budget)[archive.A],
                first_budget_receipt=budget_events[0],
                packages=rows,
                orders=orders,
            ),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("control", choices=["sdk", "archived-scikit"])
    arg = p.parse_args().control
    if arg == "sdk":
        sdk()
    else:
        clone_function(closeout.workflow, {**vars(closeout), "OUT": ART / "archived-scikit"})(
            archive.SKLEARN
        )
