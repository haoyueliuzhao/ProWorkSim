"""Offline only. Use upstream AsynCodeBench code on its own probe format."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

SOURCE = "05c33d069843c9c6c0c00c33b955b1344ead43339e76cd7447deb10e06befa5a"


def measure(repository, manifest, checkpoints):
    if not manifest or not manifest.get("dependency_points"):
        return dict(status="no_predeclared_probes", ADPR=None, DRS=None, CAIL=None)
    ids = [p["dependency_id"] for p in manifest["dependency_points"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate dependency")
    if (
        not checkpoints
        or checkpoints[-1].get("checkpoint_type") != "final_integrated"
        or checkpoints[-1].get("workspace_kind") != "integrated_workspace"
    ):
        raise ValueError("missing final integrated probe checkpoint")
    if any(b["logical_step"] < a["logical_step"] for a, b in zip(checkpoints, checkpoints[1:])):
        raise ValueError("unordered checkpoints")
    for cp in checkpoints:
        seen = set()
        for entry in cp["dependency_results"]:
            key = entry["dependency_id"]
            if key not in ids or key in seen:
                raise ValueError("unexpected dependency")
            seen.add(key)
            if any(type(group.get("passed")) is not bool for group in entry["groups"].values()):
                raise ValueError("probe status must be boolean")
        if cp is checkpoints[-1] and (
            seen != set(ids)
            or any("integrated" not in r["groups"] for r in cp["dependency_results"])
        ):
            raise ValueError("incomplete final probes")
    path = repository / "scripts/analyze_strict_dependency_checkpoints.py"
    if sha256(path.read_bytes()).hexdigest() != SOURCE:
        raise ValueError("unreviewed upstream version")
    return runpy.run_path(str(path))["compute_strict_metrics"](manifest, checkpoints)


def paper_drs(manifest, checkpoints, *, single=False):
    """Paper §3.3. Ordered retained integrated states, not raw runner step numbers."""
    if single or not manifest or not manifest.get("dependency_points"):
        return None
    states = [x for x in checkpoints if x["workspace_kind"] == "integrated_workspace"]
    if not states or states[-1]["checkpoint_type"] != "final_integrated":
        raise ValueError("incomplete trajectory")
    ids = [p["dependency_id"] for p in manifest["dependency_points"]]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate dependency")
    first = {}
    for i, cp in enumerate(states, 1):
        values = {
            r["dependency_id"]: r["groups"]["integrated"]["passed"]
            for r in cp["dependency_results"]
        }
        if (
            set(values) != set(ids)
            or len(values) != len(cp["dependency_results"])
            or any(type(x) is not bool for x in values.values())
        ):
            raise ValueError("unobserved state cannot be counted as a failed probe")
        for k, ok in values.items():
            if ok:
                first.setdefault(k, i)
    limit = len(states) + 1
    return dict(
        T=len(states),
        normalized={k: first.get(k, limit) / limit for k in ids},
        never_passed=len(ids) - len(first),
    )


if __name__ == "__main__":
    repo = Path(sys.argv[1])
    base = repo / "manifests/release/v0.4/baselines/qwen35-9b-wcwidth-single-v01"
    result = measure(
        repo,
        json.loads((base / "metrics_snapshot.json").read_bytes()),
        [
            json.loads(s)
            for s in (base / "dependency_probe_checkpoints.jsonl").read_text().splitlines()
        ],
    )
    assert result == json.loads((base / "strict_dependency_metrics.json").read_bytes())
    print(
        json.dumps(
            dict(
                official_example="wcwidth",
                matches=True,
                script_sha256=SOURCE,
                final=result["final_integrated_ADPR"],
                drs=result["strict_DRS"],
                cail=result["strict_CAIL"],
                verified_without_manifests=measure(repo, None, []),
            ),
            indent=2,
        )
    )
