"""Exercise official mini-SWE-agent on one existing Verified image with deterministic actions."""

import json
import os
from pathlib import Path
import subprocess

from minisweagent.agents.default import DefaultAgent
from minisweagent.config import get_config_from_spec
from minisweagent.models.test_models import DeterministicModel, make_output
from minisweagent.run.benchmarks.swebench import (
    DEFAULT_CONFIG_FILE,
    get_sb_environment,
    recursive_merge,
)


def main():
    root = Path(__file__).resolve().parents[2]
    folder = root / "runs/benchmark-intake-20261130"
    os.environ["DOCKER_HOST"] = "unix://" + str(
        root / "runs/software-panel-v053/docker/docker.sock"
    )
    task = json.loads((folder / "public/SWE-bench_Verified/test.jsonl").open().readline())
    pins = json.loads(
        (root / "artifacts/software-benchmark-v054/images/official-image-pins.json").read_text()
    )
    pin = next(p for p in pins["images"] if p["instance_id"] == task["instance_id"])
    task["image_name"] = pin["config_digest"]
    cfg = recursive_merge(
        get_config_from_spec(DEFAULT_CONFIG_FILE),
        get_config_from_spec(root / "config/coding-comparison/mini.yaml"),
    )
    env = get_sb_environment(cfg, task)
    cid = env.container_id
    try:
        got = subprocess.check_output(
            ["docker", "inspect", "--format", "{{.Image}} {{.HostConfig.NetworkMode}}", cid],
            text=True,
        ).strip()
        assert got == task["image_name"] + " none"
        model = DeterministicModel(
            outputs=[
                make_output(
                    "create fixture",
                    [
                        {
                            "command": "printf 'intake control\\n' > pws-intake-fixture.txt && git add -N pws-intake-fixture.txt && git diff -- pws-intake-fixture.txt > /tmp/pws-control.patch"
                        }
                    ],
                    cost=0,
                ),
                make_output(
                    "submit fixture",
                    [
                        {
                            "command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat /tmp/pws-control.patch"
                        }
                    ],
                    cost=0,
                ),
            ]
        )
        result = DefaultAgent(model, env, **cfg["agent"]).run(task["problem_statement"])
        assert result["exit_status"] == "Submitted" and "+intake control" in result["submission"]
    finally:
        subprocess.run(["docker", "rm", "-f", cid], check=True, stdout=subprocess.DEVNULL)
        env.container_id = None
    print(
        json.dumps(
            dict(
                instance=task["instance_id"],
                config_digest=pin["config_digest"],
                network="none",
                actions=2,
                exit_status="Submitted",
                patch_export=True,
                container_removed=True,
                paid_calls=0,
            )
        )
    )


if __name__ == "__main__":
    main()
