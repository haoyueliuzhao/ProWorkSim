"""Keep retrospective static references stable while retaining their exact request-local audit proof."""

from hashlib import sha256
from .software_benchmark_history_v117 import REFERENCE_KEY, STATIC_PATHS
from .software_context_builder_v230 import compact, identity, object_text

KEY = "static_fields_from_latest_authorized_observation"


def has_path(data, path):
    for part in path.lstrip("/").split("/"):
        if not isinstance(data, dict) or part not in data:
            return False
        data = data[part]
    return True


def restore_marker(content, record):
    obj = object_text(content)
    paths = obj.pop(KEY)
    marker = record["marker"]
    if paths != marker["omitted_equal_paths"]:
        raise ValueError("Historical static reference fields changed")
    items = list(obj.items())
    items.insert(record["position"], (REFERENCE_KEY, marker))
    restored = compact(dict(items))
    if sha256(restored.encode()).hexdigest() != record["prior_content_sha256"]:
        raise ValueError("Historical source reconstruction differs")
    return restored


def stabilize(original, shown, manifest, actor):
    """Only rewrite verified references to the last authorized observation in this very request."""
    snapshots = manifest.get("snapshots", [])
    if not snapshots:
        return
    anchor = snapshots[-1].get("index")
    messages = original["messages"]
    if (
        type(anchor) is not int
        or not 0 <= anchor < len(messages)
        or len(messages) != len(shown["messages"])
    ):
        return
    target = messages[anchor].get("content")
    if not isinstance(target, str):
        return
    source = (object_text(target) or {}).get("observation") or {}
    if (
        not isinstance(source, dict)
        or source.get("actor_id") != actor
        or messages[anchor]["role"] != "user"
    ):
        return
    shown_anchor = object_text(shown["messages"][anchor].get("content")) or {}
    if "observation" not in shown_anchor:
        shown_anchor = {
            **shown_anchor,
            "observation": (shown_anchor.get("observation_delta") or {}).get("changed", {}),
        }
    digest = sha256(target.encode()).hexdigest()
    for i in range(anchor):
        current = shown["messages"][i]
        if current["role"] != "user" or REFERENCE_KEY not in str(current.get("content", "")):
            continue
        data = object_text(current["content"])
        raw = object_text(messages[i].get("content")) or {}
        marker = (data or {}).get(REFERENCE_KEY)
        if (
            not isinstance(marker, dict)
            or marker != raw.get(REFERENCE_KEY)
            or KEY in data
            or (raw.get("observation") or {}).get("actor_id") != actor
            or marker.get("anchor_message_index") != anchor
            or marker.get("anchor_content_sha256") != digest
            or not marker.get("omitted_equal_paths")
            or not isinstance(marker["omitted_equal_paths"], list)
            or not all(
                isinstance(p, str) and p in STATIC_PATHS for p in marker["omitted_equal_paths"]
            )
            or not all(has_path(shown_anchor, p) for p in marker["omitted_equal_paths"])
            or compact(data) != current["content"]
        ):
            continue
        prior = current["content"]
        position = list(data).index(REFERENCE_KEY)
        data.pop(REFERENCE_KEY)
        data[KEY] = marker["omitted_equal_paths"]
        current["content"] = compact(data)
        manifest.setdefault("worker_static_references", []).append(
            dict(
                index=i,
                position=position,
                marker=marker,
                prior_content_sha256=sha256(prior.encode()).hexdigest(),
            )
        )
        manifest["items"][i]["shown_hash"] = identity(current)
