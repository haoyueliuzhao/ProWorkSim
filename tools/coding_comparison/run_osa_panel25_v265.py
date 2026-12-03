"""Fresh latest-O2 runs on the frozen Verified-25 panel, with independent generation and scoring queues."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from run_offline_scorer_v096 import launch_spec
from run_osa_coverage_pair import db
from run_verified25_osa import SharedMeter
from verified25_provider import ROOT, RUN
from proworksim.software_benchmark_candidates_v054 import checked, read_episode_candidates
from proworksim.software_benchmark_deepseek_contract_v105 import (
    normalize_usage,
    MISS_NANOYUAN,
    OUTPUT_NANOYUAN,
)
from proworksim.software_benchmark_snapshot_recovery_v061 import export_utf8_patch

VERSION = "osa-full25-v265"
METHOD = "O2"
ART = ROOT / "artifacts" / VERSION
GEN = RUN / "generation" / VERSION
PLAN = ART / "protocol.json"
BASE = ROOT / "artifacts/coding-baselines-25-20261130"
HIST = BASE / "osa-closeout25-final-audit.json"
TEAM = 5_000_000
CASH = 200_000_000_000
MAX_OUTPUT = 32768
GENERATION = 25
STARTUPS = 8
GRADERS = 4


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temp.replace(path)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def freeze():
    if PLAN.exists():
        raise ValueError("Already frozen")
    panel = read(BASE / "panel.json")
    rows = read(BASE / "osa-retest.json")["rows"]
    ids = [r["instance_id"] for r in rows]
    assert len(set(ids)) == len(rows) == 25 and len({r["repo"] for r in rows}) == 12
    assert (
        ids
        == [r["instance_id"] for r in panel["rows"]]
        == read(BASE / "closeout25-authority.json")["tasks"]
    )
    assert set(ids) == {r["instance"] for r in read(HIST)["rows"]}
    for i, (row, p) in enumerate(zip(rows, panel["rows"], strict=True)):
        cfg = read(checked(row["configuration"]))
        assert row["index"] == i and cfg["public_task"]["instance_id"] == row["instance_id"]
        assert cfg["public_task"]["base_commit"] == p["base_commit"] == row["base_commit"]
        assert (
            p["image_name"] == row["image_name"] == cfg["scorer_request_base"]["image"]["image_id"]
        )
        assert cfg["public_test_entry"]["admitted"] and not cfg["hidden_material_in_actor_payload"]
        assert all(
            q["exact_public_quote"] in cfg["public_task"]["problem_statement"]
            for q in row["requirements"]
        )
    (latest,) = (ROOT / "runs/benchmark-intake-20261130/datasets/SWE-bench_Verified").rglob(
        "*.parquet"
    )
    assets = [
        BASE / "panel.json",
        BASE / "osa-retest.json",
        HIST,
        latest,
        ROOT / "artifacts/software-benchmark-v054/source/test-00000-of-00001.parquet",
        ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json",
        RUN / "astropy-parameter.json",
        ROOT / "artifacts/osa-coverage-v1/pylint-memory-rescore.json",
    ]
    files = [
        Path(__file__),
        HERE / "score_verified25.py",
        HERE / "verified25_grader_fixtures.py",
        ROOT / "tools/run_managed_coding.py",
        ROOT / "tools/run_dynamic_panel_v248.py",
        *[
            ROOT / "src/proworksim" / f
            for f in (
                "software_evidence_v262.py",
                "software_osa_decision_v263.py",
                "software_osa_decision_v264.py",
                "software_osa_events_v264.py",
                "software_public_test_history.py",
                "software_organization_patch_v262.py",
                "software_benchmark_candidates_v054.py",
                "software_benchmark_snapshot_recovery_v061.py",
            )
        ],
    ]
    with db() as conn:
        assert not conn.execute(
            "select 1 from calls where method=?", (VERSION + "/" + METHOD,)
        ).fetchone()
        committed = conn.execute("select coalesce(sum(amount),0) from calls").fetchone()[0]
    save(
        PLAN,
        dict(
            version=VERSION,
            rows=rows,
            model="deepseek-flash",
            thinking="disabled",
            mode="O2",
            team_tokens=TEAM,
            team_start=2,
            context="T1",
            provider_seed_sent=False,
            budget_nanoyuan=CASH,
            opening_committed_nanoyuan=committed,
            total_cap_nanoyuan=committed + CASH,
            generation_limit=GENERATION,
            simultaneous_environment_starts=STARTUPS,
            official_scoring_limit=GRADERS,
            reference_release="34f3336",
            assets={str(f.relative_to(ROOT)): digest(f) for f in assets},
            code={str(f.relative_to(ROOT)): digest(f) for f in files},
            allocation="Independent fresh task from the original public repository and issue once per ID, original order. Same 25 tasks; each PWS member and OSA uses the shared 5M I+O budget. All API roles, retries, cached input and condensers charged to this one 200 CNY envelope.",
            concurrency="At most 25 episodes, eight concurrent bootstraps until their first provider request and four offline graders. Check actual host CPU/memory and project-volume space for additional starts. Reserve each in-flight physical request transactionally at worst applicable input/output prices; wait for temporary reservations to settle before a genuine cash stop.",
            grading="Same pinned images, current Verified target lists, Requests/Pylint fixtures and Astropy parameter alias as the previous full-25 scorer. Both endpoints locked before scoring. Missing legal submission is false. Reuse a known grade only for identical per-task bytes and tree. A technical exception stays separate; only the locked candidate is retried, with a fresh run ID.",
        ),
    )
    (GEN / "scratch").mkdir(parents=True, mode=0o700, exist_ok=True)
    print(
        f"Frozen {len(rows)} tasks, 12 repositories, {GENERATION}/{STARTUPS}/{GRADERS} lanes, CNY 200",
        flush=True,
    )


class Meter(SharedMeter):
    def __init__(self, row, plan, folder):
        super().__init__(
            row["instance_id"],
            row["index"],
            version=VERSION,
            method=METHOD,
            cap_nanoyuan=plan["total_cap_nanoyuan"],
        )
        self.folder = folder
        self.ready = False

    def reserve(self, slot, rid, upper):
        self.admit(slot, TEAM)
        out_bound = min(upper, MAX_OUTPUT)
        upper_cash = out_bound * OUTPUT_NANOYUAN + (upper - out_bound) * MISS_NANOYUAN
        while True:
            with db() as conn:
                conn.execute("BEGIN IMMEDIATE")
                used = conn.execute(
                    "select coalesce(sum(tokens),0) from calls where method=? and task=?",
                    (self.label, self.iid),
                ).fetchone()[0]
                if used + upper > TEAM:
                    raise RuntimeError(
                        "Physical request exceeds the remaining 5M team token budget"
                    )
                spend, held = conn.execute(
                    "select coalesce(sum(amount),0),coalesce(sum(case when status='pending' then amount else 0 end),0) from calls where method=?",
                    (self.label,),
                ).fetchone()
                global_spend = conn.execute("select coalesce(sum(amount),0) from calls").fetchone()[
                    0
                ]
                if spend + upper_cash <= CASH and global_spend + upper_cash <= self.cap:
                    conn.execute(
                        "insert into calls values(?,?,?,'pending',?,?,NULL)",
                        (rid, self.label, self.iid, upper, upper_cash),
                    )
                    break
                if not held or spend - held + upper_cash > CASH:
                    raise RuntimeError("Batch cash ceiling: next request cannot be fully funded")
            time.sleep(3)
        if not self.ready:
            save(
                self.folder / "first-admission.json",
                dict(time=time.time(), instance=self.iid, first_physical_request=rid),
            )
            self.ready = True

    def settle(self, rid, body):
        usage = normalize_usage(body)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            res = conn.execute(
                "select tokens,amount from calls where id=? and method=? and status='pending'",
                (rid, self.label),
            ).fetchone()
            if not res or usage["total_tokens"] > res[0] or usage["peak_cost_nanoyuan"] > res[1]:
                raise ValueError("The physical usage receipt does not fit its reservation")
            conn.execute(
                "update calls set status='settled',tokens=?,amount=?,usage=? where id=?",
                (
                    usage["total_tokens"],
                    usage["peak_cost_nanoyuan"],
                    json.dumps(body["usage"]),
                    rid,
                ),
            )
        return usage


def usage(task):
    with db() as c:
        return {
            s: dict(calls=n, tokens=tok, nanoyuan=money)
            for s, n, tok, money in c.execute(
                "select status,count(*),sum(tokens),sum(amount) from calls where method=? and task=? group by status",
                (VERSION + "/" + METHOD, task),
            )
        }


def worker(row, plan):
    import run_managed_coding as managed

    iid = row["instance_id"]
    base = GEN / METHOD / iid
    base.mkdir(parents=True, exist_ok=True)
    with (base / "generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        status = base / "generation-status.json"
        if status.exists():
            return
        for attempt in (1, 2):
            episode = base / ("episode" if attempt == 1 else "setup-recovery/episode")
            raw = episode / "result.json"
            if not episode.exists():
                managed.generate(row, episode, Meter(row, plan, base), mode="O2", archived_profile=True)
            if not raw.is_file():
                result = dict(
                    status="technical_unknown", error="Existing episode has no terminal receipt"
                )
            else:
                result = read(raw)
            bills = usage(iid)
            if result["status"] == "closed" or any(s in bills for s in ("settled", "pending")):
                break
            cleaned = episode / "actor/cleanup.json"
            if (
                attempt == 2
                or not raw.exists()
                or not cleaned.exists()
                or not read(cleaned).get("owned_actor_removed")
            ):
                break
        small = {
            k: result[k]
            for k in (
                "status",
                "termination",
                "error",
                "started",
                "finished",
                "logical_tokens",
                "prefix_tokens",
                "osa_tokens",
                "cleanup_errors",
            )
            if k in result
        }
        save(
            status,
            dict(
                **small,
                task=iid,
                attempt=attempt,
                episode=str(episode.relative_to(ROOT)),
                usage=bills,
            ),
        )


def invoke(parts, log):
    cmd, env = launch_spec([str(Path(__file__).resolve()), *parts])
    env["TMPDIR"] = str(GEN / "scratch")
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as f:
        return subprocess.run(cmd, env=env, stdout=f, stderr=f).returncode


def predictions(iid, base, gen):
    ep = ROOT / gen["episode"]
    lock_ref = read(ep / "candidate-lock.json")
    pair = read_episode_candidates(lock_ref)
    baseline = read(ep / "actor/initial-tree.json")
    result = {}
    for kind, label, endpoint in (
        ("code", METHOD, "terminal_code"),
        ("delivery", METHOD + "-delivery", "last_legal_delivery"),
    ):
        folder = GEN / label / iid
        folder.mkdir(parents=True, exist_ok=True)
        candidate = pair[endpoint]
        if candidate is None:
            if kind == "code":
                raise ValueError("Missing terminal code candidate")
            result[kind] = dict(tree=None, patch=None, reason="no_legal_delivery")
            continue
        lock = read(checked(pair["lock"][endpoint]))
        tree = lock["tree_sha256"]
        if (
            kind == "delivery"
            and result["code"]["tree"] == tree
            and pair["lock"]["same_tree"] is True
        ):
            text = (base / "locked.patch").read_bytes().decode("utf-8", "strict")
            phash = result["code"]["patch"]
        else:
            with TemporaryDirectory(dir=folder, prefix=".pws-prediction-") as temp:
                patch = Path(temp) / "locked.patch"
                receipt = export_utf8_patch(
                    baseline, candidate, patch, policy=baseline["file_policy"]
                )
                if receipt["candidate_tree_sha256"] != tree:
                    raise ValueError("Grading export changed the candidate tree")
                raw = patch.read_bytes()
                text = raw.decode("utf-8", "strict")
                phash = sha256(raw).hexdigest()
                patch.replace(folder / "locked.patch")
        save(
            folder / "prediction.json",
            dict(instance_id=iid, model_name_or_path=label, model_patch=text),
        )
        result[kind] = dict(
            tree=tree,
            patch=phash,
            empty=not text.strip(),
            source_reference=lock["source_reference"],
        )
    save(base / "grade-inputs.json", dict(episode_lock=lock_ref, endpoints=result))
    return result


def grade_one(iid, kind, identity):
    label = METHOD if kind == "code" else METHOD + "-delivery"
    if identity["tree"] is None:
        return dict(**identity, status="no_legal_delivery", resolved=False)
    if identity["empty"]:
        return dict(**identity, status="empty_candidate", resolved=False)
    attempts = []
    for tag in (VERSION, VERSION + "-locked-retry"):
        out = RUN / "scores" / tag / label / iid
        if not out.exists():
            invoke(["official", iid, label, tag], GEN / METHOD / iid / (kind + "-" + tag + ".log"))
        f = out / "score.json"
        receipt = (
            read(f) if f.exists() else dict(resolved=None, reason="Scorer did not return a receipt")
        )
        attempts.append(
            dict(revision=tag, receipt=str(f.relative_to(ROOT)) if f.exists() else None, **receipt)
        )
        if type(receipt.get("resolved")) is bool:
            return dict(
                **identity,
                status="official_report",
                resolved=receipt["resolved"],
                attempts=attempts,
            )
    return dict(**identity, status="technical_unknown", resolved=None, attempts=attempts)


def assess(row):
    iid = row["instance_id"]
    base = GEN / METHOD / iid
    status = base / "endpoints.json"
    with (base / "score.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if status.is_file() and all(type(x.get("resolved")) is bool for x in read(status).values()):
            return
        generation = read(base / "generation-status.json")
        if generation["status"] != "closed":
            return
        ids = predictions(iid, base, generation)
        code = grade_one(iid, "code", ids["code"])
        if (
            ids["delivery"]["tree"] is not None
            and all(ids["delivery"][k] == ids["code"][k] for k in ("tree", "patch"))
            and type(code["resolved"]) is bool
        ):
            delivery = dict(
                **ids["delivery"],
                status="identical_locked_code",
                resolved=code["resolved"],
                code_status=code["status"],
            )
        else:
            delivery = grade_one(iid, "delivery", ids["delivery"])
        save(status, dict(code=code, delivery=delivery))


def cpu_sample():
    with open("/proc/stat") as f:
        values = [int(n) for n in f.readline().split()[1:9]]
    return sum(values), values[3] + values[4]


def resources(earlier):
    current = cpu_sample()
    delta = current[0] - earlier[0]
    busy = 1 - (current[1] - earlier[1]) / delta if delta > 0 else 0
    with open("/proc/meminfo") as f:
        available = (
            int(next(line for line in f if line.startswith("MemAvailable:")).split()[1]) * 1024
        )
    disk = shutil.disk_usage(GEN).free
    return current, dict(
        cpu_busy=round(busy, 3),
        available_gib=round(available / 2**30, 1),
        project_free_gib=round(disk / 2**30, 1),
        can_start=bool(busy < 0.85 and available >= 64 * 2**30 and disk >= 100 * 2**30),
    )


def queue(plan):
    record = ART / "progress.json"
    with (
        (GEN / "coordinator.lock").open("a") as lock,
        ThreadPoolExecutor(GENERATION) as generators,
        ThreadPoolExecutor(GRADERS) as scorers,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pending = list(plan["rows"])
        active = {}
        scores = {}
        unresolved = {}
        limits = {
            "generation": 0,
            "prepared_active": 0,
            "startup": 0,
            "grading": 0,
            "physical_api_pending_sample": 0,
        }
        if record.exists():
            limits.update(read(record)["peaks"])
        sample = cpu_sample()
        time.sleep(0.4)
        while pending or active or scores:
            sample, host = resources(sample)
            started = sum(
                not (GEN / METHOD / iid / "first-admission.json").exists()
                for iid in active.values()
            )
            while pending and len(active) < GENERATION and started < STARTUPS and host["can_start"]:
                row = pending.pop(0)
                iid = row["instance_id"]
                base = GEN / METHOD / iid
                active[generators.submit(invoke, ["worker", iid], base / "generation.log")] = iid
                started += int(not (base / "first-admission.json").exists())
            for jobs, kind in ((active, "generation"), (scores, "scoring")):
                for f, iid in list(jobs.items()):
                    if not f.done():
                        continue
                    del jobs[f]
                    try:
                        rc = f.result()
                    except Exception as e:
                        rc = str(e)
                    base = GEN / METHOD / iid
                    if (
                        kind == "generation"
                        and (base / "generation-status.json").is_file()
                        and read(base / "generation-status.json")["status"] == "closed"
                    ):
                        scores[scorers.submit(invoke, ["grade", iid], base / "grading.log")] = iid
                    elif kind == "generation" or not (base / "endpoints.json").is_file():
                        unresolved[iid] = dict(stage=kind, exit=rc)
            with db() as conn:
                money = {
                    s: {"count": n, "tokens": tok, "cny": str(Decimal(val) / 10**9)}
                    for s, n, tok, val in conn.execute(
                        "select status,count(*),sum(tokens),sum(amount) from calls where method=? group by status",
                        (VERSION + "/" + METHOD,),
                    )
                }
            warming = sum(
                not (GEN / METHOD / iid / "first-admission.json").exists()
                for iid in active.values()
            )
            actual = dict(
                generation=len(active),
                prepared_active=len(active) - warming,
                startup=warming,
                grading=min(len(scores), GRADERS),
                physical_api_pending_sample=money.get("pending", {}).get("count", 0),
            )
            for k, v in actual.items():
                limits[k] = max(limits[k], v)
            save(
                record,
                dict(
                    time=time.time(),
                    queue=[r["instance_id"] for r in pending],
                    generating=list(active.values()),
                    scoring=list(scores.values()),
                    sample=actual,
                    peaks=limits,
                    host=host,
                    ledger=money,
                    exceptions=unresolved,
                ),
            )
            if active or scores:
                wait([*active, *scores], timeout=3, return_when=FIRST_COMPLETED)
            elif pending:
                time.sleep(3)
        save(ART / "queue-closed.json", dict(time=time.time(), peaks=limits, exceptions=unresolved))
        print("Generation and scoring queues drained", flush=True)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "freeze":
        freeze()
    else:
        plan = read(PLAN)
        if any(digest(ROOT / f) != h for f, h in plan["code"].items()):
            raise ValueError("Frozen program identity changed")
        if action == "run":
            queue(plan)
        else:
            iid = sys.argv[2]
            row = next(r for r in plan["rows"] if r["instance_id"] == iid)
            if action == "worker":
                worker(row, plan)
            elif action == "grade":
                assess(row)
            elif action == "official":
                from score_verified25 import score

                label, revision = sys.argv[3:5]
                assert label in (METHOD, METHOD + "-delivery") and revision in (
                    VERSION,
                    VERSION + "-locked-retry",
                )
                score(
                    iid,
                    label,
                    revision,
                    generation=VERSION,
                    bounded_pylint_retry=iid == "pylint-dev__pylint-4970" and revision != VERSION,
                )
            else:
                raise SystemExit(2)
