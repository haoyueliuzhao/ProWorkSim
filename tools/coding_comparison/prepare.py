"""Restore pinned source and dataset assets, or build solver-facing task lists offline."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode, urlparse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "runs/benchmark-intake-20261130"
CFG = ROOT / "config/coding-comparison"
LOCK = json.loads((CFG / "sources.json").read_text())


def get_sources():
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(NO_PROXY="*", GIT_LFS_SKIP_SMUDGE="1", GIT_TERMINAL_PROMPT="0")
    for name, repo in LOCK["sources"].items():
        path = CACHE / "src" / name
        path.mkdir(parents=True, exist_ok=True)

        def git(*args, check=True):
            return subprocess.run(
                ["git", "-c", "http.proxy=", *args],
                cwd=path,
                env=env,
                capture_output=True,
                check=check,
                text=True,
            )

        if not (path / ".git").exists():
            git("init", "-q")
            git("remote", "add", "origin", repo["url"])
        if git("remote", "get-url", "origin").stdout.strip() != repo["url"]:
            raise ValueError(f"Unexpected source for {name}")
        if git("rev-parse", "--verify", "HEAD", check=False).stdout.strip() != repo["commit"]:
            if git("status", "--porcelain").stdout.strip():
                raise ValueError(f"Existing edits at another revision in {name}")
            git("fetch", "--depth=1", "--filter=blob:none", "origin", repo["commit"])
            git("sparse-checkout", "init", "--cone")
            git("sparse-checkout", "set", *repo["paths"])
            git("checkout", "--detach", repo["commit"])
        for patch in sorted(CFG.glob(f"{name}-*.patch")):
            if git("apply", "--reverse", "--check", str(patch), check=False).returncode:
                upgrade = CFG / "upgrades" / patch.name
                if git("apply", "--check", str(patch), check=False).returncode and upgrade.is_file():
                    git("apply", "--check", str(upgrade))
                    git("apply", str(upgrade))
                else:
                    git("apply", str(patch))
                git("apply", "--reverse", "--check", str(patch))


class DomesticRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlparse(newurl)
        host = dest.hostname or ""
        if dest.scheme != "https" or not (
            host
            in {"modelscope.cn", "www.modelscope.cn", "cdn-lfs-cn-1.modelscope.cn", "hf-mirror.com"}
            or (".oss-cn-" in host and host.endswith(".aliyuncs.com"))
        ):
            raise ValueError(f"Destination outside domestic sources: {host}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get_tables():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), DomesticRedirect())
    for name, item in LOCK["datasets"].items():
        dest = CACHE / "datasets" / name / item["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and sha256(dest.read_bytes()).hexdigest() == item["sha256"]:
            continue
        urls = [
            f"https://hf-mirror.com/datasets/{item['repo']}/resolve/{item['revision']}/{item['file']}",
            f"https://modelscope.cn/api/v1/datasets/{item['repo']}/repo?"
            + urlencode({"Revision": "master", "FilePath": item["file"]}),
        ]
        for url in urls:
            try:
                with opener.open(url, timeout=60) as response:
                    body = response.read(item["bytes"] + 1)
                if len(body) != item["bytes"] or sha256(body).hexdigest() != item["sha256"]:
                    raise ValueError("Upstream digest mismatch")
                with NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                    tmp.write(body)
                Path(tmp.name).replace(dest)
                break
            except (OSError, ValueError) as exc:
                print(name, str(exc))
        else:
            raise RuntimeError(f"No verified domestic copy of {name}")


def commit0():
    """CAID reads a datasets.save_to_disk directory, not a raw Parquet file."""
    from datasets import Dataset, load_from_disk

    item = LOCK["supplement"]
    root = CACHE / "datasets/commit0_combined"
    file = root / item["file"]
    if not file.exists() or sha256(file.read_bytes()).hexdigest() != item["sha256"]:
        if item["bytes"] != 21633:
            raise ValueError("Expected the pinned small CAID table")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(
            f"https://hf-mirror.com/datasets/{item['repo']}/resolve/{item['revision']}/{item['file']}?download=true",
            timeout=30,
        ) as response:
            data = response.read(item["bytes"] + 1)
        if len(data) != item["bytes"] or sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Commit0 source did not match pin")
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(data)
    dest = root / "caid"
    if not dest.exists():
        Dataset.from_parquet(str(file)).save_to_disk(str(dest))
    print("CAID source tasks:", len(load_from_disk(str(dest))))


def lines(name, rows):
    folder = CACHE / "public" / name
    folder.mkdir(parents=True, exist_ok=True)
    ids = [r["instance_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate ID in {name}")
    (folder / "test.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    )


def inventory():
    import pyarrow.parquet as pq

    counts = {}
    pins = json.loads(
        (ROOT / "artifacts/software-benchmark-v054/images/official-image-pins.json").read_text()
    )
    images = {r["instance_id"]: r for r in pins["images"]}
    cache_receipt = CACHE / "meta/local-image-ids.json"
    local_images = json.loads(cache_receipt.read_text()) if cache_receipt.exists() else {}
    for name, spec in LOCK["datasets"].items():
        path = CACHE / "datasets" / name / spec["file"]
        if sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
            raise ValueError(name)
        data = pq.read_table(path).to_pylist()
        rows = []
        for task in data:
            row = {k: task[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}
            if name == "SWE-bench_Verified":
                image = images[row["instance_id"]]
                assert image["base_commit"] == row["base_commit"]
                row["image_name"] = (
                    image["config_digest"]
                    if local_images.get(row["instance_id"]) == image["config_digest"]
                    else image["image_name"] + "@" + image["manifest_digest"]
                )
            elif name == "SWE-bench_Pro":
                for k in ("interface", "requirements", "repo_language", "docker_image"):
                    row[k] = task[k]
            else:
                row["image_name"] = task["image_name"]
            rows.append(row)
        lines(name, rows)
        counts[name] = dict(tasks=len(rows), repos=len({r["repo"] for r in rows}))
        if name == "SWE-bench_Pro":
            languages = Counter(r["repo_language"] for r in rows)
            counts[name]["languages"] = dict(languages)
            lines("pro-v2-python", [r for r in rows if r["repo_language"] == "python"])
            harbor = CACHE / "src/pro-v2/v2"
            for line in (harbor / "SHA256SUMS").read_text().splitlines():
                digest, file = line.split(None, 1)
                if (
                    file.startswith("tasks/")
                    and sha256((harbor / file).read_bytes()).hexdigest() != digest
                ):
                    raise ValueError(file)
            assert {r["instance_id"] for r in rows} == {
                f.name for f in (harbor / "tasks").iterdir() if f.is_dir()
            }
    cooper = CACHE / "src/cooperbench/dataset"
    pairs = []
    tasks = json.loads((cooper / "subsets/all.json").read_text())["tasks"]
    for task in tasks:
        repo, tid = task["repo"], str(task["task_id"])
        work = cooper / repo / ("task" + tid)
        for a, b in task["pairs"]:
            features = []
            for n in (a, b):
                f = work / f"feature{n}"
                if not (f / "tests.patch").is_file():
                    raise ValueError(str(f))
                features.append(dict(feature=n, description=(f / "feature.md").read_text()))
            pairs.append(dict(instance_id=f"{repo}/{tid}/{a}-{b}", repo=repo, features=features))
    lines("CooperBench", pairs)
    counts["CooperBench"] = dict(
        pairs=len(pairs), tasks=len(tasks), repos=len({t["repo"] for t in tasks})
    )
    # These are scorer-side references only. The official protocol constructs one worker view per role.
    ac = CACHE / "src/asyncodebench"
    release = json.loads((ac / "manifests/release/v0.4/task_index.json").read_text())

    def verify(node):
        if isinstance(node, dict):
            if "path" in node and "sha256" in node:
                p = ac / node["path"]
                if sha256(p.read_bytes()).hexdigest() != node["sha256"]:
                    raise ValueError(p)
            else:
                for value in node.values():
                    verify(value)
        elif isinstance(node, list):
            for value in node:
                verify(value)

    for task in release["tasks"]:
        verify(task["artifacts"])
    counts["AsynCodeBench"] = dict(
        release=release["release_version"],
        tasks=len(release["tasks"]),
        dependencies=sum(t["dependency_point_count"] for t in release["tasks"]),
        protocols=release["protocols"] + release["online_protocols"],
    )
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["sources", "tables", "inventory", "commit0"])
    args = parser.parse_args()
    if args.action == "sources":
        get_sources()
    elif args.action == "tables":
        get_tables()
    elif args.action == "commit0":
        commit0()
    else:
        print(json.dumps(inventory(), indent=2))
