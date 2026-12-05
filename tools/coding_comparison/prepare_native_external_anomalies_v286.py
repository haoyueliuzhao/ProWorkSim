"""Prepare disjoint external coordination windows and a prospective native evidence collector."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_coordination_traces_v282 as download
import discover_organization_windows_v282 as corpus
import study_response_retrieval_v284 as study
from organization_learning_v280 import ROOT, read, save, rel, digest, identity
from proworksim.software_fixed_organization_clone_v131 import clone_function

OUT = ROOT / "artifacts/osa-anomaly-preparation-v286"
RAW = study.RUN / "v286-external"
TARGETS = {"discovery": (10, 10, 10), "revision": (7, 7, 6), "holdout": (9, 8, 8)}
SALT = "v286-independent-features-r1"


def freeze():
    f = OUT / "source-plan.json"
    if f.exists():
        return read(f)
    index = Path("/tmp/proworksim-v282-mirror-info.json")
    if not index.exists():
        index = download.RAW / "file-index.json"
    idx = read(index)
    if idx["sha"] != download.REV:
        raise ValueError("Incorrect source revision")
    prior = read(download.OUT / "source-plan.json")["rows"]
    exclude = {r["path"] for r in prior}
    groups = defaultdict(list)
    for item in idx["siblings"]:
        parts = item["rfilename"].split("/")
        if (
            len(parts) == 6
            and parts[:2] == ["cmp-full-team", "coop"]
            and parts[-1] == "agent1_traj.json"
        ):
            path = "/".join(parts[:-1])
            if path not in exclude:
                groups[tuple(parts[2:4])].append(path)
    rows = []
    for group, repos in download.SPLITS.items():
        for repo in repos:
            options = [k for k in groups if k[0] == repo]
            if not options:
                continue
            for _, task in sorted(options, key=lambda k: identity([SALT, k]))[:2]:
                path = min(groups[repo, task], key=lambda k: identity([SALT, k]))
                rows.append(
                    dict(repo=repo, task=task, split=group, path=path, pair=path.split("/")[-1])
                )
    p = dict(
        revision=download.REV,
        rows=rows,
        external=75,
        native=75,
        external_targets=TARGETS,
        previous_trajectory_overlap=0,
        exposure="Different original feature pairs, prior task and repository exposure retained. Only external discovery; cannot supply private graph or authorize native intervention.",
        native_source="New task trajectories generated after v283.1 only. Separate ordinary, key-event and organization-transition windows. Never replace unavailable prospective trajectories with archived or synthetic data.",
        scoring="For each candidate record the source, work obligation, organization at the time, alternative normal interpretation, counterexample and whether a separate OSA finds an actionable change. Denominators: confirmed types, confirmed incidents, normal windows, proposed novel types and cross-repository repetitions. An empty denominator is undefined.",
    )
    save(f, p)
    return p


def run():
    p = freeze()
    fetch = clone_function(download.fetch, {**vars(download), "RAW": RAW})
    prior = OUT / "download.json"
    previous = {r["path"]:r for r in read(prior)["sources"]} if prior.exists() else {}
    previously_missing = {k for k,r in previous.items() if r.get("error")}
    if previously_missing and not (OUT / "mirror-first.json").exists():
        save(OUT / "mirror-first.json", read(prior))
    official = clone_function(download.fetch, {**vars(download), "RAW": RAW, "BASE": download.BASE.replace("hf-mirror.com", "huggingface.co")})
    def acquire(job):
        path = job[0]["path"]+"/"+job[1]
        if path in previous and previous[path].get("sha256") and (RAW/path).is_file() and digest(RAW/path)==previous[path]["sha256"]:
            return previous[path]
        if previous.get(path,{}).get("route","").startswith("direct pinned publisher"):
            return fetch(job)
        if path in previously_missing:
            ans = official(job)
            ans["route"]="direct pinned publisher small-file fallback after documented domestic failure"
            return ans
        return fetch(job)
    with ThreadPoolExecutor(4) as pool:
        receipt = list(pool.map(acquire, [(r, n) for r in p["rows"] for n in download.FILES]))
    save(
        OUT / "download.json",
        dict(
            revision=download.REV,
            sources=receipt,
            total_bytes=sum(x.get("bytes", 0) for x in receipt),
        ),
    )
    missing = {v["path"] for v in receipt if not v.get("sha256")}
    eligible = [r for r in p["rows"] if all(r["path"]+"/"+n not in missing for n in download.FILES)]
    eligible_path=OUT/"available-source-plan.json"
    available=dict(p,rows=eligible,unavailable=sorted(missing),source_plan=digest(OUT/"source-plan.json"))
    save(eligible_path,available)
    def source_read(path):
        return available if path==OUT/"source-plan.json" else read(path)
    scope = {**vars(corpus), "OUT": OUT, "RAW": RAW, "TARGETS": TARGETS, "SALT": SALT, "read":source_read}
    panel = clone_function(corpus.windows, scope)()
    panel["available_source_plan"]=digest(eligible_path)
    save(OUT/"panel.json",panel)
    clone_function(corpus.procedural, scope)()
    save(
        OUT / "preparation.json",
        dict(
            external_windows=sum(len(v) for v in panel["windows"].values()),
            external_tasks=len({v["task"] for rows in panel["windows"].values() for v in rows}),
            external_repositories=len(
                {v["repo"] for rows in panel["windows"].values() for v in rows}
            ),
            native_new_task_windows=0,
            active_osa_changes=0,
            confirmed_novel_types=None,
            detectors="External sequences are discovery hypotheses; aggregate native efficacy/coverage unavailable until prospective native data and independent labels arrive.",
        ),
    )


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
