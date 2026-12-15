"""Full Qwen comparison. One physical opening per task across I and D."""

import sys
from pathlib import Path
from types import SimpleNamespace
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy

PLAN = local.ROOT / "artifacts/local-v323/protocol.json"
REPLICA = 0
if __name__ == "__main__" and sys.argv[1] == "worker":
    REPLICA = json.loads(PLAN.read_bytes())["task_replica"][sys.argv[2]]
policy.install(local, REPLICA)
local.VERSION = "local-v323"
local.WORK = local.WEIGHTS / "v323"
local.ROUTES = {"Q-S": (None, "Q"), "Q-K": (None, "Q"), "Q-I": ("Q", "Q"), "Q-D": ("Q", "Q")}
if __name__ == "__main__" and sys.argv[1] == "worker":
    local.configure("Q")
import run_local_v318 as run  # noqa: E402
import prepare_local_v323 as intake  # noqa: E402
from proworksim import software_team_v322 as team  # noqa: E402
from proworksim import (  # noqa: E402
    software_organization_world_v211,
    software_assignment_contract,
    software_organization_patch_v247,
)

b, old = run.b, run.old
run.team = team
run.TASKS = intake.TASKS
run.STAGES = [tuple(intake.ARMS)]
run.ROWS = {r["instance_id"]: r for r in old.read(intake.PANEL)["rows"]}
run.score = old.bind(run.score, TASKS=run.TASKS, ROWS=run.ROWS, ARMS=intake.ARMS)
b.BASE = intake.DEST
b.scope = lambda i: intake.scope_map[i]
b.packet = old.bind(b.r.packet, packet0=old.bind(old.packet, DEST=b.BASE, INPUTS=b.BASE / "inputs"))
b.start_wire = old.bind(b.start_wire, scope=b.scope)
b.multi_observer = old.bind(
    b.multi_observer,
    revised=team,
    r=SimpleNamespace(observer=old.bind(b.r.observer, scope=b.scope)),
)
b.observer = old.bind(b.observer, scope=b.scope, multi_observer=b.multi_observer)


def protocol():
    p = standard()
    count = old.read(PLAN)["replicas_per_model"] if PLAN.exists() else int(sys.argv[2])
    assert count in (1, 2)
    for f in [
        Path(m.__file__)
        for m in (
            run,
            intake,
            policy,
            policy.prior,
            team.legacy,
            team.legacy.base,
            software_organization_world_v211,
            software_assignment_contract,
            software_organization_patch_v247,
        )
    ] + [
        Path(__file__).with_name(name + ".py")
        for name in (
            "batch_local_v318",
            "score_verified25",
            "score_transport_local_v318",
            "submission_parser_v320",
            "grade_evidence_v321",
            "run_reassess_v310_1",
            "run_adaptive_v309",
            "serve_local_v318",
        )
    ]:
        p["sources"][f.name] = old.digest(f)
    for iid, row in run.ROWS.items():
        pk = b.packet(row)
        assert pk["task"] == iid and pk["team_tokens"] == run.TEAM
        b.start_wire(pk)
        b.r.base.graph(pk)
    p.update(
        replicas_per_model=count,
        workers_per_replica=4,
        graders=4,
        max_input=local.INPUT,
        summary_events=local.SUMMARY_EVENTS,
        task_replica={t: i % count for i, t in enumerate(intake.TASKS)},
        behavior_scope=intake.scope_map,
        design="Fresh Verified tasks, one Qwen backbone. D vs S primary, D vs I and D vs K paired. I and D share the opening, full charge in both logical budgets. No experience, training, C/N or remote inference.",
        sampling="non-thinking native template, required function calls one at a time, no explicit stop override, pws_v320 parser",
    )
    return p


standard = run.protocol
run.protocol = protocol
if __name__ == "__main__":
    if sys.argv[1] == "setup":
        for replica in range(int(sys.argv[2])):
            local.REPLICA = replica
            data = local.request("Q", "/v1/models")["data"]
            assert [(d["id"], d["max_model_len"]) for d in data] == [
                (local.model("Q"), local.WINDOW)
            ]
        for key in "GQ":
            assert old.read(run.ART.with_name("local-v322") / f"sdk-{key}.json")[
                "submission_checked"
            ]
    run.main()
