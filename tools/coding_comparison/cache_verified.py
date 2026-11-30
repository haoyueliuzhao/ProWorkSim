"""Read-only lookup of the pre-existing official image configuration IDs on this server."""

import json
import subprocess
from prepare import CACHE, ROOT

if __name__ == "__main__":
    socket = ROOT / "runs/software-panel-v053/docker/docker.sock"
    result = subprocess.check_output(
        [
            "docker",
            "-H",
            "unix://" + str(socket),
            "image",
            "ls",
            "--no-trunc",
            "--format",
            "{{.ID}}",
        ],
        text=True,
    )
    local = set(result.splitlines())
    rows = json.loads(
        (ROOT / "artifacts/software-benchmark-v054/images/official-image-pins.json").read_text()
    )["images"]
    present = {r["instance_id"]: r["config_digest"] for r in rows if r["config_digest"] in local}
    out = CACHE / "meta/local-image-ids.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(present, sort_keys=True) + "\n")
    print(f"Verified image IDs cached: {len(present)}/{len(rows)}")
