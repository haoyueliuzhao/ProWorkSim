"""Dedicated user vLLM process on an owner-only Unix socket. No model hub lookups."""

import os
import sys
import json
import subprocess
import shutil
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from proworksim.software_benchmark_ref_host_v061 import launch_spec
from fetch_local_v318 import WORK, MODELS
import peer_trial_v326 as repeat


def main(key, index, profile="v318", replica="0", admission="idle", *, kv_bytes=None):
    if profile not in (
        "v318",
        "v319",
        "v320",
        "v321",
        "v322",
        "v323",
        "v324",
        "v326",
        *repeat.FRACTIONS,
    ) or replica not in (
        ("0", "1", "2", "3", "4") if profile == "v353"
        else ("0", "1", "2", "3") if profile in ("v324", "v326", *repeat.FRACTIONS) else ("0", "1")
    ):
        raise ValueError(profile)
    constrained = profile in (
        "v319",
        "v320",
        "v321",
        "v322",
        "v323",
        "v324",
        "v326",
        *repeat.FRACTIONS,
    )
    window = 131072 if constrained else 65536
    utilization = 0.65 if constrained and key == "G" else 0.58
    if key not in MODELS or not index.isdecimal():
        raise ValueError("Unknown model or GPU")
    os.umask(0o077)
    if json.loads((WORK / "verified.json").read_bytes()) != MODELS:
        raise ValueError("Unsealed download")
    path = WORK / key
    for filename, entry in MODELS[key]["files"].items():
        if (path / filename).stat().st_size != entry["size"]:
            raise ValueError(filename)
    suffix = (
        "-" + replica
        if profile in ("v320", "v321", "v322", "v323", "v324", "v326", *repeat.FRACTIONS)
        else ""
    )
    cache = (WORK / profile if constrained else WORK) / ("runtime-" + key + suffix)
    if profile in repeat.FRACTIONS:
        cache = repeat.folder(profile) / cache.name
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    if WORK.stat().st_uid != os.getuid() or WORK.stat().st_mode & 0o077:
        raise PermissionError("Private storage required")
    if shutil.disk_usage(WORK).free < 128 * 1024**3:
        raise ValueError("Insufficient storage")
    socket = cache / "inference.sock"
    if socket.exists():
        raise RuntimeError("Existing inference socket")
    output = subprocess.check_output(
        [
            "nvidia-smi",
            "-i",
            index,
            "--query-gpu=uuid,memory.free,memory.total",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    uuid, free, total = output.strip().split(", ")
    if profile in ("v326", *repeat.FRACTIONS) and key == "Q":
        from queue_local_v326 import QWEN_FRACTION, required_vram

        utilization = repeat.FRACTIONS[profile] if profile in repeat.FRACTIONS else QWEN_FRACTION
        required = required_vram(int(total), utilization)
    else:
        required = int(total) * utilization + 6144
    if int(free) < required:
        raise ValueError("Insufficient free VRAM")
    if profile in ("v326", *repeat.FRACTIONS):
        from queue_local_v326 import idle_sample

        if admission not in {"idle", "shared"}:
            raise ValueError(admission)
        if admission == "idle" and int(index) not in idle_sample():
            raise ValueError("Device no longer idle")
    args = [
        "-m",
        "vllm.entrypoints.cli.main",
        "serve",
        str(path),
        "--served-model-name",
        MODELS[key]["repo"],
        "--uds",
        str(socket),
        "--dtype",
        "bfloat16",
        "--max-model-len",
        str(window),
        "--gpu-memory-utilization",
        str(utilization),
        "--max-num-seqs",
        "4",
        "--max-num-batched-tokens",
        "8192",
        "--enable-prefix-caching",
        "--enable-auto-tool-choice",
        "--tool-call-parser",
        "qwen3_coder",
        "--generation-config",
        "vllm",
        "--enforce-eager",
        "--no-enable-log-requests",
        "--disable-log-stats",
        "--enable-prompt-tokens-details",
        "--seed",
        "318",
    ]
    if profile in ("v320", "v321", "v322", "v323", "v324", "v326", *repeat.FRACTIONS):
        args[args.index("qwen3_coder")] = "pws_v320"
        args += [
            "--tool-parser-plugin",
            str(Path(__file__).with_name("submission_parser_v320.py").resolve()),
        ]
    if constrained:
        args += ["--tool-strict-level", "function"]
    if key == "Q":
        args += ["--language-model-only"]
    if profile in ("v326", *repeat.FRACTIONS) and key == "Q":
        args += ["--reasoning-parser", "qwen3"]
    if kv_bytes is not None:
        if profile in ("v347", "v348", "v351", "v351m", "v353"):
            sizes = {13*1024**3:4, 9*1024**3:2, 4608*1024**2:1}
            if key != "Q" or kv_bytes not in sizes:
                raise ValueError("Unregistered cache size")
            args[args.index("--max-num-seqs")+1] = str(sizes[kv_bytes])
        elif profile not in ("v339", "v340", "v340c", "v341", "v341p", "v341r1", "v341r2", "v341r3a", "v342", "v342r1", "v344", "v345") or key != "Q" or kv_bytes != 13 * 1024**3:
            raise ValueError("Unregistered KV configuration")
        args += ["--kv-cache-memory-bytes", str(kv_bytes)]
    cmd, env = launch_spec(args, gpu_uuid=uuid)
    env.update(
        TMPDIR=str(cache),
        XDG_CACHE_HOME=str(cache),
        HF_HOME=str(cache / "hf"),
        VLLM_CACHE_ROOT=str(cache / "vllm"),
        TRITON_CACHE_DIR=str(cache / "triton"),
        TORCHINDUCTOR_CACHE_DIR=str(cache / "inductor"),
        CUDA_CACHE_PATH=str(cache / "cuda"),
        OMP_NUM_THREADS="4",
        OPENBLAS_NUM_THREADS="1",
        VLLM_WORKER_MULTIPROC_METHOD="spawn",
        VLLM_HOST_IP="127.0.0.1",
    )
    (cache / "launch.json").write_text(
        json.dumps(
            dict(
                args=args, time=time.time(), gpu=index, uuid=uuid, revision=MODELS[key]["revision"]
            ),
            indent=2,
        )
    )
    with (cache / "service.log").open("a") as log:
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
        os.execve(cmd[0], cmd, env)


if __name__ == "__main__":
    main(*sys.argv[1:])
