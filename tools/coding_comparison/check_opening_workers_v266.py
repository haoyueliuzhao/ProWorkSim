"""Ensure paid entry points bind the frozen opening, quotas and tool handles before dispatch."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_initial_factorial_v266 import ART, GEN, read, save, worker, digest, TEAM
from proworksim.software_opening_workers_v266 import handles


def main():
    from copy import deepcopy
    from tempfile import TemporaryDirectory

    empty_tools = [
        {
            "function": dict(
                name="read_file",
                parameters={
                    "properties": {"path": {"type": "string"}, "patch_id": {"type": "string"}}
                },
            )
        },
        {
            "function": dict(
                name="send_message",
                parameters={
                    "properties": {
                        "body": {},
                        "work_product": {"properties": {"order": {}}},
                        "adoption": {"properties": {"product": {}}},
                    }
                },
            )
        },
    ]
    present = deepcopy(empty_tools)
    handles(empty_tools, [], [], [])
    handles(present, ["patch-3"], ["order-1"], ["receipt-1"])
    assert (
        set(empty_tools[0]["function"]["parameters"]["properties"]) == {"path"}
        and set(empty_tools[1]["function"]["parameters"]["properties"]) == {"body"}
        and present[0]["function"]["parameters"]["properties"]["patch_id"]["enum"] == ["patch-3"]
        and present[1]["function"]["parameters"]["properties"]["work_product"]["properties"][
            "order"
        ]["enum"]
        == ["order-1"]
    )
    source = read(ART / "intake.json")["rows"]
    iis = read(ART / "scoring-controls.json")["selected"]
    rows = {r["instance_id"]: r for r in source}
    row = rows[iis[0]]
    bound = read(ART / "bound-plans" / (row["instance_id"] + ".json"))
    row = dict(
        **row,
        planning_tokens=bound["planning_usage"]["settled"]["tokens"],
        project_hash=bound["project_hash"],
        default_hash=digest(bound["default"]),
        planned_hash=digest(bound["planned"]),
    )
    cases = {}
    for arm in ["K", "ID"]:
        with TemporaryDirectory(dir=GEN / "scratch") as tmp:
            folder = Path(tmp)
            worker(row, arm, control_root=folder)
            p = folder / arm / row["instance_id"]
            s = read(p / "generation-status.json")
            ep = p / "episode"
            if not (p / "dispatch-control.json").exists():
                raise ValueError(
                    (
                        "The actual worker did not reach a managed request",
                        s.get("error"),
                        read(ep / "result.json").get("traceback", "")[-1600:],
                    )
                )
            r = read(ep / "opening.json")
            wire = read(p / "dispatch-control.json")
            assert (
                r["bound_hash"] == row["planned_hash" if arm == "ID" else "default_hash"]
                and r["worker_opportunities"] == 0
                and r["worker_allocation"] == TEAM - (row["planning_tokens"] if arm == "ID" else 0)
                and r["worker_allocation"] == wire["logical_team_limit"]
                and read(ep / "actor/cleanup.json")["owned_actor_removed"]
            )
            cases[arm] = dict(
                graph=r["bound_hash"],
                native_version=r["native_version"],
                before_worker=r["worker_opportunities"],
                tokens=r["worker_allocation"],
                first_request_upper_bound=wire["upper"],
                actor_removed=True,
            )
    save(
        ART / "worker-controls.json",
        dict(
            passed=True,
            provider_calls=0,
            task=row["instance_id"],
            cases=cases,
            handle_controls="Existing patch IDs, creator-bound orders and addressed products exposed when usable; ordinary workspace read and peer messages retained.",
        ),
    )


if __name__ == "__main__":
    main()
