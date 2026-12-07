"""Shared follow-up workflow. The historical Astropy fork still uses v301."""

from . import software_candidate_finish as previous
from . import software_delivery_steps as delivery
from .software_context_builder_v230 import identity

SIGNER = previous.SIGNER
VERSION = "candidate-finish-v302"
TOOL = previous.TOOL
PREFIX = "Current integration candidate: "


class World(previous.World):
    completion_contract = VERSION

    def _message_link(self, tid, actor, peer):
        if tid == "work_root" and tid in self.dynamic()["work"]:
            return actor != peer and {actor, peer} <= self.available_workers()
        return super()._message_link(tid, actor, peer)


class Runtime(previous.Runtime):
    def delivery_window(self, budget):
        if self.prepared.world.protocol()["terminal"]:
            return None
        bounds = delivery.request_bounds(budget)
        signer = bounds.get(SIGNER, previous.contract.CALL_BOUND)
        largest = max(
            (
                bounds.get(m, previous.contract.CALL_BOUND)
                for m in self.prepared.world.available_workers()
            ),
            default=signer,
        )
        if (
            budget["available_tokens"] <= signer + largest
            and SIGNER in self.prepared.world.available_workers()
            and SIGNER not in self.stopped
            and SIGNER not in self.work_ended
        ):
            return SIGNER, signer
        return None


class Profile(previous.Profile):
    runtime_type = Runtime


def install(prepared, owner):
    world = previous.install(prepared, owner)
    world.__class__ = World
    owner.membership_profile = Profile(True)
    return world


def present(wire, summary, remaining):
    checks = summary["public_checks_on_current_version"]
    card = {
        "current_version": summary["source_reference"],
        "changed_paths": summary["changed_paths"],
        "conflicts": summary["recorded_conflicts"],
        "published_peer_patches_outside_tree": summary["published_peer_patches_outside_tree"],
        "recent_checks_on_this_version": [
            {
                k: r.get(k)
                for k in (
                    "test_sequence",
                    "selection",
                    "execution_status",
                    "returncode",
                    "counts",
                    "failed_examples",
                    "semantic_status",
                )
            }
            for r in checks
        ],
        "remaining_team_tokens": remaining,
        "decision": "Submit the current tree with submit_integration({}), or pursue a concrete unresolved risk. "
        "Test receipts are already recorded. Passing checks only cover the behaviors exercised. "
        "Separate competing interpretations with a public example if it would change the fix.",
    }
    wire["messages"][-1] = dict(role="user", content=previous.contract.compact(card))
    # Only passive, optional test annotation is hidden in the closing view.
    # Evidence delivery, version review, repairs and submission remain available.
    wire["tools"] = [t for t in wire["tools"] if t["function"]["name"] != "record_public_check"]


def worker_view(raw, actor, role, version, history, world, runtime):
    import json

    shown, meta = previous.worker_view(raw, actor, role, version, history, world, runtime)
    if role == "worker" and actor == SIGNER:
        budget = runtime.team_budget.snapshot()
        if runtime.delivery_window(budget):
            content = shown["messages"][-1]["content"]
            if not content.startswith(PREFIX):
                raise ValueError("Missing signer candidate view")
            present(shown, json.loads(content[len(PREFIX) :]), budget["available_tokens"])
            meta["receipt_based_finish_view"] = True
    meta.update(work_contract_revision=VERSION, shown_wire=identity(shown))
    return shown, meta


class Execution(previous.Execution):
    __init__ = previous.contract.clone_function(
        previous.Execution.__init__,
        {**previous.Execution.__init__.__globals__, "worker_view": worker_view},
    )
