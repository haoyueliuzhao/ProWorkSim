"""Present usable object IDs to all treatments using the current managed world's own records."""

from . import software_evidence_v262 as base
from .software_context_builder_v230 import identity
from .software_fixed_organization_clone_v131 import clone_function


def handles(tools, patches, orders, products):
    for tool in tools:
        fn = tool["function"]
        props = fn["parameters"]["properties"]
        if fn["name"] == "read_file" and "patch_id" in props:
            if patches:
                props["patch_id"]["enum"] = sorted(patches)
            else:
                props.pop("patch_id")
        if fn["name"] == "send_message":
            for key, field, ids in [
                ("work_product", "order", orders),
                ("adoption", "product", products),
            ]:
                if key not in props:
                    continue
                if ids:
                    props[key]["properties"][field]["enum"] = sorted(ids)
                else:
                    props.pop(key)


def worker_view(raw, actor, role, version, history, world, runtime):
    shown, meta = base.worker_view(raw, actor, role, version, history, world, runtime)
    if role == "worker":
        audit = world.audit_state()
        orders = [
            k
            for k, v in audit["patch_journal"].items()
            if v.get("status") == "CHANGE" and v.get("expected", {}).get("producer") == actor
        ]
        products = [k for k, v in audit.get("products", {}).items() if v.get("receiver") == actor]
        handles(shown["tools"], world._software()["patches"], orders, products)
        meta["shown_wire"] = identity(shown)
    return shown, meta


class Execution(base.Execution):
    __init__ = clone_function(
        base.Execution.__init__, {**base.Execution.__init__.__globals__, "worker_view": worker_view}
    )
