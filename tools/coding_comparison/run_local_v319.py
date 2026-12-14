"""Local calibration with a shared 128K budget and constrained function names."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v319 as tools

tools.install(local)
if __name__ == "__main__" and sys.argv[1] == "worker":
    local.configure(local.role_model(sys.argv[3], "worker"))

import run_local_v318 as run
from proworksim import software_public_regressions as feedback


def protocol():
    p = base_protocol()
    for f in [
        __file__,
        tools.__file__,
        feedback.__file__,
        Path(__file__).with_name("score_verified25.py"),
        Path(__file__).with_name("score_transport_local_v318.py"),
    ]:
        p["sources"][Path(f).name] = run.old.digest(Path(f))
    p.update(
        max_input=local.INPUT,
        summary_events=tools.SUMMARY_EVENTS,
        tool_choice="required",
        parallel_tool_calls=False,
        tool_strict_level="function",
        prior="v318 paused, no scores inherited",
    )
    return p


base_protocol = run.protocol
run.protocol = protocol
if __name__ == "__main__":
    if sys.argv[1] in ("go", "setup", "worker"):
        for key in local.MODELS:
            gate = run.old.read(run.ART / ("replay-" + key + ".json"))
            if (
                gate["context"] != local.WINDOW
                or gate["model"] != local.model(key)
                or [r["step"] for r in gate["trials"]] != [12, 13, 19, 23, 30]
                or not all(x["declared"] for x in gate["trials"])
            ):
                raise RuntimeError("Missing verified decoder test")
    run.main()
