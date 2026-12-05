"""Isolated compute-only fallback when the host's shared CDI advertises stale optional graphics libraries."""

import io
from pathlib import Path
import subprocess
import tarfile

import docker


PROBE = """
import ctypes,json
from ctypes import c_int,c_void_p,c_uint,c_char_p,byref,create_string_buffer
ml=ctypes.CDLL('/tmp/libnvidia-ml.so.1')
cuda=ctypes.CDLL('/tmp/libcuda.so.1')
ret={}
ret['nvml_init']=ml.nvmlInit_v2()
handle=c_void_p()
ret['selected_uuid']=ml.nvmlDeviceGetHandleByUUID(c_char_p(__import__('os').environ['PROBE_UUID'].encode()),byref(handle))
ret['cu_init']=cuda.cuInit(0)
n=c_int()
ret['cu_count_status']=cuda.cuDeviceGetCount(byref(n))
ret['cuda_visible_count']=n.value
print(json.dumps(ret))
raise SystemExit(int(any(ret[k]!=0 for k in ('nvml_init','selected_uuid','cu_init','cu_count_status')) or n.value!=1))
"""


def check(client, image, device):
    import json

    from xml.etree import ElementTree

    report = ElementTree.fromstring(
        subprocess.check_output(["nvidia-smi", "-q", "-x", "-i", device], timeout=10)
    )
    if report.findtext("gpu/uuid") != device:
        return dict(available=False, reason="selected GPU disappeared")
    minor = int(report.findtext("gpu/minor_number"))
    version = report.findtext("driver_version")
    devices = ["/dev/nvidiactl", "/dev/nvidia-uvm", f"/dev/nvidia{minor}"]
    libraries = {
        name: (Path("/usr/lib/x86_64-linux-gnu") / name).resolve(strict=True)
        for name in ("libcuda.so.1", "libnvidia-ml.so.1")
    }
    if any(not p.name.endswith("." + version) for p in libraries.values()):
        return dict(
            available=False, reason="installed compute library versions do not match kernel driver"
        )
    obj = None
    try:
        obj = client.containers.create(
            image,
            entrypoint=["sleep"],
            command=["infinity"],
            devices=[f"{p}:{p}:rw" for p in devices],
            environment={
                "NVIDIA_VISIBLE_DEVICES": "void",
                "CUDA_VISIBLE_DEVICES": device,
                "PROBE_UUID": device,
            },
            network_mode="none",
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit="1g",
            memswap_limit="1g",
            nano_cpus=1_000_000_000,
            pids_limit=64,
            labels={"proworksim.experiment": "v291-featurebench-compute-only"},
        )
        obj.start()
        # Only these two public driver files are copied into the disposable container.
        with io.BytesIO() as payload:
            with tarfile.open(fileobj=payload, mode="w") as t:
                for name, p in libraries.items():
                    t.add(p, arcname=name, recursive=False)
            if not obj.put_archive("/tmp", payload.getvalue()):
                raise RuntimeError("Compute-library transfer failed")
        out = obj.exec_run(
            [
                "bash",
                "-c",
                'for p in /opt/miniconda3/envs/testbed/bin/python /opt/conda/envs/testbed/bin/python python3; do command -v "$p" >/dev/null && exec "$p" -c "$1"; done; exit 4',
                "probe",
                PROBE,
            ],
            environment={"LD_LIBRARY_PATH": "/tmp"},
        )
        body = out.output.decode(errors="replace").strip()
        try:
            obs = json.loads(body)
        except ValueError:
            obs = {"error": body[-300:]}
        return dict(
            available=out.exit_code == 0,
            interface="single GPU device and container-local compute libraries",
            driver=version,
            host_directory_mounts=0,
            observations=obs,
            model_calls=0,
        )
    except (docker.errors.DockerException, OSError, RuntimeError) as e:
        return dict(available=False, interface="single GPU device", reason=str(e)[-400:])
    finally:
        if obj is not None:
            obj.remove(force=True, v=True)


if __name__ == "__main__":
    import json

    root = Path(__file__).resolve().parents[2]
    r = json.loads((root / "artifacts/osa-pattern-index-v287/v288/protocol.json").read_text())[
        "rows"
    ][0]
    device = max(
        (int(f), u.strip())
        for u, f in (
            l.split(",")
            for l in subprocess.check_output(
                ["nvidia-smi", "--query-gpu=uuid,memory.free", "--format=csv,noheader,nounits"],
                text=True,
            ).splitlines()
        )
    )[1]
    client = docker.DockerClient(
        base_url="unix://" + str(root / "runs/software-panel-v053/docker/docker.sock")
    )
    try:
        result = check(client, r["actor_image"], device)
    finally:
        client.close()
    print(result)
    (root / "artifacts/osa-conditional-index-v291/featurebench-device-control.json").write_text(
        json.dumps(
            dict(
                cdi="references absent libEGL_nvidia.so.580.173.02",
                fixture=r["actor_image"],
                compute_probe=result,
            ),
            indent=2,
        )
        + "\n"
    )
