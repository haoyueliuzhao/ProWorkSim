"""Bind an official masked FeatureBench tree to the existing native team workspace and public pytest callback."""

import fcntl
import featurebench_offline_v305 as offline
import io
import os
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import time
import threading
from types import SimpleNamespace
from xml.etree import ElementTree
from proworksim.repository_sources_v054 import MANIFEST_VERSION, decode_entry, tree_manifest
from proworksim.software_benchmark_candidates_v054 import reference
from proworksim.software_benchmark_episode_v066 import archive_bundle
from proworksim.software_benchmark_public_tests_v110 import selected_entry
from proworksim.software_featurebench_test_device import device_for_selection
from proworksim.storage import json_bytes, digest
from featurebench_observation_v292 import ROOT, RUN, read, save

SOCKET = "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")
PYTHON = "/opt/miniconda3/envs/testbed/bin/python"
FBPY = ROOT / "runs/benchmark-intake-20261130/venvs/featurebench/bin/python"
# PID 1 is a disposable runtime, never exposed as a worker tool. Only validated pytest selections are dispatched.
EXECUTE = """import json,os,sys
from pathlib import Path
from public_test_execution_v175 import execute_public_entry
cfg=json.loads(Path('/tmp/pws-v292/entry.json').read_text())
env=dict(os.environ)
env.update(PATH='/opt/miniconda3/envs/testbed/bin:'+env.get('PATH',''),CONDA_PREFIX='/opt/miniconda3/envs/testbed',CONDA_DEFAULT_ENV='testbed',PYTEST_ADDOPTS='-rA --tb=short --color=no',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
result=execute_public_entry(cfg['entry'],root=Path('/testbed'),environment=env,timeout_seconds=cfg['timeout'])
print(json.dumps(result,ensure_ascii=True))
"""


def put_files(container, folder, entries):
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as tar:
        for name, raw in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(raw))
    if not container.put_archive(folder, payload.getvalue()):
        raise RuntimeError("Control upload failed")


class FeatureBenchActor:
    @staticmethod
    def public_context(config, public):
        from proworksim.software_organization_runtime_v204 import public_context

        return public_context(
            {
                **config,
                "public_test_entry": {
                    **config["public_test_entry"],
                    "argv": [PYTHON, "-m", "pytest"],
                },
            },
            public,
        )

    def __init__(self, row, folder, *, resume_test_calls=0):
        if resume_test_calls:
            raise ValueError("Only a fresh disjoint prefix is registered")
        self.row = row
        self.folder = Path(folder)
        self.folder.mkdir(parents=True)
        self.rpc = SimpleNamespace(failed=False, closed=False)
        self.public = {"public_python": PYTHON}
        self.entry = dict(
            version="v064-repository-public-test-entry-r1",
            instance_id=row["instance_id"],
            argv=[PYTHON, "-m", "pytest"],
            cwd="/testbed",
            timeout_seconds=180,
            hidden_material_used=False,
        )
        self.image = None
        self.client = None
        self.deadline = None

    def start(self):
        import docker

        receipt = self.folder / "workspace.json"
        try:
            subprocess.run(
                [
                    str(FBPY),
                    str(Path(__file__).with_name("prepare_native_featurebench_v292.py")),
                    str(self.row["index"]),
                    str(self.folder),
                ],
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k not in {"PYTHONPATH", "PYTHONHOME", "LD_LIBRARY_PATH", "VIRTUAL_ENV"}
                },
                check=True,
                timeout=900,
            )
        finally:
            if receipt.exists():
                self.image = read(receipt)["image"]
        self.client = docker.DockerClient(base_url=SOCKET, timeout=420)
        archive = self.folder / "baseline.tar"
        self.baseline = archive_bundle(archive)
        self.baseline.update(
            capture_scope="complete_preisolated_public_worktree",
            transport_capture_scope="official_level1_masked_worktree_before_worker_start",
        )
        snap = self.folder / "initial-tree.json"
        save(snap, self.baseline)
        archive.unlink()
        cfg = read(self.row["configuration"]["path"])
        task = cfg["public_task"]
        source = dict(
            instance_id=self.row["instance_id"],
            repo=task["repo"],
            base_commit=task["base_commit"],
            dataset_revision="76b4a4566e04f4bcc13c35125d4f301791efa736",
        )
        save(
            self.folder / "source-manifest.json",
            dict(
                version=MANIFEST_VERSION,
                tasks=[
                    dict(
                        task_id=source["instance_id"],
                        problem_statement=task["problem_statement"],
                        source_identity=source,
                        file_policy=self.baseline["file_policy"],
                        initial_tree={**reference(snap), "path": "initial-tree.json"},
                        tree_sha256=self.baseline["tree"]["tree_sha256"],
                    )
                ],
            ),
        )
        return self

    def bind_deadline(self, deadline):
        self.deadline = deadline.hard_at

    def close(self):
        if self.image:
            subprocess.run(
                ["docker", "-H", SOCKET, "image", "rm", self.image],
                stdout=subprocess.DEVNULL,
                check=True,
            )
            self.image = None
        if self.client:
            self.client.close()
        self.rpc.closed = True

    def test(self, *, files, entry_metadata, request):
        if (
            request["actor_id"] != self.world.scheduled_member
            or request["actor_id"] not in self.world.live_members()
        ):
            raise ValueError("Unschedulable test requester")
        tree = tree_manifest(files, entry_metadata)["tree_sha256"]
        if (
            tree != request["tree_sha256"]
            or request["hidden_evaluation"]
            or request["arbitrary_command"]
        ):
            raise ValueError("Invalid selection or version")
        entry, chosen = selected_entry(
            self.entry, request["public_test_selection"], files=files, entry_metadata=entry_metadata
        )
        route = device_for_selection(chosen, files)
        save(self.folder / ("device-route-" + str(request["call_index"]) + ".json"), route)
        c = None
        lock = None
        devices = []
        stop = threading.Event()
        guard = None
        stopped = []
        env = {"NVIDIA_VISIBLE_DEVICES": "void", "CUDA_VISIBLE_DEVICES": "", **offline.environment(self.row.get("local_test_profile"))}
        try:
            if route["device"] == "cuda":
                # Lease headroom, independent of whether other processes use the device.
                rows = subprocess.check_output(
                    [
                        "nvidia-smi",
                        "--query-gpu=index,uuid,memory.free",
                        "--format=csv,noheader,nounits",
                    ],
                    text=True,
                )
                for free, device in sorted(
                    [(int(z), u.strip()) for i, u, z in [v.split(",") for v in rows.splitlines()]],
                    reverse=True,
                ):
                    if free < 12 * 1024:
                        continue
                    candidate = (RUN / (device + ".explicit-cuda-test-lock")).open("a")
                    try:
                        fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        candidate.close()
                        continue
                    lock = candidate
                    break
                if lock is None:
                    raise RuntimeError("No device with registered test headroom")
                report = ElementTree.fromstring(
                    subprocess.check_output(["nvidia-smi", "-q", "-x", "-i", device])
                )
                minor = int(report.findtext("gpu/minor_number"))
                devices = [
                    f"{p}:{p}:rw"
                    for p in ("/dev/nvidiactl", "/dev/nvidia-uvm", f"/dev/nvidia{minor}")
                ]
                env.update(
                    CUDA_VISIBLE_DEVICES=device,
                    LD_LIBRARY_PATH="/tmp/pws-v292-driver:/usr/local/nvidia/lib:/usr/local/nvidia/lib64",
                )
            c = self.client.containers.create(
                self.image,
                entrypoint=["sleep"],
                command=["infinity"],
                network_mode="none",
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                nano_cpus=2_000_000_000,
                mem_limit="6g",
                memswap_limit="6g",
                pids_limit=192,
                devices=devices,
                environment=env,
                labels={
                    "proworksim.experiment": "v292-public-test",
                    "proworksim.slot": self.row["instance_id"],
                },
            )
            c.start()
            offline.install(c, self.row.get("local_test_profile"))
            if devices:

                def monitor():
                    try:
                        while not stop.wait(1):
                            ps = c.top(ps_args="-eo pid")
                            col = [str(k).upper() for k in ps["Titles"]].index("PID")
                            own = {line[col].strip() for line in ps.get("Processes") or []}
                            out = subprocess.check_output(
                                [
                                    "nvidia-smi",
                                    "-i",
                                    device,
                                    "--query-compute-apps=pid,used_memory",
                                    "--format=csv,noheader,nounits",
                                ],
                                text=True,
                                timeout=6,
                            )
                            used = sum(
                                int(mem.strip())
                                for line in out.splitlines()
                                if "," in line
                                for pid, mem in [line.split(",")]
                                if pid.strip() in own and mem.strip().isdigit()
                            )
                            remaining = int(
                                subprocess.check_output(
                                    [
                                        "nvidia-smi",
                                        "-i",
                                        device,
                                        "--query-gpu=memory.free",
                                        "--format=csv,noheader,nounits",
                                    ],
                                    text=True,
                                    timeout=6,
                                ).strip()
                            )
                            if used > min(8192, free // 3) or remaining < 4096:
                                stopped.append("shared GPU headroom")
                                c.kill()
                                return
                    except Exception as exc:
                        if not stop.is_set():
                            stopped.append("device monitoring unavailable: " + type(exc).__name__)
                            try:
                                c.kill()
                            except Exception:
                                pass

                guard = threading.Thread(target=monitor, daemon=True)
                guard.start()

            def check(argv):
                res = c.exec_run(argv)
                if res.exit_code:
                    raise RuntimeError(
                        "Test setup failed: " + res.output.decode(errors="replace")[-240:]
                    )
                return res.output

            check(["mkdir", "-p", "/tmp/pws-v292", "/tmp/pws-v292-driver"])
            if devices:
                put_files(
                    c,
                    "/tmp/pws-v292-driver",
                    {
                        k: (Path("/usr/lib/x86_64-linux-gnu") / k).resolve(strict=True).read_bytes()
                        for k in ("libcuda.so.1", "libnvidia-ml.so.1")
                    },
                )
            if tree != self.baseline["tree"]["tree_sha256"]:
                check(
                    [
                        "find",
                        "/testbed",
                        "-mindepth",
                        "1",
                        "-maxdepth",
                        "1",
                        "!",
                        "-name",
                        ".git",
                        "-exec",
                        "rm",
                        "-rf",
                        "--",
                        "{}",
                        "+",
                    ]
                )
                with tempfile.TemporaryFile(dir=self.folder) as output:
                    with tarfile.open(fileobj=output, mode="w") as tar:
                        for p, content in files.items():
                            m = entry_metadata[p]
                            raw = decode_entry(p, content, m)
                            info = tarfile.TarInfo(p)
                            if m["kind"] == "symlink":
                                info.type = tarfile.SYMTYPE
                                info.linkname = raw.decode()
                                tar.addfile(info)
                            else:
                                info.size = len(raw)
                                info.mode = int(m["mode"][-3:], 8)
                                tar.addfile(info, io.BytesIO(raw))
                    output.seek(0)
                    if not c.put_archive("/testbed", output):
                        raise RuntimeError("Candidate transfer failed")
            timeout = min(entry["timeout_seconds"], self.deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError("Prefix deadline")
            put_files(
                c,
                "/tmp/pws-v292",
                {
                    "entry.json": json_bytes(dict(entry=entry, timeout=timeout)),
                    "run.py": EXECUTE.encode(),
                    **{
                        k: (ROOT / "tools" / k).read_bytes()
                        for k in ("public_test_execution_v175.py", "public_test_evidence_v175.py")
                    },
                },
            )
            v = json.loads(check([PYTHON, "/tmp/pws-v292/run.py"]))
            proof = {k: v[k] for k in ("validation_status", "counts", "test_evidence")}
            ex = dict(
                executed=True,
                command_executed=True,
                input_tree_sha256=tree,
                source_reference=request["source_reference"],
                argv=v["argv"],
                cwd="/testbed",
                returncode=v["returncode"],
                timed_out=v["timed_out"],
                wall_seconds=v["wall_seconds"],
                descendants_quiescent=True,
                stdout_sha256=v["output_sha256"],
                stdout_bytes=v["output_bytes"],
                stdout_utf8_strict=v["stdout_utf8_strict"],
                hidden_evaluator=False,
                model_supplied_command=False,
                device_routing=route,
                **proof,
                public_test_selection=chosen,
                public_test_selection_revision=request["public_test_selection_revision"],
                actor_id=request["actor_id"],
                organization_id=request["organization_id"],
                managed_request_sha256=digest(json_bytes(request)),
            )
            return dict(
                passed=v["passed"],
                **proof,
                execution=ex,
                groups={
                    "public_repository_tests": dict(
                        status="passed" if v["passed"] else "failed",
                        executed=True,
                        passed=v["passed"],
                        output=v["output"],
                        **proof,
                        tests=[
                            dict(test_id="repository-wide-public-entrypoint", passed=v["passed"])
                        ],
                    )
                },
                repository_collection_errors=[],
                verification_diagnostics=[],
            )
        except Exception as exc:
            self.rpc.failed = True
            save(
                self.folder / ("test-fault-" + str(request.get("call_index")) + ".json"),
                dict(
                    reason=str(exc)[:450],
                    guard=stopped,
                    version=request["source_reference"],
                    tree=tree,
                ),
            )
            raise
        finally:
            try:
                stop.set()
                if guard:
                    guard.join(timeout=15)
                if c is not None:
                    c.remove(force=True, v=True)
            finally:
                if lock:
                    lock.close()
