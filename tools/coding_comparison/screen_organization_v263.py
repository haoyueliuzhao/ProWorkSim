"""Identify public predecision evidence and distinguish actual SDK forks from decision-only packets."""

from pathlib import Path
from types import SimpleNamespace
from collections import Counter, defaultdict
import json, sys, hashlib

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from run_dynamic_panel_v248 import Signals
from proworksim import software_evidence_v262 as core, software_osa_decision_v263 as policy
from proworksim.software_osa_events_v264 import Events, Observer, trigger_from_snapshot
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_sdk_resume_v203_3_2 import decode
from proworksim.storage import Store

ROOT = HERE.parents[1]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"
ART = ROOT / "artifacts/osa-decision-v263"
OUT = RUN / "osa-decision-v263"
TYPES = ("failure", "parallel", "dependency", "regression")


def read(p):
    return json.loads(Path(p).read_bytes())


def save(p, x):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n")


def digest(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def bank(task, prefix):
    origin = prefix.relative_to(ROOT / "runs").parts[0]
    prefs = [ROOT / "artifacts" / origin / "protocol-r1/candidate-tasks.json"]
    prefs += sorted((ROOT / "artifacts").glob("software-benchmark-v2*/**/candidate-tasks.json"))
    for path in dict.fromkeys(prefs):
        if not path.is_file():
            continue
        data = read(path)
        for row in data.get("rows", []) if isinstance(data, dict) else []:
            if (
                row.get("instance_id") == task
                and {"public_problem", "requirements", "configuration"} <= row.keys()
            ):
                return dict(row), str(path.relative_to(ROOT))
    raise ValueError("No public task contract: " + task)


def public_checkpoint(path, task, trigger):
    prefix = path.parent
    row, source = bank(task, prefix)
    w = core.World.__new__(core.World)
    w._reads = []
    w._writes = []
    w.bundle_cache = BundleCache()
    w.state = read(path / "world/control/state.json")
    disk = Store(path / "world")
    w.store = SimpleNamespace(load=lambda: w.state, version_path=disk.version_path)
    sw = w._software()
    sw.setdefault("membership_v247", dict(roles={}, paused=[], priority=[], receipts={}, version=0))
    packed = dict(read(path / "state.json")["__dict__"])
    meta = dict(packed["runtime"]["__dict__"])
    team = decode(packed["team_state"])
    count = len(dict(dict(packed["workers"]["__dict__"])["member_001"]["__dict__"])["agent_tools"])
    if count != len(core.Profile(True).wire_tools()):
        raise ValueError(f"Stored SDK has {count} registrations")
    mf = read(path / "manifest.json")
    remaining = 5000000 - mf["prefix_tokens"]
    rt = SimpleNamespace(
        stopped=decode(meta["stopped"]),
        work_ended=decode(meta["work_ended"]),
        opportunities=meta["opportunities"],
        team_budget=SimpleNamespace(
            snapshot=lambda: dict(
                available_tokens=remaining,
                held_tokens=0,
                remaining_attempts=team["limits"]["max_attempts"]
                - sum(bool(r.get("attempt_started")) for r in team["records"].values()),
                remaining_decisions=team["limits"]["max_decisions"] - len(team["records"]),
            )
        ),
    )
    w.restore_evidence()
    ob = Observer(None, "coverage", "O2")
    dest = OUT / "projection" / task
    dest.mkdir(parents=True, exist_ok=True)
    ob.attach(w, rt, row, dest, Signals(), {"problem_statement": row["public_problem"]})
    state = policy.public_state(
        w,
        rt,
        {"coverage": ob.envelope(trigger["type"]), "event_id": trigger["id"], "trigger": trigger},
        "O-DYNAMIC",
    )
    return state, row, source


def suffix_events(ep):
    f = ep / "boundary.json"
    if f.is_file():
        b = read(f)
        return list(
            enumerate(b.get("outcomes", []), b["opportunities"] - len(b.get("outcomes", [])) + 1)
        )
    f = ep / "observations.json"
    if f.is_file():
        return [(r["ordinal"], r["outcome"]) for r in read(f)]
    return []


def exact_sources():
    rows = []
    versions = ("222", "223", "223-1", "224", "224-2", "227", "228", "229")
    seen = set()
    for v in versions:
        root = ROOT / "runs" / ("software-benchmark-v" + v)
        for m in sorted(root.glob("*/*/PREFIX/checkpoint/manifest.json")):
            cp = m.parent
            prefix = cp.parent
            if not (prefix / "result.json").is_file():
                continue
            # Read task identity only from the prefix; suffix scores never enter selection.
            task = read(prefix / "result.json").get("instance_id")
            mf = read(m)
            if not task or mf["identity"] in seen:
                continue
            seen.add(mf["identity"])
            flag = None
            g = Events()
            for step, o in suffix_events(prefix):
                t = g.observe(step, o)
                if t and t["type"] in ("failure", "regression", "integration", "dependency"):
                    flag = t if t["type"] != "integration" else {**t, "type": "regression"}
                if (
                    flag
                    and o.get("worker_id") == flag.get("member")
                    and (o.get("decision") or {}).get("action")
                    in {"run_tests", "run_patch_review_tests"}
                    and step > flag["step"]
                ):
                    res = (o.get("response") or {}).get("result") or {}
                    if (
                        res.get("executed")
                        and res.get("passed")
                        and res.get("source_reference") != flag.get("source")
                    ):
                        flag = None
            ds_path = prefix / "decision-state.json"
            ds = read(ds_path) if ds_path.is_file() else {}
            if not flag:
                leaves = {
                    k: x
                    for k, x in ds.get("graph", {}).get("work", {}).items()
                    if not x["children"] and not x.get("completion")
                }
                if len(leaves) >= 2 and any(not x["authors"] for x in leaves.values()):
                    flag = trigger_from_snapshot(
                        ds,
                        "parallel",
                        dict(
                            reason="Distinct public open work packages, including unstarted work",
                            packages={
                                k: {"owner": x["owner"], "scope": x["scope"]}
                                for k, x in leaves.items()
                            },
                        ),
                    )
            if flag is None and v == "228" and task == "pytest-dev__pytest-7432":
                flags = [
                    (i, e)
                    for i, e in suffix_events(prefix)
                    if (e.get("decision") or {}).get("action") == "run_tests"
                    and (e.get("response") or {}).get("result", {}).get("passed") is True
                ]
                if flags:
                    flag = trigger_from_snapshot(
                        None,
                        "normal",
                        {
                            "reason": "Existing owner has made code progress and executed passing checks",
                            "step": flags[-1][0],
                            "command": flags[-1][1]["response"]["command_id"],
                        },
                    )
            rows.append(
                dict(
                    task=task,
                    version=v,
                    path=str(cp.relative_to(ROOT)),
                    identity=mf["identity"],
                    prefix_tokens=mf["prefix_tokens"],
                    source="exact_checkpoint",
                    trigger=flag,
                )
            )
    return rows


def packet_sources():
    rows = []
    sources = (
        "osa-closeout25-v1",
        "osa-coverage-v1",
        "osa-coverage-fail12-v1",
        "osa-yield-v250",
        "osa-contract-v252",
        "osa-evidence-v254",
        "osa-structural-preedit-v260-1",
        "osa-workflow-v261",
    )
    for name in sources:
        for ep in sorted((RUN / name).glob("*/*/episode")):
            if not (ep / "decisions").is_dir():
                continue
            files = {int(p.parent.name): p for p in (ep / "decisions").glob("*/state.json")}
            if not files:
                continue
            events = Events()
            last = {}
            timeline = dict(suffix_events(ep))
            for step in sorted(set(files) | set(timeline)):
                if step in timeline:
                    out = timeline[step]
                    t = events.observe(step, out)
                    if t:
                        last[t["type"]] = t
                if step not in files:
                    continue
                p = files[step]
                s = read(p)
                pg = s["project_graph"]
                inc = pg.get("incident") or {}
                flag = next(
                    (
                        t
                        for k, t in last.items()
                        if k in ("dependency", "regression", "integration") and t["step"] == step
                    ),
                    None,
                )
                if flag is None:
                    for typ in ("dependency", "regression", "integration"):
                        t = last.get(typ)
                        if not t or (typ != "dependency" and step - t["step"] > 2):
                            continue
                        if typ == "dependency":
                            work = s["organization_graph"]["work"]
                            pkg = work.get(t.get("task"), {})
                            if pkg.get("owner") == t["member"] and any(
                                g.get("task_id") in pkg["dependencies"]
                                and not work[g["task_id"]]["completed"]
                                for g in t.get("gaps", [])
                            ):
                                flag = t
                                break
                        elif any(
                            ch.get("target_source") == t.get("source")
                            for item in s["obligation_graph"].values()
                            for ch in item.get("behavior_checks", [])
                        ):
                            flag = t
                            break
                if (
                    flag is None
                    and inc.get("target_kind") not in ("mixed_targets", None)
                    and len(
                        {
                            (r.get("object_id"), r.get("version_id"))
                            for r in inc.get("tested_versions", [])
                        }
                    )
                    >= 2
                    and len(set(inc.get("receipts", []))) >= 2
                ):
                    flag = trigger_from_snapshot(
                        s,
                        "failure",
                        dict(
                            reason="Repeated named target failure on distinct versions",
                            target=inc.get("target"),
                            receipts=inc.get("receipts"),
                            versions=inc.get("tested_versions"),
                            step=step,
                        ),
                    )
                if flag is None:
                    continue
                ob = pg.get("coverage") or {}
                task = ep.parent.name if "__" in ep.parent.name else ep.parent.parent.name
                if not ob.get("issue") or "__" not in task:
                    continue
                rows.append(
                    dict(
                        task=task,
                        path=str(p.relative_to(ROOT)),
                        identity=digest(s),
                        prefix_tokens=5000000 - s["resources"]["available_tokens"],
                        source="decision_packet",
                        trigger=flag,
                    )
                )
    return rows


def freeze():
    path = ART / "screen.json"
    if path.exists():
        raise ValueError("Already frozen")
    exact = exact_sources()
    packets = packet_sources()
    rows = exact + packets
    # Require a full useful worker/verification/closing opportunity. The allowance is 3 native max calls.
    from proworksim.software_graph_execution_v230 import CALL_BOUND

    selected = []
    used = set()
    reasons = {}
    for k, limit in [(t, 2) for t in TYPES] + [("normal", 1)]:
        pool = [
            r
            for r in rows
            if (r["trigger"] or {}).get("type") == k
            and r["task"] not in used
            and 5000000 - r["prefix_tokens"] >= 3 * CALL_BOUND
        ]
        pool.sort(
            key=lambda r: (
                r["source"] != "exact_checkpoint",
                r["task"],
                r.get("version", ""),
                str(r["path"]),
            )
        )
        n = 0
        for row in pool:
            if row["task"] in used:
                continue
            try:
                if row["source"] == "exact_checkpoint":
                    st, task, bankpath = public_checkpoint(
                        ROOT / row["path"], row["task"], row["trigger"]
                    )
                    row = {**row, "task_row": task, "public_task_manifest": bankpath}
                else:
                    st = read(ROOT / row["path"])
                    st["project_graph"]["trigger"] = row["trigger"]
                if not st["candidates"] and k != "normal":
                    continue
                dest = OUT / "states" / row["task"] / "state.json"
                save(dest, st)
                selected.append(
                    {
                        **row,
                        "packet": str(dest.relative_to(ROOT)),
                        "packet_digest": digest(st),
                        "candidate_count": len(st["candidates"]),
                        "dimensions": sorted(
                            {
                                op["dimension"]
                                for c in st["candidates"].values()
                                for op in c["operations"]
                            }
                        ),
                    }
                )
                used.add(row["task"])
                n += 1
            except (KeyError, ValueError, TypeError, FileNotFoundError) as error:
                reasons[row["path"]] = str(error)[:250]
            if n == limit:
                break
    save(
        path,
        dict(
            selection="Public prefix only; exact SDK checkpoint first, lexicographic task and source, distinct tasks. Two per stratum plus normal control. An observed integration conflict or named regression occupies the regression stratum. No symptom manufactured. Three remaining maximum worker calls required as conservative capacity estimate.",
            target={k: 2 for k in TYPES},
            min_remaining_tokens=3 * CALL_BOUND,
            distinct_exact_checkpoints=len(exact),
            eligible_decision_observations=len(packets),
            selected=selected,
            counts=Counter(r["trigger"]["type"] for r in selected),
            screened_exact=exact,
            excluded_projection=reasons,
        ),
    )
    print([(r["task"], r["trigger"]["type"], r["source"]) for r in selected], reasons, flush=True)


if __name__ == "__main__":
    freeze()
