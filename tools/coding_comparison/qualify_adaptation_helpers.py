"""Single prospective qualification for a verified nested failure in a worker's own public test."""

from copy import deepcopy
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, GEN, ROOT, digest, read, rel, save
import adaptation_runtime as runtime
from close_organization_admission_v273_2 import bundle
from initial_budget_v266 import Meter, usage
from proworksim import software_public_assertion_location as source
from proworksim.software_fixed_organization_clone_v131 import clone_function
import public_example_session as examples
from public_verification_session import bound_input
import run_adaptation_admission_v276 as gate
from trace_adaptation_admission import VersionTrail

DEST = ART / "engineering/helper-qualification"
BASE = GEN / "engineering-helper"
ARM = "osa-v276-1-helper"


def card(ep, path, expected_source, expected_tree):
    raw = read(path)
    ex = raw["execution"]
    if (ex["source_reference"], ex["input_tree_sha256"]) != (expected_source, expected_tree):
        return None
    bound = bound_input(ep, path, None)
    if not bound:
        return None
    view = bound[1]
    files = bundle(ep, expected_source, expected_tree)["files"]
    result = source.helper_location(view, raw, files)
    return (result, view, raw, files) if result else None


def design():
    dest = DEST / "protocol.json"
    if dest.exists():
        return read(dest)
    old = read(gate.PLAN)
    controls = {}
    eligible = {}
    for t in old["cases"]:
        r = read(gate.DEST / "live" / (t + ".json"))
        ep = ROOT / r["episode"]
        lock = read(ep / "closure/terminal-code/lock.json")
        refs = []
        for p in sorted((ep / "public-test-rpc").glob("*/response.json")):
            c = card(ep, p, lock["source_reference"], lock["tree_sha256"])
            if not c:
                continue
            result, view, raw, files = c
            reversed_polarity = deepcopy(view)
            for v in reversed_polarity["cases"]:
                v["original"]["outcome"], v["candidate"]["outcome"] = (
                    v["candidate"]["outcome"],
                    v["original"]["outcome"],
                )
            wrong_version = dict(view, candidate_tree="different")
            truncated = deepcopy(raw)
            truncated["groups"]["public_repository_tests"]["output"] = "public output unavailable"
            assert all(
                source.helper_location(*args, files) is None
                for args in ((reversed_polarity, raw), (wrong_version, raw), (view, truncated))
            )
            refs.append(dict(response=rel(p), sha256=digest(p), evidence=result))
        controls[t] = refs
        if refs and r["termination"] == "budget_boundary_without_delivery":
            eligible[t] = dict(
                old["cases"][t],
                episode=rel(ep),
                source=lock["source_reference"],
                tree=lock["tree_sha256"],
                world_sha256=digest(ep / "prepared/world/control/state.json"),
            )
    if len(eligible) != 1:
        raise ValueError("Scope requires exactly one still-open matched source world")
    p = dict(
        cases=eligible,
        controls=controls,
        account=old["account"],
        cash_limit=old["cash_limit"],
        team_tokens=gate.TEAM,
        command_seconds=old["command_seconds"],
        version=ARM,
        inputs={
            rel(f): digest(f)
            for f in (Path(__file__), Path(source.__file__), gate.PLAN, gate.DEST / "verdict.json")
        },
        criterion="One prospective native continuation of the only still-open world with a verifiable helper failure on its exact current private tree. No additional draw. A same-product red-original/green-candidate public boundary and a passing positive control must actually be authored or run by the worker. Report original R1 and this targeted extension separately. For cases without this failure path the original R1 records stand.",
        safety="No model or judge outcome is used to create the card. Only the issuer sees their own exact-version original/candidate named report, selected assertion, source-verified inner assertion and observed diagnostic. No reference patch or expected answer.",
    )
    save(dest, p)
    return p


def decorate(parent, archived):
    class Located(parent):
        def emit(self, ep, path, actor):
            tree = self.w._tree_hash(actor, self.w.org_current_identity(actor))
            ref = self.w.org_current_identity(actor)
            if not isinstance(ref, dict):
                ref = read(path)["execution"]["source_reference"]
            ex = read(path)["execution"]
            if actor != ex["actor_id"] or tree != ex["input_tree_sha256"]:
                return
            c = card(ep, path, ref, tree)
            if not c:
                return
            data = c[0]
            key = (actor, data["native_receipt"])
            if key in self.presented:
                return
            text = json.dumps(
                dict(public_nested_assertion=data), ensure_ascii=False, separators=(",", ":")
            )
            self.rt.policies[actor].conversation.send_message(text)
            self.presented.add(key)
            runtime.append(
                self.outpath / "nested-assertion.jsonl",
                dict(
                    actor=actor,
                    request=rel(path),
                    tree=tree,
                    wire_sha256=sha256(text.encode()).hexdigest(),
                    evidence=data,
                ),
            )

        def attach(self, w, rt, row, out, signals, public_task):
            super().attach(w, rt, row, out, signals, public_task)
            self.outpath, self.presented = out, set()
            if archived:
                for p in sorted((archived / "public-test-rpc").glob("*/response.json")):
                    actor = read(p)["execution"]["actor_id"]
                    if actor in rt.policies:
                        self.emit(archived, p, actor)

        def observe(self, outcome, facts):
            result = super().observe(outcome, facts)
            if (outcome.get("decision") or {}).get("action") in {
                "run_tests",
                "run_patch_review_tests",
            } and ((outcome.get("response") or {}).get("result") or {}).get("executed"):
                choices = sorted((self.outpath / "public-test-rpc").glob("*/response.json"))
                if choices:
                    self.emit(self.outpath, choices[-1], outcome["worker_id"])
            return result

    return Located


def worker():
    p = design()
    t, spec = next(iter(p["cases"].items()))
    if any(digest(ROOT / f) != h for f, h in p["inputs"].items()):
        raise ValueError("Changed qualification")
    out = BASE / t / "episode"
    out.parent.mkdir(parents=True, exist_ok=True)
    dest = DEST / "live" / (t + ".json")
    with (out.parent / "guard").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if dest.exists():
            return
        if out.exists() or usage(t, ARM, path=ROOT / p["account"]):
            raise ValueError("Reconcile existing attempt before any further action")
        clone = clone_function(
            gate.prior.old.clone_business_world, {**vars(gate.prior.old), "GEN": BASE}
        )

        class Continuation(gate.prior.managed.Observer):
            def attach(self, w, rt, row, ep, signals, public_task):
                cut = clone(w, rt, spec)
                super().attach(w, rt, row, ep, signals, public_task)
                save(
                    ep / "engineering-start.json",
                    dict(
                        task=t,
                        cut=cut,
                        source=spec["source"],
                        tree=spec["tree"],
                        fresh_sessions=True,
                    ),
                )
                for m in rt.labels:
                    rt.policies[m].conversation.send_message(
                        gate.prior.COMMON + spec["public_brief"]
                    )

        archived = ROOT / spec["episode"]
        obs = decorate(examples.with_feedback(Continuation, design=True, source=archived), archived)
        trail = VersionTrail(out)
        fn, _ = runtime.runtime_generate(trail, seconds=p["command_seconds"], team_tokens=gate.TEAM)
        meter = Meter(
            spec["row"],
            ARM,
            gate.TEAM,
            path=ROOT / p["account"],
            cash_limit=p["cash_limit"],
            version=ARM,
        )
        started = time.time()
        fn(
            spec["row"],
            out,
            meter,
            dynamic=True,
            mode="O2",
            observer_type=runtime.observed(obs, trail),
        )
        r = read(out / "result.json")
        save(
            dest,
            dict(
                task=t,
                arm=ARM,
                status=r["status"],
                error=r.get("error"),
                termination=r.get("termination"),
                episode=rel(out),
                usage=usage(t, ARM, path=ROOT / p["account"]),
                wall_seconds=time.time() - started,
            ),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        worker()
