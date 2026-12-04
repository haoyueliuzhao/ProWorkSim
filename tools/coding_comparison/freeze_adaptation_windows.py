"""Recover all 47 historical tasks from original native actions, including the v244 paired archives."""

from collections import Counter, defaultdict
import itertools
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import (
    ART,
    CORPUS,
    GEN,
    ROOT,
    digest,
    freeze,
    identity,
    read,
    rel,
    repo,
    save,
)
from proworksim.software_public_actions import public_action as action  # noqa: F401 -- current archive consumers

HIST = ART / "history"
RUNDIR = GEN / "windows"
PARTS = ("discovery", "revision", "holdout")
SIZE = (100, 50, 50)
VERBS = {"run_tests", "run_patch_review_tests"}
FIELDS = (
    "task_id",
    "package",
    "patch_id",
    "object_id",
    "version_id",
    "report_id",
    "recipient",
    "producer",
    "owner",
    "decision",
    "new_owner",
    "upstream",
    "downstream",
)


def inventory():
    records = read(CORPUS)["runs"]
    legacy = {}
    for f in (ROOT / "runs/software-benchmark-v244/midtask15-r1").glob("*/*/result.json"):
        r = read(f)
        if r.get("status") == "closed" and f.parent.name in {"OSA", "KEEP"}:
            legacy[r["instance_id"], f.parent.name] = f.parent
    out = {}
    for key, r in records.items():
        ep = ROOT / r["episode"] if r.get("episode") else legacy[r["task"], r["arm"]]
        result = read(ep / "result.json")
        if result["instance_id"] != r["task"] or result["status"] != "closed":
            raise ValueError("Archive identity mismatch")
        out[key] = dict(
            task=r["task"],
            episode=rel(ep),
            repository=repo(r["task"]),
            arm=r["arm"],
            batch=r["batch"],
            outcome_source=r["source"],
            outcome=dict(
                code=r["code"],
                delivery=r["delivery"],
                tokens=r["tokens"],
                nanoyuan=r.get("actual_generation_nanoyuan"),
                wall_seconds=r.get("wall_seconds"),
            ),
            boundary_sha256=digest(ep / "boundary.json"),
        )
    return out


def split_repositories(tasks):
    sizes = Counter(repo(t) for t in tasks)
    repos = sorted(sizes)
    options = []
    for hold in itertools.combinations(repos, 3):
        h = sum(sizes[x] for x in hold)
        if h < 12:
            continue
        for rev in itertools.combinations([x for x in repos if x not in hold], 3):
            n = sum(sizes[x] for x in rev)
            options.append(
                (
                    abs(h - 14) + abs(n - 12),
                    identity(["v277-repository-partition", hold, rev]),
                    hold,
                    rev,
                )
            )
    _, _, hold, rev = min(options)
    return {k: ("holdout" if k in hold else "revision" if k in rev else "discovery") for k in repos}


def slim(value):
    return value if isinstance(value, (bool, int)) else str(value)[:150]


def legacy_action(o, index):
    """Original v277 projection, retained solely to reproduce the sealed historical packets."""
    d = o.get("decision") or {}
    args = d.get("arguments") or {}
    resp = o.get("response") or {}
    v = resp.get("result") or {}
    if not isinstance(v, dict):
        v = {}
    name = d.get("action") or "no_tool"
    ok = resp.get("ok")
    err = resp.get("error") or {}
    j = v.get("versioned_test") or {}
    source = j.get("source_reference") or v.get("source_reference") or v.get("identity") or {}
    refs = {
        k: slim(args.get(k, v.get(k))) for k in FIELDS if args.get(k, v.get(k)) not in (None, "")
    }
    path = args.get("path") or args.get("source_path")
    if isinstance(path, str):
        refs["path"] = path[:220]
    if name in VERBS:
        sel = args.get("selection") or {}
        refs["selection"] = sel
        refs["executed"] = bool(v.get("executed"))
        if v.get("executed"):
            refs["test_status"] = v.get("validation_status") or (
                "passed" if v.get("passed") else "failed"
            )
            if type(v.get("passed")) is bool:
                refs["test_passed"] = v["passed"]
    if isinstance(source, dict) and source.get("object_id") and source.get("version_id"):
        refs["version"] = source["object_id"] + "/" + source["version_id"]
    if j.get("tree_hash"):
        refs["tree"] = j["tree_hash"]
    work = v.get("work") or {}
    if not isinstance(work, dict):
        work = {}
    if v.get("ready") is False:
        refs["not_ready"] = True
        refs["gaps"] = [x.get("kind") for x in v.get("gaps", [])[:6] if isinstance(x, dict)]
    return dict(
        id="e" + str(index),
        step=index,
        actor=o.get("worker_id", "unknown"),
        tool=name,
        status="ok" if ok is True else "refused" if ok is False else "unknown",
        **(
            {"error": str(err.get("code") or err.get("type") or "unspecified")[:90]}
            if ok is False and isinstance(err, dict)
            else {}
        ),
        **refs,
    )


def options(state):
    result = {}
    for k, c in (state.get("candidates") or {}).items():
        ops = tuple(sorted({o["operation"] for o in c.get("operations", []) if o.get("operation")}))
        result[k] = list(ops) or ["KEEP"]
    return result


def snapshot(e, step, index):
    p = e / "decisions" / f"{step:04d}" / "state.json"
    if not p.is_file():
        return None
    s = read(p)
    org = s["organization_graph"]
    return dict(
        source=rel(p),
        digest=digest(p),
        at=index,
        organization_version=org.get("version"),
        roles=org.get("members", {}),
        work={
            k: {n: v.get(n) for n in ("owner", "reviewer", "dependencies", "completed", "scope")}
            for k, v in org.get("work", {}).items()
        },
        alternatives=options(s),
        available_tokens=s.get("resources", {}).get("available_tokens"),
    )


def build():
    cfg = freeze()
    index_file = HIST / "index.json"
    if index_file.exists():
        return read(index_file)
    runs = inventory()
    tasks = sorted({r["task"] for r in runs.values()})
    if len(tasks) != 47:
        raise ValueError("Expected complete historical task pool")
    repos = split_repositories(tasks)
    by = defaultdict(list)
    dynamic = defaultdict(list)
    corpus_records = {}
    for key, r in runs.items():
        ep = ROOT / r["episode"]
        b = read(ep / "boundary.json")
        start = read(ep / "result.json").get("initial_ordinal", 0) or 0
        events = [legacy_action(o, i + 1) for i, o in enumerate(b["outcomes"])]
        decs = {}
        for i in range(1, len(events) + 1):
            s = snapshot(ep, i + start, i)
            if s:
                decs[i] = s
                dynamic[r["task"]].append(dict(run=key, **s))
        timeline = RUNDIR / "timelines" / (key + ".json")
        save(
            timeline,
            dict(
                episode=r["episode"],
                task=r["task"],
                raw_boundary=r["boundary_sha256"],
                events=events,
                decisions=decs,
            ),
        )
        corpus_records[key] = dict(
            **r, actions=len(events), native_states=len(decs), timeline=rel(timeline)
        )
        for i in range(0, len(events) - 3, 8):
            hi = min(i + 8, len(events))
            wid = identity(["v277-window", key, i, hi])[:18]
            s = decs.get(hi)
            before = max((k for k in decs if k <= hi), default=None)
            last = decs.get(before, {})
            # A stale menu is not evidence that an alternative is still executable.
            context = dict(
                graph_at_step=before,
                graph_version=last.get("organization_version"),
                work=last.get("work", {}),
                exact_legal_alternatives=(s or {}).get("alternatives", {}),
            )
            by[r["task"]].append((wid, key, i, hi, context))
    chosen = []
    packets = {}
    for part, quota in zip(PARTS, SIZE):
        eligible = sorted(
            (t for t in tasks if repos[repo(t)] == part), key=lambda t: identity(["v277-order", t])
        )
        pools = {
            t: sorted(by[t], key=lambda row: identity(["v277-window-order", row[0]]))
            for t in eligible
        }
        taken = 0
        for i in range(max(map(len, pools.values()))):
            for t in eligible:
                if len(pools[t]) <= i:
                    continue
                wid, key, lo, hi, ctx = pools[t][i]
                r = corpus_records[key]
                events = read(ROOT / r["timeline"])["events"][lo:hi]
                packet = dict(id=wid, events=events, last_known_organization=ctx)
                packets[wid] = packet
                chosen.append(
                    dict(
                        id=wid,
                        task=t,
                        repository=repo(t),
                        split=part,
                        run=key,
                        first=lo + 1,
                        last=hi,
                        packet_sha256=identity(packet),
                    )
                )
                taken += 1
                if taken == quota:
                    break
            if taken == quota:
                break
        if taken != quota:
            raise ValueError("Insufficient disjoint archive segments")
    save(RUNDIR / "packets.json", packets)
    save(RUNDIR / "dynamic.json", dict(dynamic))
    save(HIST / "archives.json", corpus_records)
    out = dict(
        protocol=cfg["version"],
        repositories=repos,
        population=len(tasks),
        runs=len(runs),
        actions=sum(v["actions"] for v in corpus_records.values()),
        windows=chosen,
        packets=rel(RUNDIR / "packets.json"),
        packets_sha256=digest(RUNDIR / "packets.json"),
        allocation=dict(Counter(r["split"] for r in chosen)),
        raw_source="Every observation is from the original boundary.json/outcomes at its 1-based step. Private text and terminal grading are absent from reviewer packets. Missing legal menus are unknown.",
    )
    save(index_file, out)
    return out


if __name__ == "__main__":
    build()
