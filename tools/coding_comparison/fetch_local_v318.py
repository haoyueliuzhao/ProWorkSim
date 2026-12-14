"""Resumable direct downloads from domestic mirrors, verified against frozen manifests."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import subprocess
import time
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path("/data1/proworksim-zhuxinrui/local318")
MODELS = json.loads((ROOT / "artifacts/local-v318/models.json").read_text())


def verify(path, f):
    if not path.is_file() or path.stat().st_size != f["size"]:
        return False
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(4194304), b""):
            h.update(part)
    if h.hexdigest() != f["sha256"]:
        return False
    return (
        f["lfs"]
        or hashlib.sha1(f"blob {f['size']}\0".encode() + path.read_bytes()).hexdigest() == f["blob"]
    )


def fetch(key, name):
    m = MODELS[key]
    target = WORK / key / name
    f = m["files"][name]
    if target.exists():
        if not verify(target, f):
            raise RuntimeError(target)
        return
    tmp = target.with_suffix(target.suffix + ".partial")
    host = "https://www.modelscope.cn/models/" + m["repo"] + "/resolve/"
    for url in (
        host + f["revision"] + "/" + name,
        host + "master/" + name,
        "https://hf-mirror.com/" + m["repo"] + "/resolve/" + m["revision"] + "/" + name,
    ):
        if not tmp.exists() or tmp.stat().st_size < f["size"]:
            subprocess.run(
                [
                    "curl",
                    "-q",
                    "--noproxy",
                    "*",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--retry",
                    "2",
                    "--connect-timeout",
                    "12",
                    "--speed-limit",
                    "4096",
                    "--speed-time",
                    "40",
                    "-fsSL",
                    "-C",
                    "-",
                    "-o",
                    str(tmp),
                    url,
                ]
            )
        if verify(tmp, f):
            tmp.replace(target)
            print(key, name, "ok", flush=True)
            return
        if tmp.exists() and tmp.stat().st_size >= f["size"]:
            tmp.rename(target.with_suffix(".invalid-" + str(time.time_ns())))
    raise RuntimeError(name)


if __name__ == "__main__":
    os.umask(0o077)
    for k in MODELS:
        (WORK / k).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        jobs = [
            pool.submit(fetch, k, n)
            for big in [False, True]
            for k, m in MODELS.items()
            for n in m["files"]
            if n.endswith("safetensors") == big
        ]
        failures = [str(j.exception()) for j in as_completed(jobs) if j.exception()]
        if failures:
            raise SystemExit(failures)
    (WORK / "verified.json").write_text(json.dumps(MODELS))
