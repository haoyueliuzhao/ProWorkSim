"""Real native Worker prefixes with read-only observers and a bounded shared physical ledger."""

from pathlib import Path
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from featurebench_observation_v292 import DEST, PLAN, ROOT, RUN, read, save, identity
from featurebench_prefix_actor_v292 import FeatureBenchActor
from initial_budget_v266 import Meter
import run_managed_coding as managed
from proworksim.storage import json_bytes, digest
from proworksim.software_organization_dual_index import signature


def control():
    from tempfile import TemporaryDirectory

    row = read(PLAN)["rows"][5]
    with TemporaryDirectory(dir=RUN) as d:
        a = FeatureBenchActor(row, Path(d) / "actor")
        try:
            a.start()
            a.world = SimpleNamespace(
                scheduled_member="member_001", live_members=lambda: ["member_001", "member_002"]
            )
            a.deadline = time.monotonic() + 200
            req = dict(
                actor_id="member_001",
                organization_id="FREE2",
                tree_sha256=a.baseline["tree"]["tree_sha256"],
                hidden_evaluation=False,
                arbitrary_command=False,
                source_reference={"object_id": "initial", "version_id": "v1"},
                public_test_selection={
                    "kind": "pytest",
                    "targets": ["tests/test_version.py::test_parse"],
                },
                public_test_selection_revision="v110-public-test-selection-r1",
            )
            test = a.test(
                files=a.baseline["files"], entry_metadata=a.baseline["entry_metadata"], request=req
            )
            save(
                DEST / "public-entry-probe.json",
                dict(
                    counts=test["counts"],
                    validation=test["validation_status"],
                    timed_out=test["execution"]["timed_out"],
                    output=test["groups"]["public_repository_tests"]["output"][-1400:],
                ),
            )
            assert test["passed"] and test["execution"]["managed_request_sha256"] == digest(
                json_bytes(req)
            )
            save(
                DEST / "zero-api-control.json",
                dict(
                    instance=row["instance_id"],
                    test=test["counts"],
                    tree=req["tree_sha256"],
                    image=read(a.folder / "workspace.json"),
                    api_calls=0,
                ),
            )
        finally:
            a.close()


def worker(i):
    plan = read(PLAN)
    row = plan["rows"][i]
    root = RUN / "workers" / str(i)
    out = root / "episode"
    receipt = DEST / "receipts" / f"{i}.json"
    if receipt.exists():
        return
    if out.exists():
        raise ValueError("Existing attempt requires reconciliation")
    last = {}
    captured = []
    main = None
    limit = max(plan["max_opportunities"][row["phase"]], 16 if row["split"] else 0)

    class Capture(managed.Observer):
        def observe(self, outcome, facts):
            filtered = super().observe(outcome, facts)
            last.clear()
            last.update(filtered or facts or {})
            return {}

        def after_event(self, prepared, rt, outcome, osa_tokens):
            nonlocal main
            n = rt.opportunities
            if self.w.protocol()["terminal"]:
                return None
            facts = dict(last)
            facts.setdefault("coverage", self.envelope("registered passive observation"))
            s = managed.policy.public_state(self.w, rt, facts, "O-DYNAMIC")
            sig = signature(s)
            phase = sig["stage"]
            has_test = bool(s["project_graph"].get("recent_public_test_receipts"))
            middle = phase == "implementation" or has_test and phase != "integration"
            eligible = (
                row["phase"] == "early"
                and n >= 4
                and phase == "exploration"
                or row["phase"] == "middle"
                and middle
                or row["phase"] == "integration"
                and phase == "integration"
            )
            roles = []
            if eligible and main is None:
                main = n
                roles.append("v292")
            if row["split"] and n in plan["registered_windows"]:
                roles.append("v293-" + row["split"])
            if roles:
                wires = []
                for file in sorted((out / "api").glob("*/request.json")):
                    if file.with_name("usage.json").exists():
                        request = read(file)
                        wires.append(
                            dict(
                                member=request["payload"]["member_id"],
                                physical_id=request["physical_id"],
                                wire_sha256=identity(request["payload"]["wire"]),
                            )
                        )
                path = RUN / "states" / str(i) / f"{n}.json"
                save(path, s)
                captured.append(
                    dict(
                        opportunity=n,
                        roles=roles,
                        state_sha256=identity(s),
                        path=str(path.relative_to(ROOT)),
                        phase=phase,
                        member_requests=wires,
                        physical_tokens=rt.owner.adapter.ledger.actual,
                    )
                )
                save(root / "observations.json", captured)
            if n >= limit or main is not None and (not row["split"] or n >= 16):
                return "registered_prefix_complete"
            return None

    m = Meter(
        row,
        "v292-worker",
        managed.runtime.first.LIMIT,
        path=ROOT / plan["opening_account"]["ledger"],
        cash_limit=plan["prefix_ceiling"],
        version="v292",
    )
    try:
        managed.generate(
            row, out, m, mode="O2", observer_type=Capture, actor_type=FeatureBenchActor
        )
        result = read(out / "result.json")
        record = dict(
            status=result["status"],
            error=result.get("error"),
            cleanup=result.get("cleanup_errors", []),
            opportunities=max([x["opportunity"] for x in captured], default=0),
        )
    except Exception as exc:
        record = dict(status="technical_unknown", error=repr(exc), cleanup=[])
    save(
        receipt,
        dict(
            **record,
            index=i,
            instance=row["instance_id"],
            repo=row["repo"],
            phase=row["phase"],
            main=main,
            windows=captured,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "control":
        control()
    else:
        worker(int(sys.argv[2]))
