"""Assess public task identity and the existing project Docker cache; read only small registry manifests."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "artifacts/osa-conditional-index-v291"
DATA = ROOT / "runs/benchmark-intake-20261130/public/FeatureBench/test.jsonl"
HOST = "https://docker.1ms.run"
TYPES = ", ".join(
    (
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
    )
)
SOCKET = "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def metadata(image):
    if not re.fullmatch(r"libercoders/[a-z0-9._-]+", image):
        raise ValueError("Unexpected image name")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def get(url, headers):
        with opener.open(urllib.request.Request(url, headers=headers), timeout=18) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("unexpected registry metadata size")
            return json.loads(raw), raw, response.headers

    try:
        token, _, _ = get(
            HOST
            + "/openapi/v1/auth/token?"
            + urllib.parse.urlencode(
                dict(service="docker.1ms.run", scope="repository:" + image + ":pull")
            ),
            {},
        )
        headers = {"Authorization": "Bearer " + token["token"], "Accept": TYPES}
        url = HOST + "/v2/" + image + "/manifests/"
        body, raw, h = get(url + "latest", headers)
        tag = "sha256:" + sha256(raw).hexdigest()
        if h.get("Docker-Content-Digest") and tag != h["Docker-Content-Digest"]:
            raise ValueError("tag digest mismatch")
        manifest = tag
        if "manifests" in body:
            manifest = next(
                x["digest"]
                for x in body["manifests"]
                if x.get("platform", {}).get("os") == "linux"
                and x["platform"].get("architecture") == "amd64"
            )
            body, raw, h = get(url + manifest, headers)
            if manifest != "sha256:" + sha256(raw).hexdigest():
                raise ValueError("platform digest mismatch")
        layers = [dict(digest=x["digest"], bytes=x["size"]) for x in body["layers"]]
        return dict(
            tag_digest=tag,
            manifest=manifest,
            config=body["config"]["digest"],
            layers=layers,
            compressed_bytes=sum(x["bytes"] for x in layers),
            metadata_status="pinned",
        )
    except (OSError, KeyError, ValueError, StopIteration) as err:
        return dict(
            metadata_status="unresolved", error=type(err).__name__, http=getattr(err, "code", None)
        )


def run():
    rows = [json.loads(l) for l in DATA.open()]
    history = {json.loads(l)["repo"].lower() for l in (DEST / "experience_cases.jsonl").open()}
    prev = json.loads((ROOT / "artifacts/osa-pattern-index-v287/v288/protocol.json").read_text())
    history.update(r["repo"].lower() for r in prev["rows"])
    selected = [r for r in rows if r["repo"].lower() not in history]
    pool = sorted({r["image_name"] for r in selected})
    listing = subprocess.check_output(
        [
            "docker",
            "-H",
            SOCKET,
            "image",
            "ls",
            "--no-trunc",
            "--format",
            "{{.Repository}}:{{.Tag}} {{.ID}}",
        ],
        text=True,
    )
    local = {line.split()[1] for line in listing.splitlines()}
    path = DEST / "featurebench-environment.json"
    previous = json.loads(path.read_text())["images"] if path.exists() else {}

    def one(image):
        info = previous.get(image, {})
        if info.get("metadata_status") != "pinned":
            info = metadata(image)
        info["local_config_id_match"] = info.get("config") in local
        return image, info

    with ThreadPoolExecutor(3) as workers:
        images = dict(workers.map(one, pool))
    by_layer = {l["digest"]: l["bytes"] for i in images.values() for l in i.get("layers", [])}
    tasks = []
    for r in selected:
        assert r["problem_statement"] and re.fullmatch("[0-9a-f]{40}", r["base_commit"])
        tasks.append(
            dict(
                task=r["instance_id"],
                repo=r["repo"],
                base=r["base_commit"],
                level=r["instance_id"].split(".")[-1],
                image=r["image_name"],
                issue_sha256=sha256(r["problem_statement"].encode()).hexdigest(),
            )
        )
    result = dict(
        public_table_sha256=sha256(DATA.read_bytes()).hexdigest(),
        full=len(rows),
        excluded_repositories=sorted(history),
        eligible_tasks=len(tasks),
        repositories=Counter(r["repo"] for r in tasks),
        levels=Counter(r["level"] for r in tasks),
        distinct_layers_compressed_bytes=sum(by_layer.values()),
        images=images,
        tasks=tasks,
        metadata_only=True,
        api_calls=0,
        admitted_worker_tasks=0,
    )
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    run()
