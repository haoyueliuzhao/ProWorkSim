"""Small native team runner. No shared mutable worktree."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack
import base64
from hashlib import sha256
import json
from .actor import Actor
from .independent import analyze, ROLES, HANDOFF
from .strategy import decide, fixed, notice


def store(folder, publication):
    data = base64.b64decode(publication["patch"], validate=True)
    digest = sha256(data).hexdigest()
    if digest != publication["digest"]:
        raise ValueError("Invalid patch digest")
    target = folder / "patches" / (digest + ".diff")
    if not target.exists():
        target.write_bytes(data)
    return data


def run(task, arm, model, folder, *, factory=Actor):
    if arm not in ("S", "K", "I", "D", "K0", "K1"):
        raise ValueError(arm)
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)
    (folder / "patches").mkdir()
    plan = fixed(arm == "S")
    actors = {}
    stopped = set()
    failures = defaultdict(int)
    mail = defaultdict(list)
    last_notice = {}
    public = []
    reports = set()
    sequence = 0
    first = arm == "K1"
    notes = {}
    priority = None
    version = 0

    def log(kind, **fields):
        with (folder / "events.jsonl").open("a") as out:
            print(json.dumps(dict(kind=kind, version=version, used=model.used, **fields)), file=out)

    def update(trigger):
        nonlocal plan, version, priority
        result = decide(model, task, plan, public[-12:], stopped, trigger)
        if result["status"] == "change":
            new = result["plan"]
            active = {p["member"] for p in new["team"]}
            if stopped & active:
                result = dict(
                    status="invalid", reason="Finished sessions cannot be assigned new work"
                )
            else:
                plan = new
                version += 1
                priority = result["priority"]
        log("organization", trigger=trigger, result=result, active_plan=plan)

    log(
        "start",
        task=task["instance_id"],
        arm=arm,
        head=task["actor_head"],
        tree=task["base_tree"],
        plan=plan,
    )
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=4))

        def start(member):
            return factory(task, member, arm != "S", folder, model.model)

        if arm in ("I", "D"):
            update("opening")
        while True:
            active = [p["member"] for p in plan["team"] if p["member"] not in stopped]
            leader = plan["integrator"]
            pending = {m: pool.submit(start, m) for m in active if m not in actors}
            # Collect all successful startups even if a sibling failed, so every
            # container has an owner for cleanup.
            for m, f in pending.items():
                if not f.exception():
                    actors[m] = f.result()
                    stack.callback(actors[m].close)
            for f in pending.values():
                f.result()
            batch = [priority] if priority in active else active
            priority = None
            jobs = {}
            for m in batch:
                briefing = notice(m, plan, task["requirements"], active) if arm != "S" else None
                if arm == "K1":
                    briefing += "\n" + ROLES[m] + " " + HANDOFF
                request = dict(
                    capture=first,
                    private_note=notes.pop(m, None),
                    peers=[p for p in active if p != m],
                    integrator=leader,
                    notice=briefing if last_notice.get(m) != briefing else None,
                    mail=mail.pop(m, []),
                )
                last_notice[m] = briefing
                jobs[m] = pool.submit(actors[m].turn, request, model)
                log("dispatch", member=m, queued=[i["id"] for i in request["mail"]])
            # Do not tear down a sibling while it is still using its own SDK session.
            wait(jobs.values())
            if first:
                # Same barrier as ordinary parallel turns. No outbox was routed yet.
                briefs = {
                    m: pool.submit(
                        analyze, model, task, m, f.result().get("initial_observation", [])
                    )
                    for m, f in jobs.items()
                }
                for m, b in briefs.items():
                    report = b.result()
                    initial = jobs[m].result()
                    log(
                        "independent",
                        member=m,
                        tree=initial["after"],
                        observation=initial.get("initial_observation", []),
                        **report,
                    )
                    if report["status"] == "recorded":
                        notes[m] = report["note"]
                first = False
            trigger = []
            ending = None
            for m, f in jobs.items():
                result = f.result()
                status = result["status"]
                if status not in ("finished", "paused", "stuck", "budget"):
                    raise RuntimeError(status)
                log(
                    "step",
                    member=m,
                    **{
                        k: v
                        for k, v in result.items()
                        if k not in ("outbox", "initial_observation")
                    },
                )
                for action in result["actions"]:
                    if action["tool"] == "terminal" and action["exit_code"] not in (None, -1):
                        failures[m] = failures[m] + 1 if action["exit_code"] else 0
                        if failures[m] == 2:
                            trigger.append("repeated command failure")
                public.append(
                    dict(
                        member=m,
                        status=status,
                        changed=result["before"] != result["after"],
                        tree=result["after"],
                        failed_commands=failures[m],
                    )
                )
                for item in result["outbox"]:
                    recipient = item["recipient"]
                    if recipient not in active or recipient == m:
                        raise ValueError("Invalid recipient")
                    if "patch" in item:
                        store(folder, item)
                    event = dict(
                        author=m,
                        recipient=recipient,
                        message=item["message"],
                        tree=item.get("tree"),
                        digest=item.get("digest"),
                    )
                    fingerprint = sha256(json.dumps(event, sort_keys=True).encode()).hexdigest()
                    sequence += 1
                    message_id = f"F{sequence}" if arm in ("K0", "K1") else fingerprint
                    log(
                        "share",
                        id=message_id,
                        mode=item.get("mode", "explicit"),
                        details=item.get("details", {}),
                        **event,
                    )
                    mail[recipient].append(dict(item, id=message_id, author=m))
                    if fingerprint not in reports:
                        reports.add(fingerprint)
                        public.append(dict(event, message=event["message"][:1500]))
                        trigger.append("member report")
                if status != "paused":
                    stopped.add(m)
                    if m == leader:
                        ending = status
                    else:
                        trigger.append("availability changed")
            if ending:
                candidate = actors[leader].export()
                raw = store(folder, candidate)
                (folder / "prediction.json").write_text(
                    json.dumps(
                        dict(
                            instance_id=task["instance_id"],
                            model_name_or_path="native-" + arm,
                            model_patch=raw.decode("utf-8", "surrogateescape"),
                        )
                    )
                )
                summary = dict(
                    member=leader,
                    termination=ending,
                    finished=ending == "finished",
                    tree=candidate["tree"],
                    digest=candidate["digest"],
                    tokens=model.used,
                    undelivered={k: [i["id"] for i in v] for k, v in mail.items() if v},
                )
                log("export", **summary)
                return summary
            if arm == "D" and trigger:
                update(trigger)
