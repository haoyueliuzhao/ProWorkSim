"""Native incremental receipts and version-linked organization history for the v276 execution path."""

import ast
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, identity, save
from receipt_join_v310_2 import join_progress as finish_case_stream
from proworksim import software_stream_retention_v276 as retention
from proworksim.software_fixed_organization_clone_v131 import clone_function
import run_managed_coding as managed

OBSERVER = ROOT / "tools/public_case_stream_v276.py"
PACKAGE = "/opt/pws-runtime/project/src/proworksim/"
TAIL = b"\nfrom .software_stream_retention_v276 import instrument as _stream_instrument\n_original_retention = retaining_executor\ndef retaining_executor(retention_root, *, binding, root=None):\n    return _stream_instrument(_original_retention, load_base, retention_root, binding=binding, root=root)\n"


def append(f, row):
    with f.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def definition(node, files):
    path, sep, tail = node.partition("::")
    if not sep:
        bits = node.split(".")
        possible = [("/".join(bits[:i]) + ".py", bits[i:]) for i in range(1, len(bits))]
        matches = [(p, k) for p, k in possible if p in files]
        if len(matches) != 1:
            return dict(node=node, assertion_status="dynamic_or_unmapped")
        path, parts = matches[0]
    else:
        parts = [x.partition("[")[0] for x in tail.split("::")]
    if path not in files:
        return dict(node=node, assertion_status="source_unavailable")
    src = files[path]
    try:
        body = ast.parse(src).body
        fn = None
        for part in parts:
            fn = next(
                (
                    x
                    for x in body
                    if isinstance(x, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                    and x.name == part
                ),
                None,
            )
            if fn is None:
                break
            body = fn.body
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return dict(node=node, path=path, assertion_status="dynamic_or_unmapped")
        lines = src.splitlines()
        tests = [
            dict(
                line=n.lineno, expression=" ".join(lines[n.lineno - 1 : n.end_lineno]).strip()[:280]
            )
            for n in ast.walk(fn)
            if isinstance(n, ast.Assert)
            or isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr.startswith("assert")
        ]
        return dict(
            node=node,
            path=path,
            line=fn.lineno,
            definition_sha256=sha256(
                "\n".join(lines[fn.lineno - 1 : fn.end_lineno]).encode()
            ).hexdigest(),
            assertions=tests[:8],
            assertion_count=len(tests),
            assertion_status="source_expression" if tests else "helper_or_fixture_unknown",
        )
    except (SyntaxError, ValueError, RecursionError):
        return dict(node=node, assertion_status="unavailable")


class ChannelLog:
    def __init__(self, original, actor):
        self.original = original
        self.actor = actor
        self.buffer = b""

    def write(self, data):
        self.original.write(data)
        self.buffer += data
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line.startswith(retention.PREFIX):
                self.actor.case_event(json.loads(line[len(retention.PREFIX) :]))

    def flush(self):
        self.original.flush()


def actor_types(command_seconds=None, *, join_progress=finish_case_stream):
    g = managed.Actor.start.__globals__

    def contract(config):
        if command_seconds is not None:
            if not 0 < command_seconds <= config["public_test_entry"]["timeout_seconds"]:
                raise ValueError("Bad qualification command limit")
            config["public_test_entry"]["timeout_seconds"] = command_seconds
        return g["contract_for_actor"](config)

    def upload(container, files):
        ret = PACKAGE + "software_public_test_retention_v203_2_3_r5.py"
        body, mode = files[ret]
        g["upload"](
            container,
            {
                **files,
                ret: (body + TAIL, mode),
                PACKAGE + "software_stream_retention_v276.py": (
                    Path(retention.__file__).read_bytes(),
                    0o444,
                ),
            },
        )

    native_start = clone_function(
        managed.Actor.start, {**g, "contract_for_actor": contract, "upload": upload}
    )

    class StreamActor(managed.Actor):
        @staticmethod
        def public_unittest_observer(base):
            native = managed.Actor.public_unittest_observer(base)
            line = b"value = _record(case, *args, **kwargs)"
            if native.count(line) != 1:
                raise ValueError("Unrecognized unittest callback")
            native = native.replace(
                line,
                line
                + b"\n                    try:\n                        _adapt_emit(identity,case.id(),_outcome)\n                    except Exception:\n                        pass",
            )
            return (
                native
                + b"\n"
                + OBSERVER.read_bytes()
                + b"\n_adapt_prior_sympy=_install_sympy\n_install_sympy=_adapt_sympy\n_adapt_prior_pytest=PytestSessionObserver.pytest_runtest_logreport\nPytestSessionObserver.pytest_runtest_logreport=_adapt_pytest\n"
            )

        def start(self):
            native_start(self)
            self.channel.stderr = ChannelLog(self.channel.stderr, self)
            return self

        def case_event(self, entry):
            fact = entry["fact"]
            b = fact["binding"]
            q = self._test_request
            if (
                b["actor_id"],
                b["candidate_tree_sha256"],
                b["source_reference"],
                b["call_index"],
            ) != (q["actor_id"], q["tree_sha256"], q["source_reference"], q["call_index"]):
                raise ValueError("Progress receipt source differs from dispatched public test")
            if (
                entry["previous"] != self._head
                or fact["seq"] != len(self._cases) + 1
                or entry["head"] != identity([self._head, fact])
            ):
                raise ValueError("Broken case stream sequence")
            self._head = entry["head"]
            record = dict(
                member=q["actor_id"],
                source=q["source_reference"],
                tree=q["tree_sha256"],
                call=q["call_index"],
                selection=q["public_test_selection"],
                node=fact["node"],
                status=fact["status"],
                framework=fact["framework"],
                seq=fact["seq"],
                head=self._head,
                observed=time.time(),
            )
            record["assertion"] = definition(fact["node"], self._files)
            self._cases.append(record)
            append(self.folder / "case-stream.jsonl", record)
            bus = getattr(self, "live_recipient", None)
            if bus:
                bus(record)

        def test(self, *, files, entry_metadata, request):
            self._test_request = request
            self._files = files
            self._head = None
            self._cases = []
            result = super().test(files=files, entry_metadata=entry_metadata, request=request)
            receipt = result["test_evidence"]["retained_journal"]["live_case_stream"]
            if join_progress is not None and receipt["records"] > len(self._cases):
                try:
                    join_progress(self, receipt, request["hard_deadline_monotonic"])
                except Exception as exc:
                    self.fatal_transport = {"type": type(exc).__name__, "message": str(exc)}
                    raise
            if receipt["head"] != self._head or receipt["records"] != len(self._cases):
                raise ValueError("Completed command and live receipt chain disagree")
            proof = dict(
                source=request["source_reference"],
                tree=request["tree_sha256"],
                member=request["actor_id"],
                call=request["call_index"],
                records=len(self._cases),
                head=self._head,
                error=receipt["error"],
                returned=time.time(),
                group_status=result["validation_status"],
            )
            append(self.folder / "case-commands.jsonl", proof)
            return result

    class Compared(managed.ComparedActor, StreamActor):
        _execute_reference = clone_function(
            managed.ComparedActor._execute_reference, {**vars(managed), "Actor": StreamActor}
        )

    return StreamActor, Compared


def audience(w, actor, tree):
    owners = {w._task(k).get("owner") for k in w.dynamic()["work"]}
    eligible = {actor}
    for m in set(w.available_workers()) & owners:
        if m != actor and w._tree_hash(m, w.org_current_identity(m)) == tree:
            eligible.add(m)
    return sorted(eligible)


class Trail:
    def __init__(self, out):
        self.out = Path(out)
        self.graphs = {}
        self.latest = None
        self.pending = {}
        self.public = []
        self.action_refs = []

    def live(self, r):
        command = (r["member"], r["call"], r["tree"])
        items = self.pending.setdefault(command, [])
        recipients = (
            audience(self.world, r["member"], r["tree"]) if not items else items[0]["recipients"]
        )
        msg = dict(
            **r,
            recipients=recipients,
            osa_visibility="member, version, count, verdict and artifact reference only",
            published=time.time(),
        )
        items.append(msg)
        append(self.out / "case-inbox.jsonl", msg)

    def deliver(self, cmd, source):
        matched = self.pending.pop((cmd["member"], cmd["call"], cmd["tree"]), [])
        if not matched:
            return None
        if cmd.get("error") or len(matched) != cmd["records"] or matched[-1]["head"] != cmd["head"]:
            append(self.out / "case-receipt-audit.jsonl", dict(status="unverified", command=cmd))
            return None
        # The detailed index stays in the authorized artifact; named partial evidence is never an overall pass.
        handle = identity([cmd["source"], cmd["tree"], cmd["head"], source])
        summary = dict(
            id=handle,
            issuer=cmd["member"],
            source=cmd["source"],
            tree=cmd["tree"],
            group=cmd["group_status"],
            outcomes=dict(Counter(r["status"] for r in matched)),
            provenance=source,
        )
        self.public.append(summary)
        messages = []
        for m in matched[0]["recipients"]:
            if m not in self.rt.policies:
                continue
            content = dict(
                public_case_receipt=summary,
                completed=[
                    {k: r[k] for k in ("node", "status", "assertion")} for r in matched[:12]
                ],
                total=len(matched),
                selection=matched[0]["selection"],
            )
            encoded = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
            self.rt.policies[m].conversation.send_message(encoded)
            messages.append(dict(member=m, sha256=sha256(encoded.encode()).hexdigest()))
        append(
            self.out / "case-receipt-audit.jsonl",
            dict(
                status="routed",
                summary=summary,
                first_observed=matched[0]["observed"],
                first_published=matched[0]["published"],
                command_returned=cmd["returned"],
                presented_at=time.time(),
                messages=messages,
            ),
        )
        return summary

    def snapshot(self, w, step, reason, evidence=None):
        graph = managed.policy.snapshot(w)
        work = {
            k: {n: v.get(n) for n in ("owner", "scope", "dependencies", "completed", "reviewer")}
            for k, v in graph["work"].items()
        }
        events = w.state.get("software_events", [])
        anchor = dict(
            event_sequence=events[-1].get("sequence", len(events)) if events else 0,
            public_receipts=[x["id"] for x in self.public[-8:]],
        )
        if current := getattr(w, "coordination_candidates", ()):
            anchor["coordination_candidates"] = current
        if last_refusal := getattr(w, "last_public_refusal", None):
            anchor["last_public_refusal"] = last_refusal
        refs = dict(
            project=identity(anchor), obligations=identity(work), organization=identity(graph)
        )
        for kind, body in (("project", anchor), ("obligations", work), ("organization", graph)):
            if refs[kind] not in self.graphs:
                save(
                    self.out / "graph-objects" / (refs[kind] + ".json"), dict(kind=kind, data=body)
                )
                self.graphs[refs[kind]] = True
        append(
            self.out / "graph-history.jsonl",
            dict(
                opportunity=step,
                reason=reason,
                version=graph["version"],
                refs=refs,
                predecessor=self.latest,
                evidence=evidence,
            ),
        )
        self.latest = refs


def observed(parent, trail, *, startup=None):
    class Observer(parent):
        def attach(self, w, rt, task, out, signals, public_task):
            super().attach(w, rt, task, out, signals, public_task)
            trail.world = w
            trail.rt = rt
            trail.snapshot(w, rt.opportunities, "entry")
            if startup:
                startup(w, rt)

        def observe(self, o, facts):
            f = super().observe(o, facts)
            act = (o.get("decision") or {}).get("action")
            val = (o.get("response") or {}).get("result") or {}
            if act in {"run_tests", "run_patch_review_tests"} and val.get("executed"):
                path = trail.out / "actor/case-commands.jsonl"
                if path.exists():
                    cmd = json.loads(path.read_bytes().splitlines()[-1])
                    trail.deliver(cmd, "native member invocation")
            trail.snapshot(
                self.w,
                self.rt.opportunities,
                "worker",
                dict(
                    member=o.get("worker_id"),
                    action=act,
                    tool_call=(o.get("decision") or {}).get("model_tool_call_id"),
                    ok=(o.get("response") or {}).get("ok"),
                ),
            )
            if (
                trail.public
                and not f
                and not self.w.protocol()["terminal"]
                and getattr(self, "last_case_trigger", None) != trail.public[-1]["id"]
            ):
                proof = trail.public[-1]
                self.last_case_trigger = proof["id"]
                if proof["group"] == "timed_out":
                    f = self.fold(
                        dict(
                            type="verification",
                            id=proof["id"],
                            member=proof["issuer"],
                            step=self.rt.opportunities,
                            reason="completed public cases within a timed-out test group",
                        )
                    )
            return f

        def feedback(self, facts, rec, proposal):
            result = super().feedback(facts, rec, proposal)
            trail.snapshot(
                self.w,
                self.rt.opportunities,
                "OSA",
                dict(
                    trigger=facts.get("trigger"),
                    decision_key=rec.get("key"),
                    status=rec.get("status"),
                    initiator=rec.get("disposition_source", "model"),
                    before=rec.get("version_before"),
                    after=rec.get("version_after"),
                    operations=rec.get("completed", []),
                ),
            )
            return result

    return Observer


def runtime_generate(trail, *, seconds=None, team_tokens=None):
    raw, compared = actor_types(seconds)

    class WithInbox(compared):
        def start(self):
            super().start()
            self.live_recipient = trail.live
            return self

    def state(w, rt, facts, arm):
        st = managed.policy.public_state(w, rt, facts, arm)
        if trail.public:
            st["project_graph"]["completed_public_cases"] = trail.public[-4:]
            st["decision_key"] = identity([st["decision_key"], trail.public[-1]["id"]])
        return st

    def assess(st, ask):
        summaries = st["project_graph"].get("completed_public_cases", [])

        def send(wire, phase):
            if summaries:
                wire = deepcopy(wire)
                body = json.loads(wire["messages"][-1]["content"])
                body["completed_public_cases"] = summaries
                wire["messages"][-1]["content"] = json.dumps(
                    body, ensure_ascii=False, separators=(",", ":")
                )
            return ask(wire, phase)

        return managed.policy.assess(st, send)

    policy = SimpleNamespace(**{**vars(managed.policy), "public_state": state, "assess": assess})
    runtime = managed.runtime
    if team_tokens:
        first = SimpleNamespace(**{**vars(runtime.first), "LIMIT": team_tokens})
        runtime = SimpleNamespace(**{**vars(runtime), "first": first})
    return clone_function(
        managed.generate,
        {**vars(managed), "ComparedActor": WithInbox, "runtime": runtime, "policy": policy},
    ), raw
