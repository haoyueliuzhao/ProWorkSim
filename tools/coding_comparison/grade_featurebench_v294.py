"""Run the pinned official Level 1 scorer, with a project-only CPU container transport."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
INTAKE = ROOT / "runs/benchmark-intake-20261130"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(INTAKE / "src/featurebench"))
import docker
import pandas as pd
import pyarrow.parquet as pq
from featurebench.harness import run_evaluation as evaluator
import featurebench_offline_v305 as offline
from featurebench.harness.constants import DOCKER_USER, DOCKER_WORKDIR


def score(iid, method, version="osa-task-evolution-v294"):
    p = json.loads((ROOT / "artifacts" / version / "protocol.json").read_text())
    row = next(r for r in p["rows"] if r["instance_id"] == iid and r["benchmark"] == "FeatureBench")
    raw = pq.read_table(
        INTAKE / "datasets/FeatureBench/data/full-00000-of-00001.parquet",
        filters=[("instance_id", "=", row["original_task"])],
    ).to_pylist()
    if len(raw) != 1 or raw[0]["base_commit"] != row["source_commit"]:
        raise ValueError("FeatureBench revision mismatch")
    test_profile = row.get("scoring_test_profile", row.get("local_test_profile"))
    item = pd.Series({**raw[0], "level": 1})
    root = ROOT / "runs/coding-baselines-25-20261130"
    dest = root / "scores" / version / method / iid / "transport-r2"
    from hashlib import sha256

    if method == "gold":
        patch = evaluator.preprocess_hf_patch(item["patch"], item["FAIL_TO_PASS"])
    elif method == "empty":
        patch = ""
    else:
        patch = json.loads(
            (root / "generation" / version / method / iid / "prediction.json").read_text()
        )["model_patch"]
    patch_id = sha256(patch.encode()).hexdigest()
    receipt = dest / "score.json"
    if receipt.exists():
        if json.loads(receipt.read_text())["patch_sha256"] != patch_id:
            raise ValueError("Different patch")
        return
    dest.mkdir(parents=True, exist_ok=True)

    class Local(evaluator.EvalContainerManager):
        def __init__(self, logger):
            self.logger = logger
            self.client = docker.DockerClient(
                base_url="unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock"),
                timeout=300,
            )

        def pull_image_if_needed(self, image_name):
            self.client.images.get(row["image"])

        def create_container(
            self,
            image_name,
            instance_id,
            n_attempt=1,
            gpu_ids=None,
            proxy_port=None,
            docker_runtime_config=None,
            labels=None,
        ):
            cfg = docker_runtime_config or {}
            if cfg.get("need_gpu") or proxy_port or gpu_ids:
                raise ValueError("Unregistered scorer device")
            c = self.client.containers.run(
                row["image"],
                command="/bin/bash -c 'sleep infinity'",
                detach=True,
                user=DOCKER_USER,
                working_dir=DOCKER_WORKDIR,
                environment={**cfg.get("env_vars", {}), **offline.environment(test_profile)},
                network_mode="none",
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                nano_cpus=4_000_000_000,
                mem_limit="12g",
                memswap_limit="12g",
                pids_limit=300,
                labels={"proworksim.experiment": version, "proworksim.slot": iid},
            )
            try:
                offline.install(c, test_profile)
                if cfg.get("env_exports"):
                    self._apply_env_exports(c, cfg["env_exports"])
                return c
            except BaseException:
                c.remove(force=True, v=True)
                raise

        def cleanup_container(self, c):
            c.remove(force=True, v=True)
            self.client.close()

    from featurebench.harness import runtime
    from check_featurebench_workspace_v291 import LocalTransport

    runtime.copy_to_container = LocalTransport().copy_to_container
    evaluator.EvalContainerManager = Local
    result = evaluator.run_instance(
        item,
        {evaluator.KEY_INSTANCE_ID: row["original_task"], evaluator.KEY_PREDICTION: patch},
        dest,
        timeout=900,
    )
    value = dict(
        resolved=result.get("resolved") if result.get("completed") else None,
        reason=result.get("error"),
        patch_sha256=patch_id,
        official_instance=row["original_task"],
        official_complete=result.get("completed"),
    )
    report_dir = dest / "eval_outputs" / row["original_task"] / "attempt-1"
    logfile = report_dir / "run_instance.log"
    logtext = logfile.read_text(errors="replace") if logfile.exists() else ""
    import re

    errors = re.findall(
        r"(?:Restore project|Mask patch apply|Reverse apply) exit code: (?!0\b)-?\d+|Failed to apply (?:mask patch|test_patch)|No mask patch available to restore F2P test file",
        logtext,
    )
    if not logtext or errors:
        value.update(
            resolved=None,
            reason="Incomplete environment control during scoring",
            environment_errors=errors,
        )
    receipt.write_text(json.dumps(value, indent=2) + "\n")
    print(value)


if __name__ == "__main__":
    score(*sys.argv[1:])
