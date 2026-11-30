"""Opt-in worker endpoint. OSA and the history condenser retain their current inputs."""

from .software_context_builder_v230 import identity
from .software_context_v232 import checked_context
from .software_fixed_organization_clone_v131 import clone_function
from .software_graph_context import checked_projection
from .software_organization_v232 import Endpoint, OrganizationExecution


def graph_checked_context(raw, actor, role, graph_version, history=()):
    shown, manifest = checked_context(raw, actor, role, graph_version, history)
    if role == "worker":
        shown, evidence = checked_projection(shown, actor)
        manifest["worker_graph_context"] = evidence
        for item, message in zip(manifest["items"], shown["messages"]):
            item["shown_hash"] = identity(message)
        manifest["shown_wire"] = identity(shown)
    return shown, manifest


class GraphReferenceEndpoint(Endpoint):
    post = clone_function(
        Endpoint.post, {**Endpoint.post.__globals__, "checked_context": graph_checked_context}
    )


class GraphReferenceExecution(OrganizationExecution):
    def __init__(self, backend, *args, **kwargs):
        super().__init__(backend, *args, **kwargs)
        self.worker = GraphReferenceEndpoint(backend, self)
