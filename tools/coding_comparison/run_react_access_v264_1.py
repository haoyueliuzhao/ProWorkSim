"""Three new matched development blocks on real, source-bound publication and integration work."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import fcntl
import json
import os
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_react_v264 as prior
import score_project_relations_v222 as official
from jsonschema import Draft202012Validator
from proworksim import software_public_test_history as public_tests
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_sdk_resume_v203_3_2 import decode
from proworksim.software_sdk_resume_v203_3_4 import save as capture

ROOT, cash, panel, policy = prior.ROOT, prior.cash, prior.prior, prior.policy
read = prior.read
V = "osa-react-v264-1"
ART = ROOT / "artifacts" / V
OUT = cash.RUN / "generation" / V
PLAN = ART / "protocol.json"
CAP = prior.CAP
TEAM = 5_000_000
REVIEW = 35_000
RARE = {"dependency", "integration", "regression"}
MIN_AFTER_CUT = 3 * prior.graph.ctrl.CALL_BOUND

# Each task is new to the previous five scored v264 blocks. Only predecision artifacts select or rank sites.
SOURCES = [
    (
        "django__django-15916",
        "software-benchmark-v229/dev1-r1/task-01/PREFIX",
        "addressed",
        "work_root",
    ),
    (
        "matplotlib__matplotlib-24026",
        "software-benchmark-v224-1/development4-r1/task-00/PREFIX",
        "prospective",
        None,
    ),
    (
        "scikit-learn__scikit-learn-13496",
        "software-benchmark-v223-1/paired4-r1/task-03/PREFIX",
        "unpublished",
        "pkg_api",
    ),
    (
        "sphinx-doc__sphinx-9229",
        "software-benchmark-v224/development4-r1/task-03/PREFIX",
        "unpublished",
        "pkg_autodoc_fix",
    ),
]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def file_hash(p):
    return sha256(p.read_bytes()).hexdigest()


def documented_site(cp, kind, package):
    w = read(cp / "world/control/state.json")
    sw = w["projects"]["SOFTWARE27"]["software"]
    history = w["software_events"]
    encoded = dict(read(cp / "state.json")["__dict__"])
    meta = dict(encoded["runtime"]["__dict__"])
    assert not decode(meta["stopped"]) and not decode(meta["work_ended"])
    assert not sw["protocol_v216"]["terminal"]
    work = sw["dynamic_v213"]["work"]
    if kind == "prospective":
        leaf_authors = {
            t: w["authors"] for t, w in work.items() if not w["children"] and w["authors"]
        }
        assert len({m for members in leaf_authors.values() for m in members}) >= 2
        return prior.events.trigger_from_snapshot(
            {},
            "neutral_watch",
            dict(
                independent_authors=leaf_authors,
                opportunity=meta["opportunities"],
            ),
        )
    author = sw["tasks"][package]["owner"]
    reviewer = work[package]["reviewer"]
    assert reviewer and reviewer != author
    edited = [e for e in history if e["kind"] == "edit" and e["actor_id"] == author]
    version = edited[-1]["source_reference"]
    patches = {
        pid
        for pid, p in sw["patches"].items()
        if p["source_reference"] == version and p["author"] == author
    }
    evidence = dict(
        subtype=kind,
        package=package,
        author=author,
        reviewer=reviewer,
        source=version,
        edit_sequence=edited[-1]["sequence"],
        opportunity=meta["opportunities"],
    )
    if kind == "unpublished":
        msgs = [
            e
            for e in history
            if e["kind"] == "work_message"
            and e["actor_id"] == reviewer
            and e.get("recipient") == author
            and e.get("task_id") == package
            and any(
                word in e.get("body", "").lower()
                for word in ("publish", "immutable candidate", "handoff_patch")
            )
        ]
        assert msgs and not patches and reviewer in decode(meta["waiting"])
        e = msgs[-1]
        evidence.update(
            message_sequence=e["sequence"],
            public_message=e["body"],
            reviewer_wait=decode(meta["waiting"])[reviewer],
            matching_published_patches=[],
        )
    else:
        h = next(
            e
            for e in reversed(history)
            if e["kind"] == "handoff"
            and e["actor_id"] == author
            and e["recipient"] == reviewer
            and e["patch_id"] in patches
            and e["source_reference"] == version
        )
        assert not any(
            r.get("patch_id") == h["patch_id"] and r.get("actor_id") == reviewer
            for r in sw["organization_state"]["reviews"]
        )
        evidence.update(
            patch=h["patch_id"], handoff_sequence=h["sequence"], independent_verdict_at_cut=None
        )
    return prior.events.trigger_from_snapshot({}, "verification", evidence)


def freeze():
    if PLAN.exists():
        raise ValueError("This protocol has already been frozen")
    old = read(prior.ART / "outcomes.json")["rows"]
    cases = []
    for task, source, kind, package in SOURCES:
        assert task not in old
        cp = ROOT / "runs" / source / "checkpoint"
        mf = read(cp / "manifest.json")
        assert read(cp.parent / "result.json")["instance_id"] == task
        row, bank = panel.screen.bank(task, cp.parent)
        trigger = documented_site(cp, kind, package)
        dest = OUT / task / "origin"
        dest.mkdir(parents=True, exist_ok=True)
        link = dest / "checkpoint"
        if not link.exists():
            link.symlink_to(cp, target_is_directory=True)
        assert link.resolve() == cp.resolve()
        save(dest / "eligibility.json", dict(trigger=trigger))
        cases.append(
            dict(
                task=task,
                source=str(cp.relative_to(ROOT)),
                kind=kind,
                task_row=row,
                billing_index=len(cases) + 1,
                bank=bank,
                checkpoint_identity=mf["identity"],
                initial_tokens=mf["prefix_tokens"],
                trigger=trigger,
            )
        )
    paths = set(read(prior.ART / "protocol.json")["code"]) | {
        str(Path(__file__).relative_to(ROOT)),
        str(Path(public_tests.__file__).relative_to(ROOT)),
        str(Path(panel.__file__).relative_to(ROOT)),
        str(Path(panel.screen.__file__).relative_to(ROOT)),
        str(Path(policy.initial.__file__).relative_to(ROOT)),
    }
    with cash.db() as db:
        balance = CAP - db.execute("select coalesce(sum(amount),0) from calls").fetchone()[0]
    save(
        PLAN,
        dict(
            version=V,
            parent_release="72ce519",
            cases=cases,
            max_scored_blocks=3,
            model="deepseek-flash",
            thinking="disabled",
            context="T1",
            team_tokens=TEAM,
            opening_nanoyuan=balance,
            shared_cap_nanoyuan=CAP,
            reviewer_token_limit=REVIEW,
            lanes={"blocks": 2, "generators": 4, "scorers": 2},
            arms=list(prior.ARMS),
            admission="Ordered sources, max three admitted complete triads; no outcome-based replacement. First reserve all three suffixes plus one review. Duplicated prefix cost is logical only. One blind review sees the current access-aware public packet; normal_control remains eligible and gets no forced OSA at fork. A denied or unobservable opportunity stays in recruitment records.",
            prospect="Observe the two distinct active authors under their unmodified organization, with zero common OSA calls. Stop at the earliest real cross-package dependency block, actual integration conflict or named public test regression, with at least three worker calls left. Otherwise save the still-open window end after at most 42 opportunities or 2.6M new tokens; keep actual terminal outcomes separate. Ordinary handoffs and review waiting are logged but do not fill the rare-event stratum.",
            study="Two contrasted access states: a named independent reviewer requested publication and the version is private, or a peer has received the fixed current version and has yet to return a verdict. These are not cross-package blocks. Within-task compare O1-K and O2-O1 for official correct delivery, code, actual cost and source-bound work.",
            code={f: file_hash(ROOT / f) for f in sorted(paths)},
        ),
    )
    print([(c["task"], c["kind"], c["initial_tokens"]) for c in cases], flush=True)


def verify(plan):
    if any(file_hash(ROOT / f) != h for f, h in plan["code"].items()):
        raise ValueError("Frozen release changed")


class Watch(prior.events.Observer):
    def resume(self, facts):
        self.start_step = self.rt.opportunities
        self.start_tokens = self.rt.owner.adapter.ledger.actual
        marker = facts.get("trigger") or {}
        if marker.get("type") == "neutral_watch" and "id" not in marker:
            facts = {
                **facts,
                "trigger": prior.events.trigger_from_snapshot({}, "neutral_watch", marker),
            }
        return super().resume(facts)

    def after_event(self, prepared, rt, outcome, osa_tokens):
        ev = self.last_qualified
        spent = rt.owner.adapter.ledger.actual + osa_tokens
        if self.w.protocol()["terminal"]:
            return None
        is_cut = bool(ev and ev["type"] in RARE and TEAM - spent >= MIN_AFTER_CUT)
        stop = (
            rt.opportunities - self.start_step >= 42
            or spent - self.start_tokens >= 2_600_000 - 2 * prior.graph.ctrl.CALL_BOUND
            or TEAM - spent < MIN_AFTER_CUT
        )
        if not (is_cut or stop):
            return None
        path = self.out.parent.parent / ("found" if is_cut else "window-end")
        record = dict(
            trigger=ev if is_cut else None,
            opportunity=rt.opportunities,
            prefix_osa_tokens=osa_tokens,
            logical_prefix=spent,
            active=self.w.organization_active_members(),
        )
        capture(prepared, rt, path / "checkpoint", control_state=record)
        assert read(path / "checkpoint/manifest.json")["prefix_tokens"] + osa_tokens == spent
        save(path / "eligibility.json", record)
        return "qualified_cut" if is_cut else "observation_window_closed"


class Follow(prior.events.Observer):
    def after_event(self, prepared, rt, outcome, osa_tokens):
        ev = self.last_qualified
        if not ev or ev["type"] not in RARE or self.w.protocol()["terminal"]:
            return None
        if TEAM - rt.owner.adapter.ledger.actual - osa_tokens < MIN_AFTER_CUT:
            return None
        path = self.out.parent / "future-sites" / ev["type"]
        if path.exists():
            return None
        record = dict(
            trigger=ev,
            prefix_osa_tokens=osa_tokens,
            logical_prefix=rt.owner.adapter.ledger.actual + osa_tokens,
        )
        try:
            capture(prepared, rt, path / "checkpoint", control_state=record)
            save(path / "eligibility.json", record)
        except (OSError, ValueError, RuntimeError) as exc:
            save(path / "capture-error.json", dict(error=str(exc)))
        return None


def review(c, cp, event):
    project = clone_function(
        panel.screen.public_checkpoint,
        {
            **vars(panel.screen),
            "OUT": OUT / "review-projection",
            "bank": lambda *_: (c["task_row"], c["bank"]),
        },
    )
    state, _, _ = project(cp, c["task"], event)
    req = panel.reviewer(state)
    # Match the exact deployed access catalog; only the reviewer role and output contract are different.
    review_schema = req["tools"][0]["function"]["parameters"]
    req = policy.initial.request(panel.CHECK, policy.packet(state), review_schema)
    validate_payload(req, {"activate_organization"}, "agent")
    dest = OUT / c["task"] / "blind-review"
    meter = panel.MeteredCalls(c["task"], c["billing_index"], V, REVIEW, dest)
    answer = policy.initial.parse(meter.ask(req, "independent_review"))
    Draft202012Validator(review_schema).validate(answer)
    result = dict(
        **answer,
        public_packet_sha256=panel.screen.digest(policy.packet(state)),
        actual_tokens=meter.spent,
        candidate_count=len(state["candidates"]),
        dimensions=sorted(
            {op["dimension"] for cand in state["candidates"].values() for op in cand["operations"]}
        ),
    )
    save(ART / "reviews" / (c["task"] + ".json"), result)
    return result


def worker(c, arm):
    root = OUT / c["task"]
    cp = root / ("origin" if arm == "WATCH" else "branch") / "checkpoint"
    remaining = (
        TEAM
        - read(cp / "manifest.json")["prefix_tokens"]
        - read(cp.parent / "eligibility.json").get("prefix_osa_tokens", 0)
    )
    m = cash.Meter(
        {**c["task_row"], "index": c["billing_index"]}, arm, remaining, version=V, cap=CAP
    )
    prior.managed.generate(
        c["task_row"],
        root / arm / "episode",
        m,
        checkpoint=cp,
        mode="K" if arm == "WATCH" else arm,
        observer_type=Watch if arm == "WATCH" else Follow,
    )


def launch(c, action, arm, kind=None, output=None):
    root = OUT / c["task"] / arm
    output = output or root
    args = [str(Path(__file__).resolve()), action, c["task"], arm]
    if kind:
        args.extend([kind, str(output)])
    command, env = prior.launch_spec(args)
    scratch = OUT / "scratch"
    scratch.mkdir(mode=0o700, exist_ok=True)
    env["TMPDIR"] = str(scratch)
    root.mkdir(parents=True, exist_ok=True)
    log = root / (output.name + ".log" if kind else "launch.log")
    with log.open("ab") as stream:
        rc = subprocess.run(command, env=env, stdout=stream, stderr=stream).returncode
    f = root / "episode/result.json" if kind is None else output / "receipt.json"
    if not f.exists():
        return dict(status="technical_unknown", error=f"process exited {rc} without a receipt")
    r = read(f)
    fields = (
        (
            "status",
            "error",
            "termination",
            "prefix_tokens",
            "logical_tokens",
            "osa_tokens",
            "started",
            "finished",
            "cleanup_errors",
        )
        if not kind
        else ("status", "resolved", "candidate_tree_sha256", "error", "cleanup_errors")
    )
    return {k: r[k] for k in fields if k in r}


def grade(c, arm, kind):
    root = OUT / c["task"] / arm
    row = launch(c, "score", arm, kind, root / ("score-" + kind))
    if row.get("resolved") is None and not row.get("cleanup_errors"):
        # Only rescore the same immutable lock, with a new official cache identity.
        retry = launch(c, "score", arm, kind, root / ("retry-" + kind))
        row = {**retry, "original_score_status": row.get("status"), "same_lock_retry": True}
    return row


def one_block(c, gen, graders):
    root = OUT / c["task"]
    row = dict(task=c["task"], kind=c["kind"], admitted=False)
    try:
        source = root / "origin"
        if c["kind"] == "prospective":
            row["watch"] = gen.submit(launch, c, "worker", "WATCH").result()
            if row["watch"]["status"] != "qualified_cut":
                row["status"] = (
                    "no_qualified_cut"
                    if row["watch"]["status"] in {"observation_window_closed", "closed"}
                    and not row["watch"].get("error")
                    else "technical_unknown"
                )
                return row
            source = root / "found"
        cp = source / "checkpoint"
        proof = read(source / "eligibility.json")
        row["review"] = review(c, cp, proof["trigger"])
        verdict = row["review"]["verdict"]
        if verdict == "insufficient" or (
            verdict == "eligible" and not row["review"]["alternatives"]
        ):
            row["status"] = "not_admitted_by_review"
            return row
        if verdict == "normal_control":
            proof = {
                **proof,
                "trigger": {
                    **proof["trigger"],
                    "type": "normal",
                    "reviewed_original_type": proof["trigger"]["type"],
                },
            }
        branch = root / "branch"
        branch.mkdir()
        (branch / "checkpoint").symlink_to(cp.resolve(), target_is_directory=True)
        save(branch / "eligibility.json", proof)
        row.update(
            admitted=True, checkpoint_identity=read(cp / "manifest.json")["identity"], cut=proof
        )
        futures = {gen.submit(launch, c, "worker", arm): arm for arm in prior.ARMS}
        scores = {}
        row["arms"] = {}
        for job in prior.as_completed(futures):
            arm = futures[job]
            result = job.result()
            row["arms"][arm] = result
            if result["status"] == "closed":
                for k in ("code", "delivery"):
                    scores[graders.submit(grade, c, arm, k)] = arm, k
            save(ART / "blocks" / (c["task"] + ".json"), row)
        for job in prior.as_completed(scores):
            arm, k = scores[job]
            row["arms"][arm][k] = job.result()
        row["status"] = "block_finished"
        return row
    except Exception as exc:
        row.update(status="technical_unknown", error=str(exc)[:500])
        (root / "coordinator-error.txt").write_text(traceback.format_exc())
        return row
    finally:
        with cash.db() as db:
            db.execute(
                "update calls set status='released',amount=0 where id=? and status='block_hold'",
                (cash.hold(c["task"], V),),
            )
        save(ART / "blocks" / (c["task"] + ".json"), row)


def run(plan):
    cases = list(plan["cases"])
    active = {}
    done = {}
    with (
        (OUT / "dispatch.lock").open("a") as lock,
        ThreadPoolExecutor(2) as blocks,
        ThreadPoolExecutor(4) as gen,
        ThreadPoolExecutor(2) as graders,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((ART / "blocks").glob("*.json")) or any(
            (OUT / c["task"] / "blind-review").exists() for c in cases
        ):
            raise ValueError("Already dispatched; inspect preserved blocks before any recovery")
        while cases or active:
            left = plan["max_scored_blocks"] - sum(x["admitted"] for x in done.values())
            while cases and len(active) < min(2, left):
                c = cases[0]
                limit = TEAM - c["initial_tokens"] + (REVIEW + 2) // 3
                admit = clone_function(cash.admit_block, {**vars(cash), "LIMIT": limit})
                if not admit(c["task"], arms=3, version=V, cap=CAP):
                    break
                active[blocks.submit(one_block, c, gen, graders)] = cases.pop(0)["task"]
            if not active:
                break
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for job in finished:
                done[active.pop(job)] = job.result()
            save(ART / "progress.json", done)
    save(
        ART / "outcomes.json",
        dict(
            rows=done,
            not_started=[c["task"] for c in cases],
            reached_block_target=sum(x["admitted"] for x in done.values())
            == plan["max_scored_blocks"],
        ),
    )
    print({k: v["status"] for k, v in done.items()}, flush=True)


if __name__ == "__main__":
    command = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    if command == "freeze":
        freeze()
    else:
        plan = read(PLAN)
        verify(plan)
        if command == "run":
            run(plan)
        else:
            task, arm = sys.argv[2:4]
            c = next(c for c in plan["cases"] if c["task"] == task)
            if command == "worker":
                worker(c, arm)
            elif command == "score":
                official.main(
                    SimpleNamespace(
                        index=c["task_row"]["index"],
                        kind=sys.argv[4],
                        episode=OUT / task / arm / "episode",
                        output=Path(sys.argv[5]),
                    ),
                    task_row=c["task_row"],
                )
            else:
                raise SystemExit(2)
