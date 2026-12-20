"""Materialize new step-boundary checkpoints from archived, unscored prefixes only."""

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from proworksim_coding.actor import Actor, public_task
from proworksim_coding.coordination import view
from proworksim_coding.model import DEFAULT_MODEL

PANEL = ROOT / "artifacts/local-v339/panel.json"
SAVE = ROOT / "runs/v340-checkpoints"
ART = ROOT / "artifacts/local-v340"
# No score or later output is read by the decision builder.
POINTS = {
    "B1": ("django__django-11848", "K", 8, "normal progress"),
    "B2": ("sphinx-doc__sphinx-9602", "K", 13, "uncovered independent check after generic finish"),
    "B3": ("django__django-11400", "K", 5, "pending finding"),
    "B4": ("sympy__sympy-18763", "O", 28, "parallel candidates not integrated"),
    "B5": ("matplotlib__matplotlib-26113", "K", 53, "late validation claim on different tree"),
    "B6": ("scikit-learn__scikit-learn-14141", "O", 8, "overlapping edits"),
    "B7": ("django__django-11400", "O", 30, "no route from producer to waiting verification"),
    "B8": (
        "django__django-11400",
        "O",
        55,
        "integrator inspecting final diff while verifier just received patch",
    ),
}


def history(key):
    iid, arm, cut, _ = POINTS[key]
    home = ROOT / "runs/local-v339" / "generation" / arm / iid
    if (ROOT / "runs/local-v339r1" / "generation" / arm / iid / "events.jsonl").exists():
        home = ROOT / "runs/local-v339r1" / "generation" / arm / iid
    events = []
    with (home / "events.jsonl").open() as f:
        for line in f:
            e = json.loads(line)
            if e["cycle"] > cut:
                break
            events.append(e)
    assert events[-1]["cycle"] == cut and not any(
        e["kind"] in ("export", "organization") and e["cycle"] == cut for e in events
    )
    return public_task(PANEL, iid), home, events


def attachment(home, e):
    if not e.get("digest"):
        return e
    raw = (home / "patches" / (e["digest"] + ".diff")).read_bytes()
    assert sha256(raw).hexdigest() == e["digest"]
    return dict(e, patch=base64.b64encode(raw).decode())


def restore(actor, state):
    actor.send({"restore": state})
    receipt = actor.read(120)
    assert receipt == dict(restored=state["candidate"]["tree"], events=len(state["events"]))


def replay(key, m):
    task, home, events = history(key)
    dest = SAVE / key / (m + ".json")
    if dest.exists():
        return
    needed = {
        i for e in events if e.get("member") == m and e["kind"] == "step" for i in e["responses"]
    }
    answers = {}
    for path in (home / "calls" / m).glob("*/response.json"):
        r = json.loads(path.read_bytes())
        if r["id"] in needed:
            answers[r["id"]] = r
    assert set(answers) == needed
    folder = dest.parent / os.urandom(5).hex()
    folder.mkdir(parents=True)
    actor = Actor(task, m, True, folder, DEFAULT_MODEL)
    mail = {}
    note = None
    differences = []
    try:
        for e in events:
            if e["kind"] == "start":
                plan = e["plan"]
            if e["kind"] in ("organization", "availability"):
                plan = e["active_plan"]
            if e["kind"] == "share" and e["recipient"] == m:
                mail[e["id"]] = attachment(home, e)
            if e.get("member") != m:
                continue
            if e["kind"] == "independent":
                note = e.get("note")
            if e["kind"] == "dispatch":
                route = view(plan, m, e["version"], task["requirements"], POINTS[key][1] == "O")
                req = dict(
                    peers=route["direct"],
                    routing=route,
                    mail=[mail[i] for i in e["queued"]],
                    integrator=plan["integrator"],
                    private_note=note,
                )
                note = None
            if e["kind"] != "step":
                continue
            sequence = iter(e["responses"])

            def playback(member, wire):
                answer = answers[next(sequence)]
                # Relocate only the SDK's randomized drop directory inside this private replica.
                paths = re.findall(r"/tmp/pws-share-[a-z0-9_]+", json.dumps(wire["messages"]))
                if paths:
                    answer = json.loads(
                        re.sub(r"/tmp/pws-share-[a-z0-9_]+", paths[-1], json.dumps(answer))
                    )
                return answer

            got = actor.turn(req, playback)
            for field in ("before", "after", "status", "responses", "received"):
                if got[field] != e[field]:
                    raise ValueError((key, m, e["cycle"], field, got[field], e[field]))
            if got["actions"] != e["actions"]:
                differences.append(e["cycle"])
        actor.send({"save_point": True})
        state = actor.read(120)["state"]
        assert state["candidate"]["tree"] == got["after"]
    finally:
        actor.close()
    # Re-open in an empty isolated session to test SDK event deserialization.
    check = folder / "check"
    check.mkdir()
    actor = Actor(task, m, True, check, DEFAULT_MODEL)
    try:
        restore(actor, state)
    finally:
        actor.close()
    with dest.open("x") as f:
        json.dump(dict(state=state, action_differences=differences), f)
    print(key, m, len(state["events"]), differences, flush=True)


def active_events(events):
    plan = events[0]["plan"]
    for e in events:
        if e.get("active_plan"):
            plan = e["active_plan"]
    return [p["member"] for p in plan["team"]]


def project(task, events):
    from proworksim_coding.temporal import Timeline
    from collections import Counter

    counts = Counter(
        (e["cycle"], e["author"])
        for e in events
        if e["kind"] == "share" and e["mode"] == "explicit"
    )
    t = Timeline(task)
    for e in events:
        t.clock = e["time"]
        if e["kind"] == "start" and e["plan"]:
            t.graph(e["plan"], e["version"])
        if e["kind"] in ("organization", "availability") and e["version"] != t.graph_version:
            t.graph(e["active_plan"], e["version"])
            t.closed.update(e.get("closed", []))
            t.suspended = set(e.get("paused", []))
        if e["kind"] == "step":
            t.step(dict(e, sent=counts[e["cycle"], e["member"]]))
        if e["kind"] == "share":
            t.send(e)
    return t


def load_point(key):
    task, _, events = history(key)
    return project(task, events), 5_000_000 - events[-1]["used"]


if __name__ == "__main__":
    os.umask(0o077)
    selected = sys.argv[1:] or list(POINTS)
    errors = []
    with ThreadPoolExecutor(6) as pool:
        todo = {
            pool.submit(replay, k, m): (k, m)
            for k in selected
            for m in active_events(history(k)[2])
        }
        for f in as_completed(todo):
            try:
                f.result()
            except Exception as exc:
                print(todo[f], repr(exc), flush=True)
                errors.append(f)
    if errors:
        errors[0].result()
