"""Opt-in member presentation. Original observations and all tool receipts stay in the executor."""

from hashlib import sha256
from functools import partial
from .software_context_builder_v230 import compact, identity, object_text
from .software_organization_graph_reference_execution import graph_checked_context
from .software_organization_v232 import Endpoint, OrganizationExecution
from .software_fixed_organization_clone_v131 import clone_function

MARKER = "_v117_same_input_static_fields"
HASHES = ("base_state_version", "state_version", "snapshot_version")
SCOPE = frozenset(
    """fixed_organization member_availability team_model_budget member_limits
organization_protocol dynamic_organization actor_delivery_checklist delivery_readiness delivery_status
current_version_test_coverage workspace_reference transfer_offers""".split()
)
# Keep the package, verification and version transitions a successor needs, even in older turns.
TRACK = {
    "dynamic_organization": (
        "work",
        "active_work",
        "collaboration",
        "active_organization",
        "joint_offers",
        "review_views",
    ),
    "delivery_status": (
        "source_reference",
        "public_test_passed",
        "public_test_sequence",
        "legal_delivery_id",
        "next_explicit_action",
        "designated_delivery_member",
    ),
    "delivery_readiness": ("gaps", "ready_to_submit"),
}


def present(raw, base, actor, mode):
    if mode not in ("audit", "view", "tools"):
        raise ValueError("Unknown work-view condition")
    messages = list(base["messages"])
    records = {}
    sidecar = {}
    for i, (source, msg) in enumerate(zip(raw["messages"], messages, strict=True)):
        if msg["role"] != "user":
            continue
        original = object_text(source.get("content")) or {}
        obs = original.get("observation")
        if not isinstance(obs, dict):
            continue
        if obs.get("actor_id") != actor:
            return base, {"fallback": "actor mismatch"}
        d = object_text(msg["content"])
        metadata = {}
        marker = d.get(MARKER)
        if marker is not None:
            j = marker["anchor_message_index"]
            if not (
                type(j) is int
                and i < j < len(messages)
                and sha256(raw["messages"][j]["content"].encode()).hexdigest()
                == marker["anchor_content_sha256"]
            ):
                return base, {"fallback": "unavailable static anchor"}
            metadata[MARKER] = d.pop(MARKER)
            d["static_fields_from_observation"] = j
        for container, fields in (("root", d), ("delta", d.get("observation_delta", {}))):
            metadata[container] = {k: fields.pop(k) for k in HASHES if k in fields}
        sidecar[i] = metadata
        records[i] = obs, d
    if records and mode == "view":
        last = max(records)
        available = {t["function"]["name"] for t in base["tools"]}
        if "work_history_read" not in available or MARKER in sidecar[last]:
            return base, {"fallback": "missing current anchor or recall"}
        prev = {}
        for i, (obs, d) in records.items():
            history = obs.get("personal_workbench", {})
            entry = history.get("observed_history_entries")
            if history.get("owner_role") != actor or type(entry) is not int or entry < 1:
                return base, {"fallback": "missing member history identity"}
            fields = d["observation"] if "observation" in d else d["observation_delta"]["changed"]
            for k in SCOPE:
                fields.pop(k, None)
            if "observation_delta" in d:
                delta = d["observation_delta"]
                delta["removed"] = [k for k in delta["removed"] if k not in SCOPE]
            if i == last:
                # Materialize the current nodes directly from the authorized observation, independent of old anchors.
                d["current_work_view"] = {k: obs[k] for k in sorted(SCOPE) if k in obs}
            else:
                state = {
                    k: {f: obs[k][f] for f in fs if f in obs[k]}
                    for k, fs in TRACK.items()
                    if isinstance(obs.get(k), dict)
                }
                state.update(
                    {
                        k: obs[k]
                        for k in (
                            "current_version_test_coverage",
                            "actor_delivery_checklist",
                            "transfer_offers",
                        )
                        if k in obs
                    }
                )
                changes = {
                    k: v
                    for k, v in state.items()
                    if k not in prev or compact(v) != compact(prev[k])
                }
                d["prior_work"] = {
                    "work_history_read": {"entry_id": entry - 1},
                    "changes": changes,
                    "removed": sorted(prev.keys() - state.keys()),
                }
                prev = state
    for i, (_, d) in records.items():
        messages[i] = {**messages[i], "content": compact(d)}
    shown = {**base, "messages": messages}
    if mode == "tools":
        # Independent description-only ablation on the graph-reference baseline.
        shown = {**base, "tools": short_tools(base["tools"])}
        sidecar = {}
    return shown, {
        "mode": mode,
        "audit_by_message": sidecar,
        "source": identity(base),
        "shown": identity(shown),
    }


DESCRIPTIONS = {
    "begin_work": (
        "Owner selects a leaf package for actual code changes. Dependencies must have locally completed, exact adopted patches. Reading and negotiation remain possible while blocked.",
        "Owner selects a leaf to edit. Dependencies need locally completed, exact adopted patches. Blocked members may read and negotiate.",
    ),
    "work_history_read": (
        "Recall one exact entry from your own observed history. This does not query the world or establish current applicability.",
        "Read one exact private history entry; recall does not query or validate current state.",
    ),
    "work_history_search": (
        "Search only observations and real tool returns previously seen by this worker. Results are bounded excerpts; use work_history_read for the exact original record. Recall is not a new world read.",
        "Search your own past observations and tool returns. Excerpts only; work_history_read returns the original. Recall is historical.",
    ),
    "work_todo": (
        "Maintain your own task checklist. Marking a todo done does not complete any business work.",
        "Private checklist; marking done does not complete project work.",
    ),
    "work_note": (
        "Store your own private working note, or delete it with an empty text. It is not a world fact, read receipt, handoff or approval.",
        "Private note; empty text deletes. No world fact, read receipt, handoff or approval.",
    ),
    "search_file": (
        "Search one UTF-8 file literally; at most20 matches with bounded previews. Continue with next_cursor.",
        "Literal UTF-8 search; ≤20 bounded previews. Continue with next_cursor.",
    ),
}


def short_tools(tools):
    result = []
    for tool in tools:
        f = tool["function"]
        pair = DESCRIPTIONS.get(f["name"])
        result.append(
            {**tool, "function": {**f, "description": pair[1]}}
            if pair and f.get("description") == pair[0]
            else tool
        )
    return result


def worker_context(raw, actor, role, version, history=(), *, mode):
    base, manifest = graph_checked_context(raw, actor, role, version, history)
    if role != "worker":
        return base, manifest
    shown, receipt = present(raw, base, actor, mode)
    manifest["work_view"] = receipt
    manifest["shown_wire"] = identity(shown)
    manifest["schema_hash"] = identity(shown.get("tools", []))
    for item, msg in zip(manifest["items"], shown["messages"]):
        item["shown_hash"] = identity(msg)
    return shown, manifest


class WorkViewExecution(OrganizationExecution):
    def __init__(self, backend, *args, mode="view", **kwargs):
        super().__init__(backend, *args, **kwargs)
        self.worker = Endpoint(backend, self)
        fn = clone_function(
            Endpoint.post,
            {**Endpoint.post.__globals__, "checked_context": partial(worker_context, mode=mode)},
        )
        self.worker.post = fn.__get__(self.worker)
