"""Two independently sealed phases. Start the second only after the first has finished."""

# ruff: noqa: E402
import os
import sys
import json
import time
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v3569 import (
    CODE,
    DATA,
    pilot,
    configure,
    serve,
    admission,
    capacity,
    read,
    write,
    digest,
    CACHE,
    Local,
)
from prepare_v358 import ART, base, PANEL, scorer
from replay_v358 import CASES, PANEL as OLD_PANEL
from measure_v358 import report
from proworksim_coding.flow_runtime import execute

PY = DATA / ".venv/bin/python"
LIFE = 86400
MAX_CARDS = 5
PARENT = DATA / "runs/local-v358a"
AMENDED = ART.parent / "local-v358-5"


def inherited_jobs():
    if not (PARENT / "PAUSE").is_file():
        raise RuntimeError("first dispatcher must stop accepting tasks")
    rows = [
        json.loads(line)
        for line in (PARENT / "progress.jsonl").read_text().splitlines()
        if line.endswith("}")
    ]
    return [[r["task"], r["arm"]] for r in rows if r["event"] == "generate"]


def amend():
    AMENDED.mkdir(exist_ok=True)
    launched = inherited_jobs()
    if len(launched) != len(set(map(tuple, launched))):
        raise RuntimeError("duplicate launch")
    for k in ("a", "b"):
        path = ART / f"{k}.json"
        plan = read(path)
        if (AMENDED / path.name).exists():
            raise FileExistsError(path.name)
        changed = {
            name: digest(CODE / name)
            for name, h in plan["files"].items()
            if digest(CODE / name) != h
        }
        if set(changed) != {
            f"tools/coding_comparison/{name}.py"
            for name in ("native_v339", "native_v3569", "native_v358", "serve_local_v318")
        }:
            raise RuntimeError("only scheduling sources may change")
        plan["files"].update(changed)
        plan["max_cards"] = MAX_CARDS
        plan["parent_sha256"] = digest(path)
        plan["inherited"] = launched if k == "a" else []
        if k == "a":
            plan["profile"] = "v358a5"
            if not all(j in plan["jobs"] for j in launched):
                raise ValueError("unknown started jobs")
        write(AMENDED / path.name, plan)
        print(k, len(plan["jobs"]) - len(plan["inherited"]), "remaining")


def freeze():
    from proworksim_coding.structured import (
        SYSTEM,
        FIRST,
        PARTNER,
        OWNER,
        STALL_TURNS,
        STALL_TOKENS,
    )

    previous = read(ART.parent / "local-v35612/protocol.json")
    assert len(read(ART / "history.json")["rows"]) == 35
    assert read(ART / "sdk.json")["operations"] == ["REVISE", "ROUTE", "END"]
    controls = read(ART / "controls.json")
    assert len(controls) == 4 and all(
        c["ok"] and c["gold"] is True and c["empty"] is False for c in controls
    )
    assert not any(previous[k] for k in ("api", "experience", "cn"))
    files = [
        HERE,
        ART / "controls.json",
        ART / "sdk.json",
        ART / "history.json",
        PANEL,
        OLD_PANEL,
        ART.parent / "local-v35612/protocol.json",
        *sorted((CODE / "src/proworksim_coding").glob("*.py")),
    ]
    files.extend(
        HERE.with_name(name + ".py")
        for name in (
            "native_v358b",
            "prepare_v358",
            "replay_v358",
            "measure_v358",
            "native_v3569",
            "native_v347",
            "native_v340",
            "native_v339",
            "prepare_v347",
            "queue_local_v326",
            "serve_local_v318",
            "peer_trial_v326",
            "score_verified25",
            "score_transport_local_v318",
            "verified_test_integrity",
        )
    )
    for k in ("a", "b"):
        plan = {
            key: previous[key]
            for key in (
                "model",
                "revision",
                "team_tokens",
                "worker_output",
                "context",
                "dtype",
                "thinking",
                "api",
                "experience",
                "cn",
                "sdk_files",
                "max_cards",
                "delivery_floor",
            )
        }
        tasks = CASES if k == "a" else [r["instance_id"] for r in controls]
        panel = OLD_PANEL if k == "a" else PANEL
        assert all(base.public_task(panel, i)["public_tests"] for i in tasks)
        arms = "CD" if k == "a" else "SFD"
        jobs = [
            [task, arms[(i + j) % len(arms)]]
            for i, task in enumerate(tasks)
            for j in range(len(arms))
        ]
        plan.update(
            profile="v358" + k,
            seed=35801,
            panel=str(panel.relative_to(CODE)),
            tasks=tasks,
            arms={
                arm: dict(
                    C="v356.12 decision interface",
                    D="structured",
                    F="fixed pair",
                    S="single owner",
                )[arm]
                for arm in arms
            },
            jobs=jobs,
            files={str(p.relative_to(CODE)): digest(p) for p in files},
            policy=dict(
                system=SYSTEM,
                owner=OWNER,
                first=FIRST,
                partner=PARTNER,
                stall_turns=STALL_TURNS,
                stall_tokens=STALL_TOKENS,
            ),
            primary="First-call validity, effective changes, exposure and observed use"
            if k == "a"
            else "Correct delivery D-S and D-F, code correctness and all tokens per successful delivery",
            comparison="Single seed, no early outcome selection, no automatic resampling. C denotes current local policy, not Codex.",
        )
        if (ART / f"{k}.json").exists():
            raise FileExistsError(k)
        write(ART / f"{k}.json", plan)
        print(k, len(jobs), tasks)


def active_parent_cards(parent=PARENT, profile="v358a"):
    cards = {}
    for line in (parent / "progress.jsonl").read_text().splitlines():
        if not line.endswith("}"):
            continue
        e = json.loads(line)
        if e["event"] == "loading":
            cards[e["slot"]] = e["card"]
        if e["event"] == "released":
            cards.pop(e["slot"], None)
    # A prelaunch failure may leave a loading event without a matching release.
    return {
        card
        for slot, card in cards.items()
        if subprocess.check_output(
            [
                "systemctl",
                "--user",
                "show",
                f"proworksim-native-{profile}-q{slot}.service",
                "-p",
                "ActiveState",
                "--value",
            ],
            text=True,
        ).strip()
        not in ("inactive", "failed")
    }


def admit(units):
    busy = active_parent_cards() if pilot.PROFILE == "v358a5" else set()
    if pilot.PROFILE.startswith("v358r1"):
        # Original b has dispatched its entire manifest and can only release replicas.
        busy = active_parent_cards(DATA / "runs/local-v358b", "v358b")
    n = max(0, MAX_CARDS - len(busy) - len(units))
    return [x for x in admission(units, max_cards=MAX_CARDS) if x not in busy][:n] if n else []


def handoff(plan):
    if plan["inherited"] and inherited_jobs() != plan["inherited"]:
        raise RuntimeError("source dispatch changed")
    return dict(plan, jobs=[j for j in plan["jobs"] if j not in plan["inherited"]])


def generate(plan, iid, key, slot):
    from proworksim_coding.structured import run

    d = pilot.WORK / "generation" / key / iid
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        d,
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    model.delivery_guard = plan.get("delivery_guard", False)
    model.team_review = plan.get("team_review", False)
    model.incident_response = plan.get("incident_response", False)
    model.product_review = plan.get("product_review", False)
    start = time.monotonic()
    try:
        public = base.public_task(CODE / plan["panel"], iid)
        if key == "C":
            model.fit_history = True
            model.transport_profile = "v356r12"
            public.update(
                trial356=True,
                reliable=True,
                adaptive=True,
                contract_v354=True,
                panel3562="A1",
                opening_id_order="ABCD",
                factor="G00",
                sfd="D",
                run_id=f"{plan['profile']}/C/{iid}",
                passive_evidence=True,
                evidence_arm="pair",
                owner_feedback=True,
                work_gap=True,
                repo=next(
                    c["repo"] for c in read(OLD_PANEL)["controls"] if c["instance_id"] == iid
                ),
            )
            terminal, _ = execute(public, "K", model, d)
        else:
            terminal = run(public, key, model, d)
        assert terminal["tokens"] == model.used <= plan["team_tokens"]
    finally:
        if d.exists():
            write(
                d / "arm.json",
                dict(
                    group=key,
                    seed=plan["seed"],
                    seconds=time.monotonic() - start,
                    logical=model.used,
                ),
            )


def repeat_paths(profile, phase):
    """Keep the A gate, IPC and B launcher in the same experiment."""
    prefix = profile.removesuffix(phase)
    names = {"v358r1": ("vr1", "vr2"), "v358r2": ("vr3", "vr4")}
    if phase not in ("a", "b") or profile != prefix + phase or prefix not in names:
        raise ValueError("unexpected repeat phase")
    return (
        DATA / "runs" / f"local-{prefix}a",
        DATA / "runs" / names[prefix][phase == "b"],
        f"native_{prefix}b.py",
    )


def main(k, entry, op, *args, repeat_dir=None):
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    if op == "amend":
        return amend()
    plan = read((repeat_dir or AMENDED) / f"{k}.json")
    prior, second = PARENT, "native_v358b.py"
    if plan["max_cards"] != MAX_CARDS or plan["parent_sha256"] != digest(ART / f"{k}.json"):
        raise RuntimeError("invalid amendment")
    configure(plan["profile"], entry)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    ipc = DATA / "runs" / ("v5c" if k == "a" else "v59")
    if repeat_dir:
        prior, ipc, second = repeat_paths(plan["profile"], k)
    for name, h in plan["files"].items():
        if digest(CODE / name) != h:
            raise ValueError(name)
    for name, h in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    if op == "launch":
        if len(os.fsencode(ipc / "local-v353/runtime-Q-0" / ("0" * 36))) > 107:
            raise ValueError("IPC path")
        if plan["profile"] == "v358r1a":
            log = DATA / "runs/local-v358b/progress.jsonl"
            launched = {
                (r["task"], r["arm"])
                for line in log.read_text().splitlines()
                if line.endswith("}") and (r := json.loads(line))["event"] == "generate"
            }
            if launched != set(map(tuple, read(AMENDED / "b.json")["jobs"])):
                raise RuntimeError("original queue can still acquire GPUs")
        if k == "b" and not (prior / "phase-complete.json").exists():
            raise ValueError("interface phase incomplete")
        handoff(plan)
        ipc.mkdir()
        (ipc / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(
            lifetime=LIFE, shared_results=PARENT if k == "a" and not repeat_dir else None
        )
    if op == "queue":
        (pilot.WORK / "started").touch(exist_ok=False)
        pending = handoff(plan)
        pilot.queue(
            pending,
            admission=admit,
            capacity_check=capacity,
            lifetime=LIFE - 300,
            max_cards=MAX_CARDS,
        )
        if k == "a" and not repeat_dir:
            while not (PARENT / "metrics.json").is_file():
                if (pilot.WORK / "PAUSE").exists():
                    return
                time.sleep(10)
        metrics = report(pilot.WORK, plan, publish=True)
        write(pilot.WORK / "metrics.json", metrics)
        if k == "a" and not (pilot.WORK / "PAUSE").exists():
            if not all(
                r["terminal"] and r["tokens_match"] and r["code"] is not None
                for r in metrics["rows"]
            ):
                return pilot.log("review_before_next_phase")
            if not repeat_dir:
                write(PARENT / "metrics.json", metrics)
            write(prior / "phase-complete.json", metrics["groups"])
            subprocess.run(
                ["/usr/bin/python3", str(HERE.with_name(second)), "launch"],
                check=True,
            )
        return
    if op == "serve":
        pilot.resources.WORK = ipc / "local-v326r1"
        if (ipc / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket path")
        return serve("v353", *args, probe_timeout=60)
    if op == "scorecheck":
        return print(scorer().RUN)
    iid, key, slot = args
    if [iid, key] not in plan["jobs"] or [iid, key] in plan["inherited"]:
        raise ValueError("out of panel")
    if op == "score":
        return scorer().score(iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=CODE / plan["panel"])
    if op == "generate":
        if Path(sys.executable) != PY:
            os.execv(str(PY), [str(PY), str(entry), op, *args])
        return generate(plan, iid, key, slot)
    raise ValueError(op)


if __name__ == "__main__":
    main("a", HERE, *sys.argv[1:])
