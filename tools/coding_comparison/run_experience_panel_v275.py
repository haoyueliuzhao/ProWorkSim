"""Use one managed worker harness for the preregistered three-condition experience panel."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import fcntl
import json
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_experience_panel_v275 import ART, GEN, VERSION, ARMS
from prepare_initial_panel_v266 import ROOT, read, save
from grade_experience_panel_v275 import grade
from initial_budget_v266 import Meter, TEAM, usage
from proworksim import software_organization_experience as experience
from proworksim import software_opening_planner as planning
from proworksim import software_initial_organization_v266 as opening
from proworksim.software_fixed_organization_clone_v131 import clone_function
from run_offline_scorer_v096 import launch_spec
import run_managed_coding as managed
import run_osa_panel25_v265 as export

EXP = ROOT / "artifacts/osa-experience-v274-2"
CORPUS = ROOT / "artifacts/osa-experience-v274/evidence.json"
GATE = ROOT / "artifacts/osa-public-verification-v273-2"
OUT = ART / "execution-protocol.json"
GUIDANCE = "Optional historical organization practices are supplied in organization_experience. Consider only those applicable to the current public state, access and resources. If a practice informs a decision you may cite its ID in the rationale; keep required evidence and package identifiers factual."


def load_library():
    c = read(CORPUS)
    lib = experience.Library(
        {r["ref"]: r for r in c["records"]}, read(EXP / "library.json")["events"]
    )
    if lib.digest != read(EXP / "results.json")["library_version"]:
        raise ValueError("Experience version mismatch")
    return lib


def strategy_wire(wire, cards):
    msgs = [dict(m) for m in wire["messages"]]
    if len(msgs) != 2 or [m["role"] for m in msgs] != ["system", "user"]:
        raise ValueError("Unexpected OSA wire format")
    body = json.loads(msgs[1]["content"])
    body["organization_experience"] = cards
    msgs[0]["content"] += " " + GUIDANCE
    msgs[1]["content"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    return {**wire, "messages": msgs}


def freeze():
    if OUT.exists():
        return read(OUT)
    rows = read(ART / "intake.json")["rows"]
    env = read(ART / "environment-controls.json")
    lib = load_library()
    if {r["task"] for r in env["rows"]} != {r["instance_id"] for r in rows}:
        raise ValueError("Panel differs")
    data = read(CORPUS)
    training = set(data["train_tasks"] + data["holdout_tasks"])
    if any(r["instance_id"] in training for r in rows):
        raise ValueError("Historical task overlap")
    files = [
        Path(__file__),
        Path(managed.__file__),
        Path(planning.__file__),
        Path(managed.policy.__file__),
        Path(managed.workflow.__file__),
        Path(experience.__file__),
        ART / "intake.json",
        ART / "source-receipts.json",
        ART / "environment-controls.json",
        EXP / "library.json",
    ]
    p = read(GATE / "protocol.json")
    result = dict(
        rows=[r["instance_id"] for r in rows],
        arms=ARMS,
        library=lib.digest,
        files={
            str(f.resolve().relative_to(ROOT)): sha256(f.read_bytes()).hexdigest() for f in files
        },
        team_tokens=TEAM,
        ledger=p["ledger"],
        cash_ceiling_nanoyuan=p["cash_ceiling_nanoyuan"],
        planned=36,
        exposure="Only Base/Exp planning and strategy requests get a common hint and an experience field. Base always receives an empty list. The worker API never receives that field. Compiler, validator, rights and grading are shared.",
        enrollment="Every predeclared task retained. Schedule complete task triples, two triples in flight, grade independently; common hard cash cap on each provider request. Rejected opening uses the common fixed organization with its actual planning cost retained. No replacement or paid generation retries.",
        endpoints="Official code / last legal delivery. Keep technical unknowns separate. Correlate explicitly cited rules with actual activated operations before inferring adoption; record receipts in the next-version queue only.",
    )
    save(OUT, result)
    return result


def admitted():
    path = GATE / "final-verdict.json"
    if not path.is_file():
        return False
    gate = read(path)
    if not gate.get("admitted") or set(gate.get("criteria", {})) != set(
        read(GATE / "protocol.json")["cases"]
    ):
        return False
    return (
        all(v == "met" for v in gate["criteria"].values())
        and gate.get("admission_sha256")
        == sha256((GATE / "new-admission.json").read_bytes()).hexdigest()
    )


def branch(row, arm, protocol):
    if not admitted():
        raise RuntimeError("Engineering admission not met")
    iid = row["instance_id"]
    folder = GEN / arm / iid
    folder.mkdir(parents=True, exist_ok=True)
    status = folder / "generation-status.json"
    with (folder / "attempt.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if status.exists():
            return
        if (folder / "episode").exists() or (folder / "started.json").exists():
            raise RuntimeError(
                "Prior branch identity exists; recover its receipts before any dispatch"
            )
        config = read(ART / "inputs" / (iid + ".json"))
        if not any(
            r["task"] == iid and r["packet_hash"] == experience.identity(config)
            for r in read(ART / "source-receipts.json")
        ):
            raise ValueError("Opening packet changed")
        lib = load_library()
        save(
            folder / "started.json",
            dict(task=iid, arm=arm, version=VERSION, wall_started=time.time()),
        )
        db = ROOT / protocol["ledger"]

        def meter(label, limit):
            return Meter(
                row,
                label,
                limit,
                path=db,
                cash_limit=protocol["cash_ceiling_nanoyuan"],
                version=VERSION,
            )

        lane = VERSION + "-" + arm
        intro = lane + "-opening"
        claims = []
        record = dict(
            task=iid,
            arm=arm,
            status="technical_unknown",
            episode=str((folder / "episode").relative_to(ROOT)),
        )
        try:
            seed = dict(graph=opening.baseline(config), packet=config, requests=[])
            if arm != "K":
                box = meter(intro, 100000)
                M = managed.runtime.first.M
                mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
                server = M.Backend(
                    folder / "opening-api",
                    box,
                    box.slot,
                    M.OfficialDeepSeekCounter(
                        mf, manifest_sha256=sha256(mf.read_bytes()).hexdigest()
                    ),
                    M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
                    {"submit_initial_graph"},
                )
                cards = (
                    lib.retrieve(config, opening=True, validate_resources=True)
                    if arm == "OSA-Exp"
                    else []
                )

                def ask(wire, phase):
                    return server.post(
                        "/chat/completions",
                        dict(
                            team_slot_id=box.slot,
                            member_id=opening.A,
                            usage_id="agent",
                            request_id=box.slot + ":" + phase,
                            wire=strategy_wire(wire, cards),
                        ),
                    )

                initial = planning.build(config, ask)
                seed.update(
                    requests=initial["requests"],
                    graph=initial["opening"]["graph"]
                    if initial["status"] == "compiled"
                    else seed["graph"],
                )
                claims.append(
                    dict(
                        phase="opening",
                        shown=[r["rule_id"] for r in cards],
                        status=initial["status"],
                        cited=[
                            r["rule_id"]
                            for r in cards
                            if r["rule_id"] in json.dumps(initial.get("opening", {}))
                        ],
                    )
                )
                save(folder / "opening-choice.json", initial)
            debit = planning.planning_debit(seed)
            if debit != usage(iid, intro, path=db).get("settled", {}).get("tokens", 0):
                raise ValueError("Opening cost mismatch")

            def assess(state, ask):
                cards = lib.retrieve(state, validate_resources=True) if arm == "OSA-Exp" else []
                decision, trace = managed.policy.assess(
                    state, lambda wire, phase: ask(strategy_wire(wire, cards), phase)
                )
                claims.append(
                    dict(
                        phase="dynamic",
                        key=state["decision_key"],
                        shown=[r["rule_id"] for r in cards],
                        cited=[r["rule_id"] for r in cards if r["rule_id"] in json.dumps(decision)],
                    )
                )
                save(folder / "experience-exposure.json", claims)
                return decision, trace

            strategy = SimpleNamespace(**{**vars(managed.policy), "assess": assess})
            generate = clone_function(managed.generate, {**vars(managed), "policy": strategy})
            generate(
                row,
                folder / "episode",
                meter(lane, TEAM - debit),
                dynamic=arm != "K",
                mode="K" if arm == "K" else "O2",
                opening=seed,
            )
            res = read(folder / "episode/result.json")
            record.update(
                status=res["status"], termination=res.get("termination"), error=res.get("error")
            )
        except Exception as e:
            record["error"] = repr(e)[:700]
        finally:
            save(folder / "experience-exposure.json", claims)
            record["planning_usage"] = usage(iid, intro, path=db)
            record["worker_and_strategy_usage"] = usage(iid, lane, path=db)
            record["logical_tokens"] = sum(
                x.get("settled", {}).get("tokens", 0)
                for x in (record["planning_usage"], record["worker_and_strategy_usage"])
            )
            if record["logical_tokens"] > TEAM:
                raise ValueError("Team budget exceeded")
            save(status, record)


def score_branch(iid, arm):
    base = GEN / arm / iid
    target = base / "endpoints.json"
    if target.exists():
        return
    rec = read(base / "generation-status.json")
    if rec["status"] != "closed":
        episode = base / "episode"
        if not (episode / "result.json").exists() or not read(episode / "result.json").get("technical_stop_candidate_saved"):
            return
    predictions = clone_function(export.predictions, {**vars(export), "GEN": GEN, "METHOD": arm})
    ids = predictions(iid, base, rec)
    endpoints = {}
    for k, method in (("code", arm), ("delivery", arm + "-delivery")):
        obj = ids[k]
        if obj["tree"] is None:
            out = dict(resolved=False, status="no_legal_delivery")
        elif obj["empty"]:
            out = dict(resolved=False, status="empty_candidate")
        elif (
            k == "delivery"
            and obj["tree"] == ids["code"]["tree"]
            and obj["patch"] == ids["code"]["patch"]
            and type(endpoints["code"]["resolved"]) is bool
        ):
            out = dict(resolved=endpoints["code"]["resolved"], status="identical_locked_code")
        else:
            out = grade(iid, method)
            out["status"] = (
                "official_report" if type(out["resolved"]) is bool else "technical_unknown"
            )
        endpoints[k] = {**obj, **out}
    save(target, endpoints)


def launch():
    if not admitted():
        raise RuntimeError("Engineering admission not met")
    p = read(OUT)
    for ref, h in p["files"].items():
        if sha256((ROOT / ref).read_bytes()).hexdigest() != h:
            raise ValueError("Frozen component changed: " + ref)
    env = {x["task"]: x["admitted"] for x in read(ART / "environment-controls.json")["rows"]}
    scratch = GEN / "scratch"
    scratch.mkdir(exist_ok=True, parents=True)

    def invoke(i, a):
        cmd, e = launch_spec([str(Path(__file__).resolve()), "worker", i, a])
        e["TMPDIR"] = str(scratch)
        log = GEN / "logs" / (i + "-" + a + ".log")
        log.parent.mkdir(exist_ok=True, parents=True)
        with log.open("ab") as f:
            return subprocess.run(cmd, env=e, stdout=f, stderr=f).returncode

    history = []
    with ThreadPoolExecutor(6) as generation, ThreadPoolExecutor(2) as scoring:
        pending = []
        for offset in range(0, len(p["rows"]), 2):
            block = [i for i in p["rows"][offset : offset + 2] if env[i]]
            jobs = {generation.submit(invoke, i, a): (i, a) for i in block for a in ARMS}
            for fut in as_completed(jobs):
                i, a = jobs[fut]
                code = fut.result()
                history.append(dict(task=i, arm=a, process_exit=code))
                if code == 0:
                    pending.append((i, a, scoring.submit(score_branch, i, a)))
                save(GEN / "queue.json", history)
            with sqlite3.connect("file:" + str(ROOT / p["ledger"]) + "?mode=ro", uri=True) as db:
                paid = db.execute(
                    "select coalesce(sum(amount),0) from calls where status='settled'"
                ).fetchone()[0]
            if paid >= p["cash_ceiling_nanoyuan"]:
                break
        for i, a, f in pending:
            try:
                f.result()
            except Exception as e:
                history.append(dict(task=i, arm=a, grading_error=repr(e)[:600]))
    save(GEN / "queue.json", history)


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "worker":
        row = next(r for r in read(ART / "intake.json")["rows"] if r["instance_id"] == sys.argv[2])
        if sys.argv[3] not in ARMS:
            raise ValueError("Unknown experimental condition")
        branch(row, sys.argv[3], read(OUT))
    elif sys.argv[1] == "run":
        launch()
