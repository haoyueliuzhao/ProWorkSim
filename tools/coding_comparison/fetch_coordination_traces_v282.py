"""Fetch only prespecified, outcome-free traces from the pinned CooperBench domestic mirror."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import ART, GEN, identity, read, save

REV = "7348f4baa12d53c2c2d537943e7846ff8587e411"
BASE = "https://hf-mirror.com/datasets/CooperBench/team-coop/resolve/" + REV + "/"
OUT = ART / "v282"
RAW = GEN / "v282-traces"
FILES = ("agent1_traj.json", "agent2_traj.json", "conversation.json")
SPLITS = {
    "discovery": [
        "dottxt_ai_outlines_task",
        "dspy_task",
        "huggingface_datasets_task",
        "pallets_click_task",
    ],
    "revision": ["go_chi_task", "pallets_jinja_task", "react_hook_form_task"],
    "holdout": [
        "llama_index_task",
        "openai_tiktoken_task",
        "pillow_task",
        "samuelcolvin_dirty_equals_task",
        "typst_task",
    ],
}


def freeze():
    p = OUT / "source-plan.json"
    if p.exists():
        return read(p)
    cache = RAW / "file-index.json"
    if not cache.is_file():
        index_url = "https://hf-mirror.com/api/datasets/CooperBench/team-coop/revision/" + REV
        index = subprocess.run(
            [
                "curl",
                "--noproxy",
                "*",
                "--max-time",
                "30",
                "--max-filesize",
                "3000000",
                "-fsS",
                index_url,
            ],
            capture_output=True,
            check=True,
            timeout=35,
        )
        save(cache, json.loads(index.stdout))
    raw = read(cache)
    if raw["sha"] != REV:
        raise ValueError("Unexpected source revision")
    groups = {}
    for v in raw["siblings"]:
        path = v["rfilename"]
        if not (path.startswith("cmp-full-team/coop/") and path.endswith("/agent1_traj.json")):
            continue
        repo, task, pair = path.split("/")[2:5]
        groups.setdefault((repo, task), []).append(pair)
    selected = []
    for split, repos in SPLITS.items():
        for repo in repos:
            for (r, task), pairs in sorted(groups.items()):
                if r != repo:
                    continue
                pair = min(
                    pairs, key=lambda x: identity(["v282 public pair selection", repo, task, x])
                )
                selected.append(
                    dict(
                        split=split,
                        repo=repo,
                        task=task,
                        pair=pair,
                        path=f"cmp-full-team/coop/{repo}/{task}/{pair}",
                    )
                )
    plan = dict(
        revision=REV,
        source="https://huggingface.co/datasets/CooperBench/team-coop",
        mirror=BASE,
        files=FILES,
        rows=selected,
        window_targets=dict(discovery=60, revision=40, holdout=50),
        prior="No v277/v279 repository. One feature pair per original task. Fixed author-published two-agent framework and model, independent of ProWorkSim. No final status, patch, evaluation, model score or test outcome used to select traces.",
        traffic="Mirror only, no environment proxies, no archives. At most one MiB per small file, at most 3 files per selected task. A truncated or missing source is not a negative.",
    )
    save(p, plan)
    return plan


def fetch(job):
    row, name = job
    path = row["path"] + "/" + name
    f = RAW / path
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not f.exists():
            url = BASE.replace("/resolve/", "/raw/") + path
            proc = subprocess.run(
                [
                    "curl",
                    "--noproxy",
                    "*",
                    "--max-time",
                    "22",
                    "--max-filesize",
                    "1048576",
                    "-fsS",
                    url,
                ],
                capture_output=True,
                timeout=25,
            )
            if proc.returncode:
                raise OSError(proc.stderr.decode(errors="replace")[:155])
            body = proc.stdout
            if len(body) > 1_048_576:
                raise ValueError("Above small-file limit")
            json.loads(body)
            tmp = f.with_suffix(".partial")
            tmp.write_bytes(body)
            tmp.replace(f)
        body = f.read_bytes()
        return dict(
            path=path, route="pinned domestic raw", bytes=len(body), sha256=sha256(body).hexdigest()
        )
    except (OSError, ValueError) as e:
        return dict(path=path, error=str(e)[:150])


if __name__ == "__main__":
    p = freeze()
    if sys.argv[1:] == ["fetch"]:
        with ThreadPoolExecutor(4) as pool:
            sources = list(pool.map(fetch, [(r, n) for r in p["rows"] for n in FILES]))
        save(
            OUT / "download.json",
            dict(
                revision=REV, sources=sources, total_bytes=sum(r.get("bytes", 0) for r in sources)
            ),
        )
