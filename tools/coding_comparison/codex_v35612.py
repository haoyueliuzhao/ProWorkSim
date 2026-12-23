"""Fourth arm. Local Qwen workers, live Codex choices on the existing OSA wire only."""

# ruff: noqa: E402
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4
from jsonschema import Draft7Validator

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v3569 import (
    Local,
    base,
    pilot,
    configure,
    serve,
    admission,
    capacity,
    execute,
    read,
    write,
    digest,
    CODE,
    DATA,
    CACHE,
    PANEL,
)
from check_v35611 import task as dynamic

PROFILE = "v356r12c"
ROOT = DATA / "runs/local-v356r12"
IPC = DATA / "runs/v612c"
BOX = IPC / "decisions"
ART = CODE / "artifacts/local-v35612"
PLAN = ART / "codex.json"
PARENT = ART / "protocol.json"
LIFE = 86400


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    parent = read(PARENT)
    ids = [iid for iid, k in parent["jobs"] if k == "D"]
    assert len(ids) == len(set(ids)) == 8
    plan = dict(
        parent,
        profile=PROFILE,
        jobs=[[i, "C"] for i in ids],
        arms={
            "C": "All D worker and controller contracts, except that live Codex selects the policy tool."
        },
        smoke="Reuses the v356.12 SDK and Qwen worker acceptance. Separate scripted policy exchange check.",
        primary="C minus D correct deliveries on all common scored tasks. Compare C vs S and F secondarily. Keep all attempts; no best-of.",
        comparison="One new run per same historical development task. Same seed, Qwen A/B, timing, validation, evidence and submission. No worker directions. History known to Codex; not blinded.",
        intervention="At each existing OSA call, send the same wire to the current Codex session. No official scores, cross-arm transcripts or private worker thoughts added. Human-readable audit reasons never sent to workers. No implicit fallback selection.",
        budget_accounting="Local worker usage plus Qwen chat-tokenized decision input and Qwen tokenization of the compact visible operation JSON. This is a proxy, not actual Codex usage. Report separately, including decision wait time.",
        availability="Wait for parent to drain. Across both queues at most four active local replicas. No parent code or service changes.",
        source=digest(HERE),
        parent=digest(PARENT),
    )
    write(PLAN, plan)


def validate(wire, name, args):
    specs = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}
    if name not in specs:
        raise ValueError("not offered")
    Draft7Validator(specs[name]).validate(args)


def pending(box):
    for p in sorted(box.glob("*/request.json"), key=lambda q: q.stat().st_mtime):
        if not (p.parent / "choice.json").exists() and not (p.parent / "expired").exists():
            yield p.parent


def decide(box, key, name, args):
    matches = [d for d in pending(box) if d.name.startswith(key)]
    if len(matches) != 1 or len(key) < 8:
        raise ValueError("stale or ambiguous request")
    d = matches[0]
    item = read(d / "request.json")
    validate(item["wire"], name, args)
    data = dict(id=d.name, request_sha256=digest(d / "request.json"), operation=name, args=args)
    tmp = d / (uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    os.link(tmp, d / "choice.json")
    tmp.unlink()
    print(key, name)


def inbox(box, timeout):
    stop = time.monotonic() + timeout
    while True:
        waiting = list(pending(box))
        if (
            waiting
            or time.monotonic() >= stop
            or (DATA / ("runs/local-" + PROFILE) / "summary.json").exists()
        ):
            break
        time.sleep(2)
    for d in waiting:
        item = read(d / "request.json")
        wire = item["wire"]
        print(d.name[:12], item["task"], [f["function"]["name"] for f in wire["tools"]])
        print(wire["messages"][1]["content"])
        if len(wire["messages"]) > 2:
            print(wire["messages"][-1]["content"])
    if not waiting:
        print("No pending decision")


class Live(Local):
    def __init__(self, path, folder, plan, iid, box=BOX):
        super().__init__(path, folder, plan["team_tokens"], plan["model"], plan["seed"])
        self.iid = iid
        self.box = box
        self.fit_history = True
        self.transport_profile = PROFILE

    def __call__(self, member, wire):
        if member != "OSA":
            return super().__call__(member, wire)
        key = uuid4().hex
        folder = self.folder / "calls" / member / key
        folder.mkdir(parents=True)
        prompt = dict(
            model=self.model,
            messages=wire["messages"],
            tools=wire["tools"],
            chat_template_kwargs={"enable_thinking": True},
        )
        tokens = self.post("/tokenize", prompt)["count"]
        limit = wire["max_tokens"]
        with self.lock:
            if tokens + limit + 64 + self.delivery_floor > self.remaining:
                return dict(stop=True)
            self.held += tokens + limit
        charge = 0
        try:
            write(folder / "request.json", wire)
            d = self.box / key
            d.mkdir(mode=0o700)
            start = time.monotonic()
            write(d / "request.json", dict(task=self.iid, wire=wire))
            while not (d / "choice.json").exists():
                if time.monotonic() - start > 3600:
                    (d / "expired").touch()
                    raise TimeoutError("live review unavailable; no automatic substitute")
                time.sleep(0.75)
            choice = read(d / "choice.json")
            if choice["id"] != key or choice["request_sha256"] != digest(d / "request.json"):
                raise ValueError("request changed")
            name, args = choice["operation"], choice["args"]
            validate(wire, name, args)
            payload = json.dumps(
                {"name": name, "arguments": args}, ensure_ascii=False, separators=(",", ":")
            )
            n = self.post(
                "/tokenize", dict(model=self.model, prompt=payload, add_special_tokens=False)
            )["count"]
            if not 0 < n <= limit:
                raise ValueError("visible decision exceeds token limit")
            charge = tokens + n
            call = dict(
                id="call_" + key,
                type="function",
                function=dict(name=name, arguments=json.dumps(args, ensure_ascii=False)),
            )
            usage = dict(prompt_tokens=tokens, completion_tokens=n, total_tokens=charge)
            result = dict(
                id="codex_" + key,
                model="codex-session",
                usage=usage,
                usage_kind="qwen_visible_proxy",
                choices=[
                    dict(
                        finish_reason="tool_calls",
                        message=dict(role="assistant", content=None, tool_calls=[call]),
                    )
                ],
            )
            write(folder / "response.json", result)
            write(
                folder / "decision.json",
                dict(
                    **choice,
                    task=self.iid,
                    wait_seconds=round(time.monotonic() - start, 2),
                    proxy=usage,
                ),
            )
            return result
        finally:
            with self.lock:
                self.held -= tokens + limit
                self.used += charge
                self.lock.notify_all()


def available(units):
    # The parent no longer admits servers once every primary cell is dispatched.
    events = [
        json.loads(s)
        for s in (ROOT / "progress.jsonl").read_text().splitlines(keepends=True)
        if s.endswith("\n")
    ]
    if (
        sum(e["event"] == "generate" for e in events) < len(read(PARENT)["jobs"])
        and not (ROOT / "summary.json").exists()
    ):
        return []
    active = {e["uid"]: e["card"] for e in events if e["event"] == "loading"}
    for e in events:
        if e["event"] == "released":
            active.pop(e["uid"], None)
    if (ROOT / "summary.json").exists():
        active.clear()
    slots = 4 - len(active) - len(units)
    if slots <= 0:
        return []
    return [i for i in admission(units) if i not in active.values()][:slots]


def main(op, *args):
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("ordinary primary checkout only")
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    if op == "inbox":
        return inbox(BOX, int(args[0]) if args else 0)
    if op == "decide":
        for item in json.loads(sys.stdin.read()):
            decide(BOX, *item)
        return
    p = read(PLAN)
    if digest(HERE) != p["source"] or digest(PARENT) != p["parent"]:
        raise ValueError("changed plan source")
    for k, h in p["files"].items():
        if digest(CODE / k) != h:
            raise ValueError(k)
    for k, h in p["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / k) != h:
            raise ValueError(k)
    if op == "launch":
        BOX.mkdir(parents=True, mode=0o700)
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFE)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            return pilot.queue(p, admission=available, capacity_check=capacity, lifetime=LIFE - 300)
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        return serve("v353", *args, probe_timeout=60)
    if op == "scorecheck":
        return print(base.scorer().RUN)
    iid, k, slot = args
    if [iid, k] not in p["jobs"]:
        raise ValueError("outside roster")
    if op == "score":
        return base.scorer().score(iid, k, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    if op != "generate":
        raise ValueError(op)
    d = pilot.WORK / "generation" / k / iid
    m = Live(pilot.WORK / f"runtime-Q-{slot}/inference.sock", d, p, iid)
    start = time.monotonic()
    try:
        term, _ = execute(dict(dynamic(iid, "D"), run_id=f"{PROFILE}/C/{iid}"), "K", m, d)
        assert term["tokens"] == m.used <= p["team_tokens"]
    finally:
        if d.exists():
            write(
                d / "arm.json",
                dict(group=k, seed=p["seed"], logical=m.used, seconds=time.monotonic() - start),
            )


if __name__ == "__main__":
    main(*sys.argv[1:])
