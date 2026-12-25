"""Inventory only. No hidden data, model input, environment or scoring invocation."""

from pathlib import Path
import json
import hashlib

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT.parent / "ProWorkSim"
FILE = DATA / "runs/benchmark-intake-20261130/public/FeatureBench/test.jsonl"


def inventory():
    panels = {}
    for root in (DATA, ROOT):
        for tag in ("osa-*v29*/protocol.json", "osa-*v3*/protocol.json", "local-v*/panel.json"):
            for p in (root / "artifacts").glob(tag):
                b = p.read_bytes()
                panels[hashlib.sha256(b).hexdigest()] = b
    candidates = {}
    used = set()
    prior = b"\n".join(panels.values())
    for row in map(json.loads, FILE.read_bytes().splitlines()):
        if row["instance_id"].encode() in prior or row["base_commit"].encode() in prior:
            used.add(row["repo"])
        else:
            candidates.setdefault(row["repo"], []).append(row["instance_id"])
    novel = {k: sorted(v) for k, v in sorted(candidates.items()) if k not in used}
    verified = {
        json.loads(
            (DATA / f"runs/software-benchmark-v064/full-verified-r1/configs/{n}.json").read_bytes()
        )["public_task"]["instance_id"]
        .rsplit("-", 1)[0]
        .replace("__", "/")
        for n in range(0, 6000, 12)
    }
    return dict(
        outside_verified={k: len(v) for k, v in novel.items() if k not in verified},
        status="inventory only; check images, prior prefixes, task eligibility and official scoring before confirmation",
        public_file_sha256=hashlib.sha256(FILE.read_bytes()).hexdigest(),
        prior_manifests=len(panels),
        excluded_repositories=sorted(used),
        unused_by_manifest=novel,
    )


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
