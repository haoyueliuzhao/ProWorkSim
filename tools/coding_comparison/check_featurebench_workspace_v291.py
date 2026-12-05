"""Offline FeatureBench environment controls; the grading material is never serialized to an actor."""

import argparse
import fcntl
import signal
import subprocess
from hashlib import sha256
import io
import json
from pathlib import Path
import shlex
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
INTAKE = ROOT / "runs/benchmark-intake-20261130"
DEST = ROOT / "artifacts/osa-conditional-index-v291"
sys.path.insert(0, str(INTAKE / "src/featurebench"))
import docker
import pyarrow.parquet as pq
from featurebench.infer.models import TaskInstance
from featurebench.infer.runtime import RuntimeHandler
from featurebench.utils.identifiers import testbed_test_file


class LocalTransport:
    def exec_command(self, container, command, log_file):
        result = container.exec_run(["bash", "-c", command])
        return result.exit_code, result.output.decode(errors="replace")

    def copy_to_container(self, container, src_path, dest_path):
        blob = io.BytesIO()
        with tarfile.open(fileobj=blob, mode="w") as archive:
            entry = tarfile.TarInfo(Path(dest_path).name)
            entry.size = Path(src_path).stat().st_size
            entry.uid = entry.gid = 0
            entry.mode = 0o600
            with Path(src_path).open("rb") as f:
                archive.addfile(entry, f)
        if not container.put_archive(str(Path(dest_path).parent), blob.getvalue()):
            raise RuntimeError("Mask transfer failed")


def gpu_visibility(client, image):
    """Check enumeration on one available device. No model load, GPU allocation or host setup."""
    query = subprocess.run(
        ["nvidia-smi", "--query-gpu=uuid,memory.free", "--format=csv,noheader,nounits"],
        text=True,
        capture_output=True,
        timeout=12,
    )
    if query.returncode:
        return dict(available=False, reason="host GPU inventory unavailable")
    devices = [
        (int(free.strip()), uuid.strip())
        for uuid, free in (line.split(",") for line in query.stdout.splitlines())
    ]
    if not devices:
        return dict(available=False, reason="no visible devices")
    _, device = max(devices)
    saved = DEST / "featurebench-device-control.json"
    if (
        saved.exists()
        and not Path("/usr/lib/x86_64-linux-gnu/libEGL_nvidia.so.580.173.02").exists()
    ):
        prior = json.loads(saved.read_text())
        if prior["compute_probe"].get("available"):
            from probe_featurebench_compute_v291 import check

            receipt = check(client, image, device)
            receipt["standard_interface_control"] = prior["cdi"]
            return receipt
    # Use the exact CDI device already advertised by the project daemon. The CLI
    # handles CDI HostConfig differences across Docker API versions.
    cdi = "nvidia.com/gpu=" + device
    found = {r.get("ID") for r in client.info().get("DiscoveredDevices", [])}
    request = ["--device", cdi] if cdi in found else ["--gpus", "device=" + device]
    docker_cmd = [
        "docker",
        "-H",
        "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock"),
    ]
    import uuid

    name = "proworksim-v291-device-" + uuid.uuid4().hex
    try:
        res = subprocess.run(
            [
                *docker_cmd,
                "run",
                "--rm",
                "--name",
                name,
                "--pull=never",
                "--network",
                "none",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--memory",
                "1g",
                "--cpus",
                "1",
                "--pids-limit",
                "64",
                "--label",
                "proworksim.experiment=v291-featurebench-device-query",
                *request,
                "--entrypoint",
                "nvidia-smi",
                image,
                "--query-gpu=uuid",
                "--format=csv,noheader",
            ],
            text=True,
            capture_output=True,
            timeout=45,
        )
        return dict(
            available=res.returncode == 0 and device in res.stdout.splitlines(),
            exit=res.returncode,
            selected_device_seen=device in res.stdout.splitlines(),
            interface="CDI" if cdi in found else "device request",
            diagnostic=res.stderr.strip()[-350:],
        )
    except subprocess.TimeoutExpired:
        subprocess.run([*docker_cmd, "rm", "-f", "-v", name], capture_output=True, timeout=30)
        return dict(available=False, reason="device enumeration timeout")


def run(image):
    inventory = json.loads((DEST / "featurebench-environment.json").read_text())
    keys = {r["task"]: r for r in inventory["tasks"]}
    fields = [
        "instance_id",
        "repo",
        "base_commit",
        "image_name",
        "problem_statement",
        "patch",
        "FAIL_TO_PASS",
        "repo_settings",
    ]
    local = pq.read_table(
        INTAKE / "datasets/FeatureBench/data/full-00000-of-00001.parquet", columns=fields
    ).to_pylist()
    rows = {}
    specs = []
    for r in local:
        k = r["instance_id"]
        if k not in keys:
            continue
        entry = keys[k]
        r["level"] = int(entry["level"][-1])
        task = TaskInstance.from_dict(r)
        if (
            r["base_commit"],
            r["repo"],
            r["image_name"],
            sha256(task.problem_statement.encode()).hexdigest(),
        ) != (entry["base"], entry["repo"], entry["image"], entry["issue_sha256"]):
            raise ValueError("Public task mismatch")
        if task.level == 1 and not (task.patch or "").strip():
            raise ValueError("Missing Level 1 initialization patch")
        short_ref = task.get_repo_settings().get("commit", "")
        if not (len(short_ref) >= 7 and entry["base"].startswith(short_ref)):
            raise ValueError("Official repository settings disagree with the public source commit")
        rows[k] = task
        specs.append(
            dict(
                task=k,
                official_source_prefix=short_ref,
                level=task.level,
                repo=r["repo"],
                need_gpu=task.get_docker_runtime_config()["need_gpu"],
                valid_mask=bool(task.patch),
                hidden_test_paths_valid=all(
                    testbed_test_file(x).startswith("/testbed/") for x in task.fail_to_pass
                ),
            )
        )
    if set(rows) != set(keys):
        raise ValueError("Incomplete official public identity coverage")
    if not image:
        (DEST / "featurebench-static-admission.json").write_text(
            json.dumps(dict(official_instances=len(rows), profiles=specs, worker_calls=0), indent=2)
            + "\n"
        )
        return

    chosen = sorted(k for k, r in keys.items() if r["image"] == image and rows[k].level == 1)
    if not chosen:
        raise ValueError("Select an image with a Level 1 control")
    task = rows[chosen[0]]
    pinned = inventory["images"][image]
    meta = dict(
        instance=task.instance_id,
        repo=keys[task.instance_id]["repo"],
        manifest=pinned["manifest"],
        image_id=pinned["config"],
        api_calls=0,
        worker_actions=0,
        official_scores=0,
    )
    out = DEST / ("featurebench-smoke-" + task.instance_id + ".json")
    # The pilot and the batch may become ready at the same instant.
    lockdir = ROOT / "runs/osa-conditional-index-v291"
    lockdir.mkdir(parents=True, exist_ok=True)
    joblock = (lockdir / (task.instance_id + ".lock")).open("a")
    fcntl.flock(joblock, fcntl.LOCK_EX)
    if out.exists():
        previous = json.loads(out.read_text())
        if (
            previous.get("image_id") == pinned["config"]
            and previous.get("own_container_removed")
            and previous.get("status")
            in (
                "isolated_workspace_and_public_entry_verified",
                "workspace_verified_gpu_unavailable",
            )
        ):
            return
    if out.exists():
        old = out.read_bytes()
        history = DEST / "featurebench-smoke-history"
        history.mkdir(exist_ok=True)
        (history / (task.instance_id + "-" + sha256(old).hexdigest()[:12] + ".json")).write_bytes(
            old
        )
    client = docker.DockerClient(
        base_url="unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock"), timeout=180
    )
    if client.images.get(pinned["config"]).id != pinned["config"]:
        raise ValueError("Pinned image unavailable")
    container = client.containers.create(
        pinned["config"],
        entrypoint=["sleep"],
        command=["infinity"],
        user="0:0",
        network_mode="none",
        cap_drop=["ALL"],
        security_opt=["no-new-privileges:true"],
        mem_limit="3g",
        memswap_limit="3g",
        nano_cpus=2_000_000_000,
        pids_limit=128,
        labels={"proworksim.experiment": "v291-featurebench-admission"},
    )
    wire = LocalTransport()

    def command(cmd):
        code, out = wire.exec_command(container, cmd, None)
        if code != 0:
            raise ValueError("Environment command failed: " + str(code) + " " + out.strip()[-250:])
        return out.strip()

    def expire(signum, frame):
        raise TimeoutError("Official workspace control exceeded its time allowance")

    old_alarm = signal.signal(signal.SIGALRM, expire)
    old_term = signal.signal(signal.SIGTERM, expire)
    signal.alarm(780)
    try:
        container.start()
        with tempfile.TemporaryDirectory() as temp:
            git_base = wire.exec_command(
                container,
                "git -c safe.directory=/root/my_repo -C /root/my_repo rev-parse HEAD",
                None,
            )
            meta["image_source_head"] = git_base[1].strip() if git_base[0] == 0 else None
            if (
                meta["image_source_head"]
                and meta["image_source_head"] != keys[task.instance_id]["base"]
            ):
                raise ValueError(
                    "Available source repository HEAD differs from the public task baseline"
                )
            meta["source_binding"] = (
                "source HEAD and pinned image"
                if meta["image_source_head"]
                else "pinned task image and matching task-specific mask; no source Git HEAD in image"
            )
            prepared = RuntimeHandler(wire)._initialize_level1(
                container, task, Path(temp) / "init.log", white_box=False
            )
            if not prepared:
                raise ValueError("Official Level 1 initialization failed")
            command(
                'test ! -e /root/my_repo && test ! -e /tmp/mask.patch && test -z "$(git -C /testbed status --porcelain)"'
            )
            if any(
                wire.exec_command(
                    container, "test ! -e " + shlex.quote(testbed_test_file(t)), None
                )[0]
                for t in task.fail_to_pass
            ):
                raise ValueError("Hidden target still present")
            meta["checkout_tree"] = command("git -C /testbed rev-parse HEAD^{tree}")
            meta["test_entry"] = command(
                "cd /testbed && /opt/miniconda3/envs/testbed/bin/python -m pytest --version"
            )
            # An isolated public runner control exercises test collection without importing a model or hidden task tests.
            meta["runner_control"] = command(
                "cd /testbed && printf 'def test_checkout_visible():\n    import os\n    assert os.path.isdir(\"/testbed/.git\")\n' > /tmp/test_v291_public_runner.py && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /opt/miniconda3/envs/testbed/bin/python -m pytest -c /dev/null -q /tmp/test_v291_public_runner.py"
            ).splitlines()[-1]
            meta["official_test_command"] = task.get_repo_settings().get("test_cmd")
            if task.instance_id.startswith("pypa__packaging."):
                meta["public_smoke"] = command(
                    "cd /testbed && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=src /opt/miniconda3/envs/testbed/bin/python -m pytest tests/test_version.py -q --maxfail=1"
                ).splitlines()[-1]
            meta["status"] = "isolated_workspace_and_public_entry_verified"
            if task.get_docker_runtime_config()["need_gpu"]:
                meta["gpu_probe"] = gpu_visibility(client, pinned["config"])
                if not meta["gpu_probe"]["available"]:
                    meta["status"] = "workspace_verified_gpu_unavailable"
    except Exception as error:
        meta.update(status="unresolved", error=str(error)[:200])
        raise
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGALRM, old_alarm)
        try:
            container.remove(force=True, v=True)
            meta["own_container_removed"] = True
        finally:
            out.write_text(json.dumps(meta, indent=2) + "\n")
            client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image")
    run(parser.parse_args().image)
