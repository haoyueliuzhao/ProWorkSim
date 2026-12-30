"""Repair one interrupted batch using its archived outputs, never re-query either decision."""

import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v374 import ART, PLAN, P, r, slots

IID, ARM = "django__django-12304", "F-37402"
ORIGINAL = r.DATA / "runs/local-v374"
SOURCE = ORIGINAL / "generation" / ARM / IID
OUT = ART.parent / "local-v374-recovery"
NAME = "v374r1"
IPC = r.DATA / "runs/q74r"
LIFE = 14400
ANCHOR = "a8ae3a812da73f57d301443c47a9ad821a2eae294c347391131d0cbfb024f3bd"
RESPONSES = {
    "A": "fd2df303f3244b8cdaf490b7aae56cc5d3fa4ba4d577ab56c4eb6f67d79c999d",
    "B": "c65da2154d17476104d4cae546b19cde69b5f50e1a8fdc33e0d55ec2778de238",
}


def inventory():
    assert r.digest(SOURCE / "inflight.json") == ANCHOR
    assert not (SOURCE / "terminal.json").exists() and not (SOURCE / "boundary.json").exists()
    assert "does not have a commit checked out" in (SOURCE / "A.log").read_text()
    p = r.read(SOURCE / "inflight.json")
    prefix = {
        i for e in p["timeline"]["events"] if e["event_type"] == "action" for i in e["requests"]
    }
    last = {}
    sent = {}
    for f in SOURCE.glob("calls/*/*/response.json"):
        x = r.read(f)
        uid = x["id"]
        assert uid not in sent
        sent[uid] = x["usage"]["total_tokens"]
        if uid not in prefix:
            m = f.parents[1].name
            assert m not in last and r.digest(f) == RESPONSES[m]
            assert x["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "terminal"
            last[m] = f
    assert set(last) == set(RESPONSES) and prefix <= sent.keys()
    assert sum(sent[i] for i in prefix) == 5000000 - p["remaining"]
    assert sum(sent.values()) == r.read(SOURCE / "interruption.json")["tokens"] == 2235058
    return last, sent


class Replay(r.Local):
    def __init__(self, socket, dry, folder):
        super().__init__(socket, folder, seed=37402)
        self.delivery_guard = True
        self.pending, self.original = inventory()
        self.replayed = {}
        self.dry = dry

    def __call__(self, m, wire):
        if m not in self.pending:
            assert not self.dry and not self.pending
            return super().__call__(m, wire)
        f = self.pending[m]
        expected = r.read(f.with_name("request.json"))
        observed = json.loads(json.dumps({k: wire[k] for k in ["messages", "tools"]}))
        for k in ("messages", "tools"):
            if observed[k] != expected[k]:
                raise ValueError((m, k, len(observed[k]), len(expected[k])))
        assert expected["chat_template_kwargs"] == dict(enable_thinking=True)
        assert (
            expected["seed"] == self.seed
            and expected["model"] == self.model
            and expected["tool_choice"] == wire.get("tool_choice", "auto")
        )
        x = r.read(f)
        with self.lock:
            self.used += self.original[x["id"]]
            self.replayed[m] = x["id"]
            del self.pending[m]
            if self.dry:
                (self.folder / "pause_at_boundary").touch()
        return x


def play(folder, socket=None):
    from proworksim_coding import pool

    public = dict(r.base.public_task(ART / "panel.json", IID), gap_assignment=True)
    model = Replay(socket, socket is None, folder)
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        root = Path(tmp)
        shutil.copyfile(SOURCE / "inflight.json", root / "boundary.json")
        (root / "patches").symlink_to(SOURCE / "patches")
        saved = pool.take_boundary(root, public, "F3", model)
    start = time.monotonic()
    try:
        term = pool.run(public, "F3", model, folder, boundary=saved)
    except pool.Paused:
        assert model.dry and not model.pending and model.used == 2235058
        after = r.read(folder / "boundary.json")
        steps = [
            e
            for e in after["timeline"]["events"][len(saved["timeline"]["events"]) :]
            if e["event_type"] == "action"
        ]
        assert sorted(i for e in steps for i in e["requests"]) == sorted(model.replayed.values())
        assert len(steps) == 2 and all(e.get("exit_codes") == [0] for e in steps)
        assert after["timeline"]["current"] == saved["timeline"]["current"]
        assert after["remaining"] == 5000000 - model.used
        return dict(
            task=IID,
            arm=ARM,
            source=ANCHOR,
            replayed=model.replayed,
            usage_already_counted=model.used,
            remaining=after["remaining"],
            live_calls=0,
            status={e["actor"]: e.get("exit_codes") for e in steps},
            unchanged_trees=True,
        )
    assert not model.dry and not model.pending and term["tokens"] == model.used <= model.budget
    for p in (SOURCE / "calls").glob("*/*"):
        shutil.copytree(p, folder / "calls" / p.parent.name / p.name)
    for p in (SOURCE / "patches").glob("*.diff"):
        dest = folder / "patches" / p.name
        if not dest.exists():
            shutil.copyfile(p, dest)
        else:
            assert r.digest(dest) == r.digest(p)
    usage = [r.read(p) for p in folder.glob("calls/*/*/response.json")]
    assert len({x["id"] for x in usage}) == len(usage)
    assert sum(x["usage"]["total_tokens"] for x in usage) == model.used
    r.write(
        folder / "arm.json",
        dict(
            group="F",
            seed=37402,
            logical=model.used,
            resumed_seconds=time.monotonic() - start,
            prior=sum(model.original.values()),
            replayed=model.replayed,
        ),
    )


def identity():
    p = r.read(PLAN)
    assert (
        [IID, ARM] in p["jobs"] and p["team_tokens"] == 5000000 and p["model"] == "Qwen/Qwen3.5-9B"
    )
    changes = {k: r.digest(r.CODE / k) for k, h in p["files"].items() if r.digest(r.CODE / k) != h}
    assert set(changes) == {
        "src/proworksim_coding/worker.py",
        "src/proworksim_coding/continuation.py",
    }
    for k, h in p["sdk_files"].items():
        assert r.digest(r.CACHE / "src/asyncode-sdk" / k) == h
    last, usage = inventory()
    return dict(
        parent=r.digest(PLAN),
        interrupted=ANCHOR,
        changes=changes,
        runner=r.digest(HERE),
        jobs=[[IID, ARM]],
        replies=RESPONSES,
        inputs={m: r.digest(f.with_name("request.json")) for m, f in last.items()},
        prefix_calls=len(usage),
        prefix_tokens=sum(usage.values()),
        budget=p["team_tokens"],
    )


def main(op, *args):
    assert os.getuid()
    os.umask(0o077)
    r.configure(NAME, HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    if op == "control":
        out = identity()
        with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
            report = play(Path(tmp) / "trial")
        print(report)
        OUT.mkdir(exist_ok=True)
        assert not (OUT / "plan.json").exists()
        r.write(OUT / "plan.json", dict(**out, control=report))
        return
    plan = r.read(OUT / "plan.json")
    if op in ("launch", "generate", "score"):
        assert identity() == {k: v for k, v in plan.items() if k != "control"}
    if op == "launch":
        assert not P.WORK.exists() and not IPC.exists() and plan["control"]["unchanged_trees"]
        assert (
            r.read(ORIGINAL / "summary.json")
            and not (ORIGINAL / "scores" / ARM / IID / "score.json").exists()
        )
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=LIFE)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        return r.serve("v353", *args, probe_timeout=60)
    if op in ("queue", "generate") and Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        return P.queue(
            plan, admission=slots, capacity_check=r.capacity, lifetime=LIFE - 300, max_cards=1
        )
    iid, arm, slot = args
    assert (iid, arm) == (IID, ARM)
    if op == "score":
        return r.scorer().score(IID, ARM, P.LABEL, P.LABEL, frozen_panel=ART / "panel.json")
    assert op == "generate"
    return play(P.WORK / "generation" / ARM / IID, P.WORK / f"runtime-Q-{slot}/inference.sock")


if __name__ == "__main__":
    main(*sys.argv[1:])
