"""Resume the interrupted v273.2 identities by replaying their exact settled provider responses."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import fcntl
import json
import shutil
import sqlite3
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.storage import digest, json_bytes
import run_repaired_admission_v273_2 as campaign
import run_organization_gate_v273 as gate
import initial_budget_v266 as cash
import run_managed_coding as managed
from run_offline_scorer_v096 import launch_spec

ART = campaign.ART / "interruption"
DEST = campaign.GEN / "recovery"
PLAN = ART / "inventory.json"
OWNER_LABEL = "proworksim.v20333.owner"


def sha(p):
    return sha256(Path(p).read_bytes()).hexdigest()


@contextmanager
def inactive_lock(task):
    with (campaign.GEN / task / "gate.lock").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def freeze():
    if PLAN.exists():
        return read(PLAN)
    protocol = read(campaign.PLAN)
    cases = {}
    with sqlite3.connect("file:" + str(ROOT / protocol["ledger"]) + "?mode=ro", uri=True) as book:
        for task in protocol["cases"]:
            with inactive_lock(task):
                ep = campaign.GEN / task / "episode"
                if (ep / "boundary.json").exists() or (ep / "result.json").exists():
                    raise ValueError("A completed candidate cannot be resumed")
                captures = {
                    p.parent.name: p
                    for kind in ("api", "osa-api")
                    for p in (ep / kind).glob("*/request.json")
                }
                tape = []
                billed = book.execute(
                    "select id,status,tokens,amount from calls where task=? and arm=? order by rowid",
                    (task, campaign.ARM),
                ).fetchall()
                for rid, status, n, cost in billed:
                    if status != "settled":
                        raise ValueError("Unreconciled provider attempt: " + status)
                    key = rid.rsplit(":", 1)[-1]
                    p = captures.pop(key)
                    a = read(p)
                    response = p.with_name("response.json")
                    u = read(p.with_name("usage.json"))
                    if (
                        a["physical_id"] != rid
                        or read(response)["usage"]["total_tokens"] != n
                        or u["total_tokens"] != n
                        or u["peak_cost_nanoyuan"] != cost
                    ):
                        raise ValueError("Provider and cash record disagree")
                    tape.append(
                        dict(
                            id=key,
                            path=str(p.relative_to(ROOT)),
                            kind=p.parent.parent.name,
                            request_hash=sha(p),
                            response_hash=sha(response),
                            usage_hash=sha(p.with_name("usage.json")),
                            tokens=n,
                        )
                    )
                if captures:
                    raise ValueError("Unmatched captured dispatch")
                tests = []
                for d in sorted((ep / "public-test-rpc").glob("*/request.json")):
                    q = read(d)
                    resp = d.with_name("response.json")
                    if q["call_index"] != len(tests) + 1:
                        raise ValueError("Missing public execution")
                    if resp.is_file() and read(resp)["execution"].get(
                        "managed_request_sha256"
                    ) != digest(json_bytes(q)):
                        raise ValueError("Original test request mismatch")
                    tests.append(
                        dict(
                            index=q["call_index"],
                            path=str(d.relative_to(ROOT)),
                            request_hash=sha(d),
                            response_hash=sha(resp) if resp.is_file() else None,
                        )
                    )
                if not tests or any(not t["response_hash"] for t in tests[:-1]):
                    raise ValueError("Invalid historical test ordering")
                with (ep / "runtime/experience.jsonl").open() as f:
                    op = next(
                        v
                        for line in f
                        if (v := json.loads(line))["kind"] == "organization_work_opportunity_v049"
                    )
                rid = op["payload"]["opportunity_id"].split("-")[2]
                uuid.UUID(hex=rid)
                world = ep / "prepared/world/control/state.json"
                cut = read(ep / "engineering-start.json")["cut"]
                cases[task] = dict(
                    episode=str(ep.relative_to(ROOT)),
                    runtime_id=rid,
                    tape=tape,
                    tests=tests,
                    tree_at_interrupt=sha(world),
                    initial_cut=cut,
                    world_event_count=len(read(world)["software_events"]),
                    deadline=read(ROOT / tests[0]["path"])["hard_deadline_monotonic"],
                    settled_tokens=sum(t["tokens"] for t in tape),
                )
    data = dict(
        cases=cases,
        arm=campaign.ARM,
        same_slot=True,
        cash=protocol["ledger"],
        protocol_sha256=sha(campaign.PLAN),
        policy="All 138 settled worker/strategy responses are reused only on exact role, request identity, model-visible wire and frozen data. Finished public tests return their original attested receipts. Interrupted public tests run normally. Continue under original team limits and monotonic deadline. Never resample a paid prefix.",
    )
    save(PLAN, data)
    return data


def cleanup():
    import docker

    client = docker.DockerClient(
        base_url="unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")
    )
    records = []
    try:
        for task, spec in read(PLAN)["cases"].items():
            with inactive_lock(task):
                root = ROOT / spec["episode"] / "actor"
                for f in sorted(root.rglob("created.json")):
                    src = read(f)
                    intent = read(f.with_name("create-intent.json"))
                    if not (
                        intent["owner"] == src["owner"]
                        and intent["name"] == "pws-v20333-" + src["owner"]
                    ):
                        raise ValueError("Owner mismatch")
                    try:
                        obj = client.containers.get(src["id"])
                    except docker.errors.NotFound:
                        state = "already_removed"
                    else:
                        if (
                            obj.id != src["id"]
                            or obj.name != intent["name"]
                            or obj.labels.get(OWNER_LABEL) != src["owner"]
                            or obj.attrs["HostConfig"]["NetworkMode"] != "none"
                            or obj.attrs["HostConfig"].get("Binds")
                        ):
                            raise ValueError("Container not owned by this interrupted run")
                        if obj.status == "running":
                            obj.stop(timeout=8)
                        obj.remove(force=False, v=True)
                        state = "removed_from_interrupted_run"
                    records.append(dict(task=task, object=src["id"], status=state))
    finally:
        client.close()
    save(ART / "actor-cleanup.json", dict(objects=records))


def divergence(expected, actual, path=""):
    if type(expected) is not type(actual):
        return path + ":type"
    if isinstance(actual, dict):
        if expected.keys() != actual.keys():
            return path + ":keys(" + str(sorted(expected.keys() ^ actual.keys()))[:180] + ")"
        for k in actual:
            delta = divergence(expected[k], actual[k], path + "/" + str(k))
            if delta:
                return delta
    elif isinstance(actual, list):
        if len(expected) != len(actual):
            return path + ":length(" + str(len(expected)) + "," + str(len(actual)) + ")"
        for i, (a, b) in enumerate(zip(expected, actual)):
            delta = divergence(a, b, path + "/" + str(i))
            if delta:
                return delta
    elif expected != actual:
        if isinstance(actual, str):
            n = next(
                (i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
                min(len(expected), len(actual)),
            )
            return path + f":char({n})"
        return path + ":value"
    return None


class Replay:
    def __init__(self, task, base, spec):
        self.task, self.base, self.spec = task, base, spec
        self.position = 0
        self.permitted = False
        self.failed = None
        self.w = None
        self.tape = spec["tape"]
        self.prefix = ROOT / spec["episode"]
        self.test_tape = {r["index"]: r for r in spec["tests"] if r["response_hash"]}
        self.deadline = spec["deadline"]
        self.actor = None

    def mismatch(self, problem, detail=None):
        self.failed = problem
        save(
            self.base / "replay-mismatch.json",
            dict(task=self.task, position=self.position, problem=problem, detail=detail),
        )
        raise ValueError(problem)

    def backend(self, folder, meter, slot, counter, transport, names, **kwargs):
        delegate = managed.runtime.first.M.Backend(
            folder, meter, slot, counter, transport, names, **kwargs
        )

        def post(route, payload):
            if route != "/chat/completions":
                return delegate.post(route, payload)
            if self.failed:
                raise ValueError(self.failed)
            if self.position < len(self.tape):
                item = self.tape[self.position]
                p = ROOT / item["path"]
                original = read(p)["payload"]
                if (
                    folder.name != item["kind"]
                    or sha(p) != item["request_hash"]
                    or sha(p.with_name("response.json")) != item["response_hash"]
                ):
                    self.mismatch("Historical provider object mismatch")
                fields = ("team_slot_id", "member_id", "usage_id", "request_id", "wire")
                observed = json.loads(json.dumps({k: payload[k] for k in fields}))
                expected = {k: original[k] for k in fields}
                err = divergence(expected, observed)
                if err:
                    # Request already exists in the private experiment tree. Save private reproducer only.
                    save(
                        self.base / "mismatch-private.json",
                        dict(expected=str(p.relative_to(ROOT)), actual=observed),
                    )
                    self.mismatch("Provider input differs before any new dispatch", err)
                link = folder / item["id"]
                if not link.exists():
                    link.symlink_to(p.parent, target_is_directory=True)
                self.position += 1
                save(
                    self.base / "replay-status.json",
                    dict(
                        verified=self.position,
                        total=len(self.tape),
                        additional_dispatch_allowed=False,
                    ),
                )
                return read(p.with_name("response.json"))
            if not self.permitted:
                self.verify_frontier()
            return delegate.post(route, payload)

        return SimpleNamespace(post=post)

    def verify_frontier(self):
        orig = read(self.prefix / "prepared/world/control/state.json")["software_events"]
        if sha(self.prefix / "prepared/world/control/state.json") != self.spec["tree_at_interrupt"]:
            self.mismatch("Original world changed since inventory")
        live = self.w.state["software_events"]
        cut = self.spec["initial_cut"]
        prior = orig[cut:]
        # A frozen runner may append a final observation without having committed an action. Verify its
        # whole durable event prefix before allowing a future model request; any tail is the recorded last response.
        if len(live) < len(orig):
            self.mismatch("Replayed business world is behind")
        for off, (a, b) in enumerate(zip(prior, live[cut:])):
            err = divergence(a, b)
            if err:
                self.mismatch(
                    "Previously recorded world event differs", dict(index=cut + off, path=err)
                )
        if len(self.read_tests) != len(self.test_tape):
            self.mismatch("Public-test feedback missing at recovery frontier")
        save(
            self.base / "verified-frontier.json",
            dict(
                task=self.task,
                paid_responses=self.position,
                previously_charged=self.spec["settled_tokens"],
                verified_native_events=len(prior),
                additional_events_after_last_paid_response=len(live) - len(orig),
                original_public_tests_replayed=len(self.read_tests),
                original_absolute_deadline=self.deadline,
                new_provider_calls_before_frontier=0,
            ),
        )
        self.permitted = True

    def bindings(self):
        self.read_tests = set()

        class RecoveryActor(managed.ComparedActor):
            def __init__(actor, *args, **kwargs):
                kwargs["resume_test_calls"] = len(self.test_tape)
                super().__init__(*args, **kwargs)
                self.actor = actor

            def test(actor, *, files, entry_metadata, request):
                n = request["call_index"]
                if n in self.test_tape:
                    t = self.test_tape[n]
                    p = ROOT / t["path"]
                    if (
                        sha(p) != t["request_hash"]
                        or sha(p.with_name("response.json")) != t["response_hash"]
                        or read(p) != request
                    ):
                        self.mismatch(
                            "Cached public observation not bound to this exact request", n
                        )
                    if (
                        actor.world.scheduled_member != request["actor_id"]
                        or request["actor_id"] not in actor.world.live_members()
                    ):
                        self.mismatch("Public test issued by different member")
                    self.read_tests.add(n)
                    return read(p.with_name("response.json"))
                if n <= len(self.spec["tests"]):
                    old = ROOT / self.spec["tests"][n - 1]["path"]
                    if read(old) != request:
                        self.mismatch("Interrupted test does not match", n)
                return super().test(files=files, entry_metadata=entry_metadata, request=request)

            def start(actor):
                obj = super().start()
                # Carry over the original per-episode public comparison budget for this same run.
                for f in (self.prefix / "actor/baseline-comparisons").glob("*/*.json"):
                    dest = actor.folder / "baseline-comparisons" / f.parent.name / f.name
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    shutil.copyfile(f, dest)
                return obj

        def fixed_deadline(**kw):
            deadline = managed.runtime.first.M.DispatchDeadline(**kw)
            deadline.hard_at = self.deadline
            deadline.started = self.deadline - deadline.hard_seconds
            deadline.soft_at = deadline.started + deadline.soft_seconds
            return deadline

        mod = SimpleNamespace(
            **{
                **vars(managed.runtime.first.M),
                "Backend": self.backend,
                "DispatchDeadline": fixed_deadline,
            }
        )
        first = SimpleNamespace(**{**vars(managed.runtime.first), "M": mod})
        runtime = SimpleNamespace(**{**vars(managed.runtime), "first": first})
        return clone_function(
            managed.generate, {**vars(managed), "ComparedActor": RecoveryActor, "runtime": runtime}
        )


@contextmanager
def original_sdk_identities(prefix):
    """Restore only the local SDK tool class names and conversation IDs visible to history condensation."""
    from proworksim.harness_sdk import HarnessWorker

    identities = {}
    for base in sorted(
        (prefix / "runtime/sdk-conversations").glob("*/conversations/*/base_state.json")
    ):
        actor = base.parents[2].name
        config = read(base)
        tools = config["agent"]["tools"]
        prefixes = {t["name"].split("_")[1] for t in tools}
        if len(prefixes) != 1 or actor in identities:
            raise ValueError("Ambiguous historical SDK registration")
        nonce = uuid.UUID(hex=next(iter(prefixes)))
        if any(t["name"] != f"pws_{nonce.hex}_{i}" for i, t in enumerate(tools)):
            raise ValueError("Invalid archived tool namespace")
        identities[actor] = (nonce, uuid.UUID(hex=base.parent.name))
    original = HarnessWorker.__init__

    def bind(worker, role_id, *args, **kwargs):
        if role_id not in identities:
            return original(worker, role_id, *args, **kwargs)
        nonce, cid = identities[role_id]

        def conversation(*a, **kw):
            return original.__globals__["Conversation"](*a, **kw, conversation_id=cid)

        constructor = clone_function(
            original,
            {
                **original.__globals__,
                "uuid": SimpleNamespace(uuid4=lambda: nonce),
                "Conversation": conversation,
            },
        )
        return constructor(worker, role_id, *args, **kwargs)

    try:
        HarnessWorker.__init__ = bind
        yield
    finally:
        HarnessWorker.__init__ = original


def worker(task, revision):
    frozen = read(campaign.PLAN)
    if any(sha(ROOT / f) != v for f, v in frozen["code"].items()):
        raise ValueError("Frozen execution treatment changed")
    spec = read(PLAN)["cases"][task]
    base = DEST / revision / task
    base.mkdir(parents=True, exist_ok=True)
    rec = ART / "continuations" / (task + ".json")
    if rec.exists():
        return
    with inactive_lock(task), (base / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sqlite3.connect("file:" + str(ROOT / frozen["ledger"]) + "?mode=ro", uri=True) as db:
            rows = db.execute(
                "select status,count(*),sum(tokens) from calls where task=? and arm=? group by status",
                (task, campaign.ARM),
            ).fetchall()
        if rows != [("settled", len(spec["tape"]), spec["settled_tokens"])]:
            raise ValueError("Paid frontier changed; never recreate a charged call")
        spec_case = frozen["cases"][task]
        runner = Replay(task, base, spec)
        generate = runner.bindings()
        clone = clone_function(gate.clone_business_world, {**vars(gate), "GEN": DEST})

        class Gate(managed.Observer):
            def attach(self, w, rt, row, out, signals, public_task):
                cut = clone(w, rt, spec_case)
                rt.run_id = spec["runtime_id"]
                runner.w = w
                super().attach(w, rt, row, out, signals, public_task)
                save(out / "engineering-start.json", read(runner.prefix / "engineering-start.json"))
                if cut != spec["initial_cut"]:
                    raise ValueError("Different native starting world")
                for member in rt.labels:
                    rt.policies[member].conversation.send_message(
                        "This is an independent engineering continuation from an existing project world. The workspace and public project receipts are present; this is a new private session. "
                        + spec_case["public_brief"]
                    )

        meter = cash.Meter(
            spec_case["row"],
            campaign.ARM,
            frozen["team_tokens"],
            path=ROOT / frozen["ledger"],
            cash_limit=frozen["cash_ceiling_nanoyuan"],
            version=frozen["revision"],
        )
        with original_sdk_identities(runner.prefix):
            generate(
                spec_case["row"],
                base / "episode",
                meter,
                dynamic=True,
                mode="O2",
                observer_type=Gate,
            )
        result = read(base / "episode/result.json")
        paid = cash.usage(task, campaign.ARM, path=ROOT / frozen["ledger"])
        decision = dict(
            task=task,
            episode=str((base / "episode").relative_to(ROOT)),
            original_episode=spec["episode"],
            status=result["status"],
            termination=result.get("termination"),
            error=result.get("error"),
            replayed=runner.position,
            original_paid_calls=len(spec["tape"]),
            usage=paid,
            shared_slot=meter.slot,
        )
        if (
            result["status"] == "closed"
            and runner.permitted
            and result["logical_tokens"] == paid["settled"]["tokens"]
        ):
            save(rec, decision)
            return
        save(base / "recovery-diagnostic.json", decision)
        raise RuntimeError(
            "Incomplete authenticated resume: " + str(result.get("error") or runner.failed)
        )


def run(revision, selected):
    inventory = read(PLAN)

    def launch(task):
        cmd, env = launch_spec([str(Path(__file__).resolve()), "worker", revision, task])
        scratch = DEST / "scratch"
        scratch.mkdir(parents=True, exist_ok=True)
        env["TMPDIR"] = str(scratch)
        target = DEST / revision / (task + ".log")
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("ab") as f:
            return subprocess.run(cmd, env=env, stdout=f, stderr=f).returncode

    with ThreadPoolExecutor(3) as pool:
        status = {}
        tasks = selected or list(inventory["cases"])
        if not set(tasks) <= inventory["cases"].keys() or len(tasks) != len(set(tasks)):
            raise ValueError("Unknown or duplicated continuation")
        jobs = {pool.submit(launch, t): t for t in tasks}
        for future in as_completed(jobs):
            status[jobs[future]] = future.result()
            save(DEST / revision / "status.json", status)
    if any(status.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["freeze"]:
        freeze()
    elif args == ["cleanup"]:
        cleanup()
    elif args[:1] == ["worker"]:
        worker(args[2], args[1])
    elif args[:1] == ["run"]:
        run(args[1], args[2:])
