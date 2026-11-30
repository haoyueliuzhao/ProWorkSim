"""Scoped role validation, negative controls and atomic block-budget control, zero API."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from proworksim import software_osa_coverage as cov
from proworksim import software_organization_patch_v247 as ctrl
from proworksim.software_graph_execution_v230 import CALL_BOUND
from proworksim.software_fixed_organization_clone_v131 import clone_function
import run_osa_coverage_pair as bench


def control():
    work = dict(
        owner="member_001",
        scope=["s1"],
        children=[],
        authors=[],
        dependencies=[],
        reviewer=None,
        completed=False,
    )
    graph = dict(
        version=0,
        roles={},
        work={"w": work},
        priority=[],
        members={"member_001": "live", "member_002": "live"},
        collaboration=[],
    )
    w = SimpleNamespace(
        protocol=lambda: {"terminal": False},
        control=lambda: {"priority": []},
        dynamic=lambda: {"active_work": {}},
    )
    rt = SimpleNamespace(
        team_budget=SimpleNamespace(
            snapshot=lambda: dict(
                available_tokens=10 * CALL_BOUND,
                held_tokens=0,
                remaining_attempts=10,
                remaining_decisions=10,
            )
        )
    )
    import copy

    validate = clone_function(
        ctrl.validate, {**vars(ctrl), "snapshot": lambda w: copy.deepcopy(graph)}
    )
    for role, artifact in cov.ROLES.items():
        ops = [
            ctrl.op("ROLE", member="member_002", task="w", role=role),
            ctrl.op("LINK", member="member_002", peer="member_001", task="w"),
            ctrl.op("TURN", member="member_002"),
        ]
        c = ctrl.candidate(ops, "member_002", "member_001", artifact)
        w.additional_scoped_roles = set()
        try:
            validate(w, rt, "O-DYNAMIC", c)
        except ValueError:
            pass
        else:
            raise AssertionError("Role leaked to Current")
        w.additional_scoped_roles = set(cov.ROLES)
        validate(w, rt, "O-DYNAMIC", c)
    with TemporaryDirectory(dir=bench.RUN) as d:
        bench.RUN = Path(d)
        bench.CAP = 80_000_000_000
        with bench.db() as db:
            db.execute("create table calls(id primary key,method,task,status,tokens,amount,usage)")
        assert bench.admit_block("a") and not bench.admit_block("b")
        m = bench.Meter(dict(instance_id="a", index=0), "prefix", 1000)
        m.reserve(m.slot, "rid", 1000)
        m.http_error("rid")
        with bench.db() as db:
            assert db.execute("select sum(amount) from calls").fetchone()[0] == bench.CAP
    print(
        "Three new roles validated, rejected in Current; concurrent-pair cash exclusion and refund passed."
    )


if __name__ == "__main__":
    control()
