"""Single live signer on the same v302 workflow and private worktree."""

from . import software_finish_v302 as shared
from .software_context_builder_v230 import identity

organization_id = "S1"
PEER_TOOLS = {
    "send_message",
    "handoff_patch",
    "integrate_patch",
    "offer_transfer",
    "accept_transfer",
    "decline_transfer",
    "open_patch_review",
    "org_review_patch",
    "run_patch_review_tests",
    "review_evidence",
    "adopt_evidence",
}


class Profile(shared.Profile):
    def wire_tools(self):
        # Native S1 has no independent reviewing member.
        return [t for t in super().wire_tools() if t["function"]["name"] != "org_review_patch"]


def install(prepared, owner):
    world = shared.install(prepared, owner)
    if world.live_members() != [shared.SIGNER]:
        raise ValueError("Single condition requires exactly one real member")
    owner.membership_profile = Profile(True)
    owner.adapters[shared.SIGNER].allowed_tool_names = frozenset(
        t["function"]["name"] for t in owner.membership_profile.wire_tools()
    )
    return world


def worker_view(raw, actor, role, version, history, world, runtime):
    shown, meta = shared.worker_view(raw, actor, role, version, history, world, runtime)
    if role == "worker":
        shown["tools"] = [t for t in shown["tools"] if t["function"]["name"] not in PEER_TOOLS]
        shown["messages"].append(
            dict(
                role="user",
                content="You are the sole worker and signer. "
                "Locate, implement and check the public issue yourself; submit your current tree "
                "when ready. No peer review, handoff, or package closure is required.",
            )
        )
        meta.update(shown_wire=identity(shown))
    return shown, meta


class Execution(shared.Execution):
    __init__ = shared.previous.contract.clone_function(
        shared.Execution.__init__,
        {**shared.Execution.__init__.__globals__, "worker_view": worker_view},
    )
