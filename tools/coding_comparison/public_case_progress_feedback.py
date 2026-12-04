"""Present authenticated partial public results to the issuing member independently of report pagination."""

from hashlib import sha256
import json
from pathlib import Path
from prepare_initial_panel_v266 import read, save


def member_message(actor, source, tree, diagnostics, *, provenance):
    matches = [
        v
        for v in diagnostics
        if isinstance(v, dict)
        and v.get("kind") == "completed_named_tests_before_group_timeout"
        and v.get("actor_id") == actor
        and v.get("source_reference") == source
        and v.get("candidate_tree") == tree
        and v.get("full_group_status") == "timed_out"
        and v.get("remaining_status") == "unobserved"
        and v.get("nodes")
    ]
    if len(matches) != 1:
        return None
    nodes = sorted(matches[0]["nodes"].items())
    msg = dict(
        partial_public_test=dict(
            source=source,
            candidate_tree=tree,
            provenance=provenance,
            group_result="timed_out",
            completed=dict(nodes[:16]),
            total_completed=len(nodes),
            remaining="unobserved",
            scope="Only completed named tests have a result. The whole selection timed out.",
        )
    )
    return {"role": "user", "content": json.dumps(msg, ensure_ascii=False, separators=(",", ":"))}


def with_progress(parent):
    class Observer(parent):
        def attach(self, w, rt, row, ep, signals, public_task):
            super().attach(w, rt, row, ep, signals, public_task)
            self.progress_rt, self.progress_ep, self.progress_sent = rt, Path(ep), {}

        def observe(self, outcome, facts):
            result = super().observe(outcome, facts)
            decision = outcome.get("decision") or {}
            val = (outcome.get("response") or {}).get("result") or {}
            if decision.get("action") not in {"run_tests", "run_patch_review_tests"} or not val.get(
                "executed"
            ):
                return result
            files = sorted((self.progress_ep / "public-test-rpc").glob("*/response.json"))
            if not files:
                return result
            f = files[-1]
            if f.parent.name in self.progress_sent:
                return result
            raw = read(f)
            ex = raw["execution"]
            actor = outcome["worker_id"]
            if (
                not ex.get("timed_out")
                or ex["actor_id"] != actor
                or ex["input_tree_sha256"] != (val.get("versioned_test") or {}).get("tree_hash")
            ):
                return result
            msg = member_message(
                actor,
                ex["source_reference"],
                ex["input_tree_sha256"],
                raw.get("verification_diagnostics", []),
                provenance="your native public test invocation",
            )
            if msg:
                self.progress_rt.policies[actor].conversation.send_message(msg["content"])
                self.progress_sent[f.parent.name] = dict(
                    actor=actor,
                    tree=ex["input_tree_sha256"],
                    payload_sha256=sha256(msg["content"].encode()).hexdigest(),
                )
                save(self.progress_ep / "completed-public-case-messages.json", self.progress_sent)
            return result

    return Observer
