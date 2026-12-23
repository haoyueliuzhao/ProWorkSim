"""Reconstruct the single interrupted worker using recorded calls, never resample its prefix."""

# ruff: noqa: E402
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v3569 import (
    pilot,
    base,
    DATA,
    CODE,
    Local,
    configure,
    execute,
    read,
    write,
    digest,
    serve,
    capacity,
    admission,
    CACHE,
    PANEL,
)
from diagnose_v35611 import IID, OLD, snapshot
from check_v35611 import task

ART = CODE / "artifacts/local-v35611"
PROFILE = "v356r11c"
IPC = DATA / "runs/v611c"
PLAN = ART / "continuation.json"
LIFE = 10800


def records():
    files = sorted(OLD.glob("calls/A/*/response.json"), key=lambda f: f.stat().st_mtime_ns)
    requests = [
        rid
        for e in read(OLD / "timeline.json")
        if e["event_type"] == "action"
        for rid in e["requests"]
    ]
    assert len(files) == 59 and requests == [read(f)["id"] for f in files[:-1]]
    return files


def tree(wire):
    if not wire.get("tools"):
        return None
    data = wire["messages"][-2]["content"]
    assert data.startswith("LOCAL WORKSPACE\n")
    return json.loads(data.split("\n", 1)[1])["checkout_tree"]


def freeze():
    p = read(ART / "protocol.json")
    last, _ = snapshot()
    files = records()
    assert not PLAN.exists() and not (OLD / "terminal.json").exists()
    prefix = sum(read(f)["usage"]["total_tokens"] for f in files)
    assert prefix == read(OLD / "interruption.json")["tokens"]
    assert tree(read(files[-1].with_name("request.json"))) == last["project_version"]
    changes = [k for k, v in p["files"].items() if digest(CODE / k) != v]
    assert changes == ["src/proworksim_coding/actor.py"], changes
    pinned = {
        str(f.relative_to(CODE)): digest(f)
        for f in (
            HERE,
            HERE.with_name("diagnose_v35611.py"),
            ART / "protocol.json",
            CODE / changes[0],
        )
    }
    write(
        PLAN,
        dict(
            jobs=[[IID, "S"]],
            profile=PROFILE,
            seed=p["seed"],
            model=p["model"],
            team_tokens=p["team_tokens"],
            replayed_calls=len(files),
            charged_prefix=prefix,
            available=p["team_tokens"] - prefix,
            tree=last["project_version"],
            files=pinned,
            records=[
                dict(request=digest(f.with_name("request.json")), response=digest(f)) for f in files
            ],
            scope="One reconstructed continuation. Re-execute archived actions and summary, bound implicit Django parallelism. Require original trees and tool surface. Keep main panel and separate snapshot diagnostic unchanged. No prefix resampling or diagnostic input.",
        ),
    )


class Replay(Local):
    def __init__(self, path, folder, p):
        super().__init__(path, folder, p["team_tokens"], p["model"], p["seed"])
        self.fit_history = True
        self.transport_profile = PROFILE
        self.p = p
        self.cursor = 0
        self.files = records()

    def __call__(self, member, wire):
        if member != "A":
            raise ValueError("single owner only")
        if self.cursor < len(self.files):
            path = self.files[self.cursor]
            req = path.with_name("request.json")
            hashes = self.p["records"][self.cursor]
            if digest(req) != hashes["request"] or digest(path) != hashes["response"]:
                raise ValueError("original record changed")
            old = read(req)
            if old.get("tools") != wire.get("tools") or tree(old) != tree(wire):
                raise ValueError(f"wire mismatch at {self.cursor + 1}")
            response = read(path)
            self.used += response["usage"]["total_tokens"]
            self.cursor += 1
            return response
        if not (self.folder / "boundary.json").exists():
            if self.used != self.p["charged_prefix"] or tree(wire) != self.p["tree"]:
                raise ValueError("wrong continuation boundary")
            write(
                self.folder / "boundary.json",
                dict(
                    records=self.cursor,
                    tree=tree(wire),
                    remaining=self.remaining,
                    charged=self.used,
                ),
            )
        return super().__call__(member, wire)


def main(op, *args):
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("ordinary primary checkout only")
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    p = read(PLAN)
    parent = read(ART / "protocol.json")
    for name, h in (parent["files"] | p["files"]).items():
        if digest(CODE / name) != h:
            raise ValueError(name)
    for name, h in parent["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFE)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            return pilot.queue(
                p,
                admission=lambda u: admission(u)[:1] if not u else [],
                capacity_check=capacity,
                lifetime=LIFE - 300,
            )
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        return serve("v353", *args, probe_timeout=60)
    iid, k, slot = args
    assert [iid, k] == [IID, "S"]
    if op == "score":
        return base.scorer().score(iid, k, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    if op != "generate":
        raise ValueError(op)
    d = pilot.WORK / "generation" / k / iid
    m = Replay(pilot.WORK / f"runtime-Q-{slot}/inference.sock", d, p)
    start = time.monotonic()
    try:
        term, _ = execute(dict(task(iid, k), run_id=f"{PROFILE}/S/{iid}"), "S", m, d)
        assert (d / "boundary.json").exists() and term["tokens"] == m.used <= p["team_tokens"]
    finally:
        if d.exists():
            write(
                d / "arm.json",
                dict(
                    seed=p["seed"],
                    seconds=time.monotonic() - start,
                    logical=m.used,
                    replayed=m.cursor,
                    additional=max(0, m.used - p["charged_prefix"]),
                ),
            )


if __name__ == "__main__":
    main(*sys.argv[1:])
