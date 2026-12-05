"""Trusted, zero-model preparation of a black-box workspace for a single registered task."""

import json
import sys
from pathlib import Path
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_featurebench_workspace_v291 import (
    INTAKE,
    ROOT,
    LocalTransport,
    RuntimeHandler,
    TaskInstance,
    testbed_test_file,
    pq,
    docker,
)


def prepare(i, folder):
    plan = json.loads(
        (ROOT / "artifacts/osa-featurebench-observation-v292/protocol.json").read_text()
    )
    row = plan["rows"][i]
    data = pq.read_table(
        INTAKE / "datasets/FeatureBench/data/full-00000-of-00001.parquet",
        filters=[("instance_id", "=", row["original_task"])],
        columns=[
            "instance_id",
            "repo",
            "base_commit",
            "image_name",
            "problem_statement",
            "patch",
            "FAIL_TO_PASS",
            "repo_settings",
        ],
    ).to_pylist()
    if len(data) != 1:
        raise ValueError("Ambiguous task")
    task = TaskInstance.from_dict({**data[0], "level": 1})
    cfg = json.loads(Path(row["configuration"]["path"]).read_text())
    if (
        task.problem_statement != cfg["public_task"]["problem_statement"]
        or data[0]["base_commit"] != row["source_commit"]
    ):
        raise ValueError("Task changed")
    client = docker.DockerClient(
        base_url="unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock"), timeout=420
    )
    labels = {"proworksim.experiment": "v292-prefix", "proworksim.slot": row["instance_id"]}
    c = client.containers.create(
        row["image"],
        entrypoint=["sleep"],
        command=["infinity"],
        user="0:0",
        network_mode="none",
        cap_drop=["ALL"],
        security_opt=["no-new-privileges:true"],
        mem_limit="4g",
        memswap_limit="4g",
        nano_cpus=2_000_000_000,
        pids_limit=160,
        labels=labels,
    )

    def cmd(argv):
        res = c.exec_run(argv)
        if res.exit_code:
            raise ValueError(
                "Workspace check failed: " + res.output.decode(errors="replace")[-300:]
            )
        return res.output.decode().strip()

    try:
        c.start()
        if (
            cmd(
                [
                    "git",
                    "-c",
                    "safe.directory=/root/my_repo",
                    "-C",
                    "/root/my_repo",
                    "rev-parse",
                    "HEAD",
                ]
            )
            != row["source_commit"]
        ):
            raise ValueError("Wrong source revision")
        with tempfile.TemporaryDirectory() as f:
            if not RuntimeHandler(LocalTransport())._initialize_level1(
                c, task, Path(f) / "init.log", white_box=False
            ):
                raise ValueError("Official mask failed")
        cmd(
            [
                "bash",
                "-c",
                'test ! -e /root/my_repo && test ! -e /tmp/mask.patch && test -z "$(git -C /testbed status --porcelain)"',
            ]
        )
        for t in task.fail_to_pass:
            cmd(["test", "!", "-e", testbed_test_file(t)])
        tree = cmd(["git", "-C", "/testbed", "rev-parse", "HEAD^{tree}"])
        stream, _ = c.get_archive("/testbed")
        with (folder / "baseline.tar").open("xb") as f:
            for chunk in stream:
                f.write(chunk)
        image = c.commit(conf={"Labels": labels})
        (folder / "workspace.json").write_text(
            json.dumps(
                dict(
                    image=image.id,
                    base=row["image"],
                    source=row["source_commit"],
                    masked_tree=tree,
                    public_python="/opt/miniconda3/envs/testbed/bin/python",
                    hidden_files_absent=len(task.fail_to_pass),
                )
            )
            + "\n"
        )
    finally:
        try:
            c.remove(force=True, v=True)
        finally:
            client.close()


if __name__ == "__main__":
    prepare(int(sys.argv[1]), Path(sys.argv[2]))
