"""Independent 128K local run with an empty-object submission decoder."""

from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy

# The shared panel fixes the order and binds every task to a pair of model replicas.
if __name__ == "__main__" and sys.argv[1] == "worker":
    panel = local.ROOT / "artifacts/local-v321/protocol.json"
    replica = json.loads(panel.read_bytes())["task_replica"][sys.argv[2]]
else:
    replica = 0
policy.install(local, replica)
local.VERSION = "local-v321"
local.WORK = local.WEIGHTS / "v321"
if __name__ == "__main__" and sys.argv[1] == "worker":
    local.configure(local.role_model(sys.argv[3], "worker"))

# Import the SDK after setting its context limits in each fresh process.
import run_local_v318 as run  # noqa: E402
from proworksim import software_public_regressions as feedback  # noqa: E402

base_protocol = run.protocol


def protocol():
    p = base_protocol()
    for f in [
        __file__,
        policy.__file__,
        policy.prior.__file__,
        feedback.__file__,
        run.team.base.__file__,
        *[
            Path(__file__).with_name(name + ".py")
            for name in (
                "score_verified25",
                "score_transport_local_v318",
                "batch_local_v318",
                "grade_evidence_v321",
                "check_local_v321",
                "submission_parser_v320",
            )
        ],
    ]:
        p["sources"][Path(f).name] = run.old.digest(Path(f))
    p.update(
        max_input=local.INPUT,
        summary_events=local.SUMMARY_EVENTS,
        tool_choice="required",
        parallel_tool_calls=False,
        tool_strict_level="function",
        strict_functions=["submit_integration"],
        replicas_per_model=2,
        workers_per_replica=4,
        graders=4,
        task_replica={task: i % 2 for i, task in enumerate(run.TASKS)},
        prior="v320 single and fixed pair complete. Dynamic arms only, revised worker interface, no old candidates or scores inherited.",
    )
    return p


def qualification():
    for key in local.MODELS:
        sdk = run.old.read(run.ART / f"sdk-{key}.json")
        if (
            not sdk["submission_checked"]
            or sdk["model"] != local.model(key)
            or sdk["calls"][-1]["tool"] != "submit_integration"
        ):
            raise RuntimeError("Missing SDK control")
    if sys.argv[1] == "setup":
        for key in local.MODELS:
            for replica in (0, 1):
                local.REPLICA = replica
                data = local.request(key, "/v1/models")["data"]
                if [(v["id"], v["max_model_len"]) for v in data] != [
                    (local.model(key), local.WINDOW)
                ]:
                    raise RuntimeError("Unexpected model")


if __name__ == "__main__":
    run.protocol = protocol
    if sys.argv[1] in ("setup", "worker"):
        qualification()
    run.main()
