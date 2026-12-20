"""Replay existing local responses up to the public-test receipt defect, then continue once."""

from collections import defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys
import threading

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v342 import ART, PROTOCOL as PARENT, boundary, digest, dispatch, read, write
from pair_v341 import Local, resume
from proworksim_coding.validation_window import ValidationWindow

PROTOCOL = ART / "recovery.json"
ORIGINAL = ROOT / "runs/local-v342"


def inventory(iid, arm):
    path = ORIGINAL / "generation" / arm / iid
    log = (ORIGINAL / f"{iid}-{arm}-generate.log").read_text()
    assert (
        not (path / "terminal.json").exists()
        and "t.receipts(" in log
        and "ValueError: no tests" in log
    )
    fs = sorted(path.glob("calls/*/*/response.json"), key=lambda f: f.stat().st_mtime_ns)
    out = []
    for f in fs:
        req = f.with_name("request.json")
        r = read(f)
        out.append(
            dict(
                member=f.parents[1].name,
                rid=r["id"],
                path=str(f.parent.relative_to(ROOT)),
                response=digest(f),
                request=digest(req),
                tokens=r["usage"]["total_tokens"],
            )
        )
    assert len(fs) == len(list(path.glob("calls/*/*/request.json")))
    return dict(
        rows=out, timeline=digest(path / "timeline.json"), total=sum(x["tokens"] for x in out)
    )


def batches(events, rows):
    seen = set()
    grouped = {}
    launches = {}
    dispatch = []
    for e in events[next(x["event_id"] for x in events if x["event_type"] == "resume") :]:
        if e["event_type"] == "parallel_during_test":
            dispatch = e["continued"]
        if e["event_type"] == "action":
            stamp = e["event_time"]
            if stamp not in grouped:
                grouped[stamp] = {}
                launches[stamp] = dispatch
                dispatch = []
            grouped[stamp][e["actor"]] = e
            seen.update(e["requests"])
        if e["event_type"] == "assessment":
            seen.add(e["request"])
    steps = [dict(launch=launches[k], complete=v) for k, v in grouped.items()]
    last = {r["member"]: None for r in rows if r["rid"] not in seen and r["member"] != "OSA"}
    assert last
    steps.append(dict(launch=dispatch, complete=last))
    return steps


class Continuation:
    def __init__(self, local, plan, arm, iid, *, dry=False):
        self.live = local
        self.model = local.model
        self.dry = dry
        self.lock = threading.Lock()
        frozen = plan["recovery"][arm]
        assert inventory(iid, arm) == frozen
        t = read(ORIGINAL / "generation" / arm / iid / "timeline.json")
        self.batches = batches(t, frozen["rows"])
        self.calls = defaultdict(deque)
        for r in frozen["rows"]:
            self.calls[r["member"]].append(r)
        self.count = 0

    @property
    def remaining(self):
        return self.live.remaining

    @property
    def used(self):
        return self.live.used

    def __call__(self, m, w):
        with self.lock:
            if self.calls[m]:
                row = self.calls[m].popleft()
                p = ROOT / row["path"]
                old = read(p / "request.json")
                assert bool(old.get("tools")) == bool(w.get("tools"))
                if m != "OSA" and w.get("tools"):

                    def state(q):
                        s = json.loads(q["messages"][-1]["content"].split("\n")[2])
                        return s["current_tree"], s["organization_version"], s["you"], s["direct"]

                    if state(old) != state(w):
                        raise RuntimeError(
                            ("changed model state", row["rid"], state(old), state(w))
                        )
                dest = self.live.folder / "calls" / m / p.name
                dest.mkdir(parents=True)
                for name in ("request.json", "response.json"):
                    shutil.copyfile(p / name, dest / name)
                self.live.used += row["tokens"]
                self.count += 1
                return read(p / "response.json")
            if any(self.calls.values()) or self.batches:
                raise RuntimeError("unexpected model request before replay boundary")
        if self.dry:
            return dict(stop=True)
        return self.live(m, w)


def validate(iid, arm, plan):
    t, left, states, mail, identity = boundary(plan["point"])
    assert identity == plan["identity"]
    t.task["verification"] = True
    with TemporaryDirectory() as tmp:
        f = Path(tmp) / arm
        local = Local(None, f, left, plan["model"], plan["seed"])
        replay = Continuation(local, plan, arm, iid, dry=True)
        ctrl = ValidationWindow(**plan["conditions"][arm])
        resume(t, states, mail, replay, f, coordinator=ctrl)
        assert replay.used == plan["recovery"][arm]["total"]
        passes = [e for e in t.events if e["event_type"] == "verified" and e["event_id"] > 239]
        assert passes
        return dict(
            cached_calls=replay.count,
            charged=replay.used,
            remaining=replay.remaining,
            receipts=passes,
        )


def prepare():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    old = read(PARENT)
    log = [json.loads(x) for x in (ORIGINAL / "progress.jsonl").read_text().splitlines()]
    released = {e["slot"] for e in log if e["event"] == "released"}
    jobs = [[e["task"], e["arm"]] for e in log if e["event"] == "generate_end" and e["rc"]]
    assert jobs and all(
        e["slot"] in released for e in log if e["event"] == "generate_end" and e["rc"]
    )
    exclude = [e["card"] for e in log if e["event"] == "loading" and e["slot"] not in released]
    plan = dict(
        old,
        jobs=jobs,
        run="local-v342r1",
        exclude=exclude,
        recovery={a: inventory(i, a) for i, a in jobs},
    )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as pool:
        futures = {a: pool.submit(validate, i, a, plan) for i, a in jobs}
        plan["rehearsal"] = {a: f.result() for a, f in futures.items()}
    plan["files"] = {k: digest(ROOT / k) for k in old["files"]}
    plan["files"].update({str(p.relative_to(ROOT)): digest(p) for p in (PARENT, HERE)})
    write(PROTOCOL, plan)
    print(plan["rehearsal"])


if __name__ == "__main__":
    dispatch(HERE, "v342r1", PROTOCOL, prepare)
