"""Import one official digest from a domestic registry into the project cache; preserve completed layers."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
import re
import subprocess
import time
import threading
from urllib.parse import urlencode, urlsplit
from admit_featurebench_v291 import DEST, ROOT, TYPES

HOST = "https://docker.apiba.cn"
IMAGE = "libercoders/featurebench-specs_packaging-instance_c393a6a8"
RUN = ROOT / "runs/osa-conditional-index-v291"
CACHE = RUN / "packaging-oci"
CURL = [
    "curl",
    "--noproxy",
    "*",
    "--fail",
    "--silent",
    "--show-error",
    "--connect-timeout",
    "15",
    "--config",
    "-",
]


def capture(url, opts=(), auth=""):
    return subprocess.check_output(
        [*CURL, "--max-time", "30", *opts, url], input=auth.encode(), stderr=subprocess.DEVNULL
    )


def credential(url):
    # A 401 HEAD is expected. Never send a credential to a redirect or print it.
    answer = subprocess.run(
        [*CURL, "--max-time", "15", "--head", url],
        input=b"",
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    challenge = next(
        (
            h
            for h in answer.stdout.decode().splitlines()
            if h.lower().startswith("www-authenticate:")
        ),
        None,
    )
    if not challenge:
        if answer.returncode:
            raise RuntimeError("Could not acquire anonymous registry scope")
        return ""
    values = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = values.pop("realm")
    if urlsplit(realm).scheme != "https" or urlsplit(realm).hostname != "docker.apiba.cn":
        raise ValueError("Unexpected auth origin")
    token = json.loads(capture(realm + "?" + urlencode(values)))["token"]
    if not re.fullmatch(r"[A-Za-z0-9_.+/=\-]+", token):
        raise ValueError("Invalid bearer form")
    return 'header = "Authorization: Bearer ' + token + '"\n'


AUTH_LOCK = threading.Lock()
AUTH_CACHE = {}


def scoped_credential(image, host=HOST):
    # One anonymous token per registry/repository, shared between concurrent layers.
    with AUTH_LOCK:
        key = (host, image)
        cached = AUTH_CACHE.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        if host == HOST:
            result = credential(host + "/v2/" + image + "/manifests/latest")
        elif host == "https://docker.1ms.run":
            url = (
                host
                + "/openapi/v1/auth/token?"
                + urlencode(dict(service="docker.1ms.run", scope="repository:" + image + ":pull"))
            )
            token = json.loads(capture(url))["token"]
            if not re.fullmatch(r"[A-Za-z0-9_.+/=\-]+", token):
                raise ValueError("Unexpected token format")
            result = 'header = "Authorization: Bearer ' + token + '"\n'
        else:
            raise ValueError("Unknown registry")
        AUTH_CACHE[key] = (time.monotonic() + 100, result)
        return result


def manifest(image, record, host=HOST):
    url = host + "/v2/" + image + "/manifests/" + record["manifest"]
    raw = capture(url, ["-H", "Accept: " + TYPES], scoped_credential(image, host))
    if "sha256:" + sha256(raw).hexdigest() != record["manifest"]:
        raise ValueError("Mirror manifest differs from the frozen reference")
    return json.loads(raw)


def get_blob(image, blob, directory, host=HOST):
    digest = blob["digest"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Invalid OCI descriptor")
    total = blob["size"]
    target = directory / digest[7:]
    tmp = target.with_suffix(".partial")
    if target.is_file() and target.stat().st_size == total:
        return target
    url = host + "/v2/" + image + "/blobs/" + digest
    auth = scoped_credential(image, host)
    if host != HOST:
        h = capture(url, ["--max-filesize", "4096", "-D", "-", "-o", "/dev/null"], auth).decode()
        dest = next(
            (v.partition(": ")[2] for v in h.splitlines() if v.lower().startswith("location: ")),
            None,
        )
        if (
            not dest
            or urlsplit(dest).scheme != "https"
            or urlsplit(dest).hostname != "cloudfront-docker-cf.mrs.1ms.run"
            or any(c in dest for c in '"\r\n\\')
        ):
            raise ValueError("Unexpected delivery route")
        # The origin credential never goes to the cross-origin CDN; keep the signed URL out of argv.
        auth = 'url = "' + dest + '"\n'
        url = None
    # Both known mirrors can ignore Range. Preserve existing bytes and verify the prefix on replay.
    existing = tmp.stat().st_size if tmp.exists() else 0
    if existing > total:
        raise ValueError("Invalid retained partial size")
    h = sha256()
    if existing != total:
        cmd = [
            *CURL,
            "--speed-time",
            "180",
            "--speed-limit",
            "32768",
            "--max-filesize",
            str(total),
            url,
        ]
        cmd = [x for x in cmd if x is not None]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            proc.stdin.write(auth.encode())
            proc.stdin.close()
            with tmp.open("r+b" if existing else "wb") as dest:
                remaining = existing
                for chunk in iter(lambda: proc.stdout.read(1024 * 1024), b""):
                    h.update(chunk)
                    keep = min(remaining, len(chunk))
                    if keep and dest.read(keep) != chunk[:keep]:
                        raise ValueError("Retained partial disagrees with mirror")
                    remaining -= keep
                    if keep < len(chunk):
                        dest.write(chunk[keep:])
            if proc.wait():
                raise RuntimeError("Transfer failed; incomplete blob retained")
    else:
        with tmp.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
    if tmp.stat().st_size != total or "sha256:" + h.hexdigest() != digest:
        raise ValueError("Failed blob integrity check")
    os.replace(tmp, target)
    return target


def load_pinned(image, spec, paths):
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    from verified_image_prepare_v054 import stream_load, file_stat

    key = image.split("/")[-1]
    obj = dict(
        config_digest=spec["config"]["digest"],
        image_name="proworksim/featurebench-admission",
        tag=key,
        instance_id=key,
        config=spec["config"],
        layers=spec["layers"],
    )
    blobs = {k: {"path": str(p)} for k, p in paths.items()}
    proof = {k: {"stat": file_stat(p)} for k, p in paths.items()}
    return stream_load(obj, blobs, proof, RUN, 32 * 2**30)


def stage():
    record = json.loads((DEST / "featurebench-environment.json").read_text())["images"][IMAGE]
    spec = manifest(IMAGE, record)
    directory = CACHE / "blobs/sha256"
    directory.mkdir(parents=True, exist_ok=True)
    blobs = sorted([spec["config"], *spec["layers"]], key=lambda b: -b["size"])
    with ThreadPoolExecutor(4) as pool:
        paths = dict(
            zip(
                (b["digest"] for b in blobs),
                pool.map(lambda b: get_blob(IMAGE, b, directory), blobs),
                strict=True,
            )
        )
    loaded = load_pinned(IMAGE, spec, paths)
    return dict(
        image=IMAGE,
        config=loaded["image_id"],
        manifest=record["manifest"],
        verified_compressed_bytes=sum(b["size"] for b in blobs),
        route=HOST,
        worker_calls=0,
    )


if __name__ == "__main__":
    start = time.monotonic()
    result = stage()
    result["seconds"] = round(time.monotonic() - start, 2)
    (DEST / "featurebench-smallest-import.json").write_text(json.dumps(result, indent=2) + "\n")
