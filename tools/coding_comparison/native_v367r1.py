"""Frozen six-task native Qwen S/F3/D0/D1 pilot."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v367 import ART as OLD, r, generate  # noqa: E402

CONTROL = OLD.parent / "local-v367r1"
ART = OLD.parent / "local-v367r2"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v7r"
P = r.pilot


import json

BASE = r.DATA / "runs/local-v367"


def history():
    return [
        json.loads(line)
        for line in (BASE / "progress.jsonl").read_text().splitlines(keepends=True)
        if line.endswith("\n")
    ]


def eligible(plan):
    # Never select by score. The only second attempt is for an interrupted pre-edit inbox.
    log = history()
    started = [[e["task"], e["arm"]] for e in log if e["event"] == "generate"]
    if started != plan["started"] or not (BASE / "PAUSE").is_file():
        raise RuntimeError("Parent dispatch changed")
    failures = {(e["task"], e["arm"]) for e in log if e["event"] == "generate_end" and e["rc"] != 0}
    jobs = []
    for iid, arm in plan["jobs"]:
        path = BASE / "generation" / arm / iid
        if [iid, arm] not in started:
            if path.exists():
                raise ValueError("unaccounted parent")
            jobs.append([iid, arm])
        elif (
            (iid, arm) in failures
            and not (path / "terminal.json").exists()
            and (path / "interruption.json").exists()
        ):
            logtext = (
                (path / "A.log").read_text(errors="replace") if (path / "A.log").exists() else ""
            )
            if any(
                "ValueError: " + s + " capability drift" in logtext for s in ("reply", "attachment")
            ):
                jobs.append([iid, arm])
    return jobs


def freeze():
    preflight = r.DATA / "runs/local-v367r1"
    assert (preflight / "PAUSE").exists() and (preflight / "summary.json").exists()
    assert not any(
        json.loads(line)["event"] == "generate"
        for line in (preflight / "progress.jsonl").read_text().splitlines()
    )
    assert len(os.fsencode(IPC / "local-v353/runtime-Q-0" / ("0" * 36))) <= 107
    source = OLD / "protocol.json"
    if PLAN.exists():
        raise FileExistsError(PLAN)
    parent = r.read(source)
    assert r.read(CONTROL / "sdk.json")["attachment_before_edit"]
    files = {
        **parent["files"],
        **{
            str(p.relative_to(r.CODE)): r.digest(p)
            for p in (
                source,
                HERE,
                HERE.with_name("native_v339.py"),
                HERE.with_name("check_inbox_v367r1.py"),
                CONTROL / "sdk.json",
                r.CODE / "src/proworksim_coding/runtime_contract.py",
                r.CODE / "tests/test_inbox_v367r1.py",
            )
        },
    }
    started = [[e["task"], e["arm"]] for e in history() if e["event"] == "generate"]
    config = dict(
        parent,
        profile="v367r2",
        files=files,
        started=started,
        parent=r.digest(source),
        reference="Original 24 slots, same seed and resources. Unstarted slots plus one isolated recovery per documented parent reply/attachment drift only. Retain failed usage separately. No score-based selection.",
    )
    print(eligible(config))
    r.write(PLAN, config)


def merged(plan, selected):
    root = P.WORK / "combined"
    interruptions = []
    for iid, arm in plan["jobs"]:
        here = [iid, arm] in selected
        parent = BASE / "generation" / arm / iid
        if here and [iid, arm] in plan["started"]:
            interruptions.append(dict(task=iid, arm=arm, **r.read(parent / "interruption.json")))
        for section in ("generation", "scores"):
            dest = root / section / arm / iid
            source = (P.WORK if here else BASE) / section / arm / iid
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(source, target_is_directory=True)
    return root, interruptions


def available(units):
    # v367 stopped admitting new work and can only release cards.
    busy = r.active_parent_cards(BASE, "v367")
    capacity = max(0, 5 - len(units) - len(busy))
    return [i for i in r.admit(units) if i not in busy][:capacity]


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if len(plan["jobs"]) != 24 or set(map(tuple, plan["jobs"])) != {
        (iid, k) for iid in plan["tasks"] for k in ("S", "F3", "D0", "D1")
    }:
        raise ValueError("outside authorized panel")
    r.configure("v367r2", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    for root, files in ((r.CODE, plan["files"]), (r.CACHE / "src/asyncode-sdk", plan["sdk_files"])):
        for name, h in files.items():
            if r.digest(root / name) != h:
                raise ValueError(name)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=r.LIFE)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != P.WORK.resolve():
            raise RuntimeError("wrong socket")
        return r.serve("v353", *args, probe_timeout=60)
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        selected = eligible(plan)

        def additional():
            jobs = [job for job in eligible(plan) if job not in selected]
            selected.extend(jobs)
            return jobs

        P.queue(
            dict(plan, jobs=selected),
            additional_jobs=additional,
            admission=available,
            capacity_check=r.capacity,
            lifetime=r.LIFE - 300,
            max_cards=plan["max_cards"],
        )
        from measure_v363 import summarize

        root, interrupted = merged(plan, selected)
        metrics = summarize(root, dict(plan, tasks=[]), publish=True)
        metrics["prior_interruptions"] = interrupted
        metrics["r1_jobs"] = selected
        metrics["all_tokens_including_prior"] = sum(
            x["all_tokens"] for x in metrics["summary"].values()
        ) + sum(x["tokens"] for x in interrupted)
        metrics["paired"] = {}
        by = {(row["instance"], row["arm"]): row["success"] for row in metrics["rows"]}
        from collections import Counter

        for other in ("D0", "S", "F3"):
            counts = Counter()
            for iid in plan["tasks"]:
                a, b = by[iid, "D1"], by[iid, other]
                counts[
                    "unknown" if None in (a, b) else "win" if a > b else "loss" if a < b else "tie"
                ] += 1
            metrics["paired"]["D1_vs_" + other] = counts
        r.write(P.WORK / "metrics.json", metrics)
        return
    if op == "scorecheck":
        return print(r.scorer().RUN)
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("outside manifest")
    if op == "score":
        return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=r.CODE / plan["panel"])
    if op != "generate":
        raise ValueError(op)
    if Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if [iid, arm] not in eligible(plan):
        raise ValueError("Ineligible restart")
    generate(plan, iid, arm, slot)


if __name__ == "__main__":
    main(*sys.argv[1:])
