"""Independent 128K local run with an empty-object submission decoder."""

from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy

# The shared panel fixes the order and binds every task to a pair of model replicas.
if __name__ == "__main__" and sys.argv[1] == "worker":
    panel = local.ROOT / "artifacts/local-v320/protocol.json"
    replica = json.loads(panel.read_bytes())["task_replica"][sys.argv[2]]
else:
    replica = 0
policy.install(local, replica)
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
        *[
            Path(__file__).with_name(name + ".py")
            for name in (
                "score_verified25",
                "score_transport_local_v318",
                "batch_local_v318",
                "check_submit_v320",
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
        prior="v319 user pause. No historical candidates, decisions or scores inherited.",
    )
    return p


def qualification():
    rejected = run.old.read(run.ART / "rejections.json")
    ids = {x["request"] for x in rejected}
    seen = set()
    for key in local.MODELS:
        sdk = run.old.read(run.ART / f"sdk-{key}.json")
        if not sdk["submission_checked"] or sdk["model"] != local.model(key):
            raise RuntimeError("Missing SDK submission control")
        for idx in range(2):
            proof = run.old.read(run.ART / f"replay-{key}{idx}.json")
            if proof["model"] != local.model(key) or proof["replica"] != idx:
                raise RuntimeError("Wrong model or replica")
            if not any(x["empty"] for x in proof["trials"]):
                raise RuntimeError("No actual empty submission on this replica")
            for row in proof["trials"]:
                if row["submitted"] and not (
                    row["empty"] and row["exact_tag"] and row["finish"] == "tool_calls"
                ):
                    raise RuntimeError("Invalid local submit signature")
                seen.add(row["request"])
    if ids != seen:
        raise RuntimeError("Incomplete coverage of historical requests")


if __name__ == "__main__":
    run.protocol = protocol
    if sys.argv[1] in ("setup", "worker"):
        qualification()
    run.main()
