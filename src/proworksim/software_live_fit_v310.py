"""Live organization fit revision. All decisions use public pre-action facts."""

from types import SimpleNamespace

from . import software_adaptive_team_v309 as prior
from . import software_finish_v302 as finish
from .software_fixed_organization_clone_v131 import clone_function
from .software_organization_fit_v310 import access_route, shadow_guard
from .software_coding_policy import same_duty

DYNAMIC = prior.DYNAMIC
UPDATE = (
    prior.UPDATE
    + """
Only assign verification against the exact assigned package version and a listed access route.
A test on a different workspace is not a verdict. A public report can be useful without a
blocking dependency. Never make producing a candidate wait for evidence requiring that same
candidate. Prefer releasing an unnecessary prerequisite over reassigning blocked work.
Do not switch roles merely to reschedule the same contribution. Allow time to produce and
use a result. Revisit when the actual evidence, recipient, workload or access changes."""
)


class World(finish.World):
    allow_active_release = True

    def _action_change_dependency(self, actor, project_id, task_id, depends_on, operation, reason):
        if operation == "add" and task_id in self.dynamic()["active_work"].values():
            self.org_reject(
                "Cannot block an active package. Exchange evidence without a new prerequisite.",
                "active_downstream",
            )
        return super()._action_change_dependency(
            actor, project_id, task_id, depends_on, operation, reason
        )

    def restored_probe(self, actor, task):
        work = self.dynamic()["work"][task]
        if not work.get("expected_product", "").startswith(
            ("diagnosis:", "verification:", "confirmation:")
        ):
            return False
        if set(work["authors"]) != {actor}:
            return False
        baseline = self._bundle(actor, baseline=True)[2]
        current = self._bundle(actor)[2]
        return all(
            current[k] == baseline[k] for k in ("files", "entry_metadata", "included_patch_ids")
        )

    def _action_complete_evidence(
        self, actor, project_id, task_id, requirements, test_sequence, reason
    ):
        work = self._owned_leaf(actor, task_id)
        authors = list(work["authors"])
        result = super()._action_complete_evidence(
            actor, project_id, task_id, requirements, test_sequence, reason
        )
        if authors:
            # The parent verifies latest executed test, revision, bound scope and passing result.
            # Record transient edits without deleting attribution or certifying a repair.
            self._event_dynamic(
                actor,
                "restored_probe",
                task_id=task_id,
                authors=authors,
                evidence_id=result["evidence_id"],
                test_sequence=test_sequence,
            )
        return result


class Fit(prior.Fit):
    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        result = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if not result:
            return None
        last = getattr(self, "last_sent", None)
        if (
            last
            and not event
            and not observation
            and last["workload"] == result["workload"]
            and set(result["possible_gaps"]) < set(last["possible_gaps"])
        ):
            return None
        self.last_sent = result
        return result


def redundant(graph, ops):
    """Filter bundles which would only restate authority and append a turn."""
    if not any(o["operation"] in {"ROLE", "INTEGRATE", "LINK", "VERIFY"} for o in ops):
        return False
    for op in ops:
        task, member = op.get("task"), op["member"]
        kind = op["operation"]
        if kind == "TURN":
            continue
        if kind in ("ROLE", "INTEGRATE"):
            if not same_duty(graph["roles"], op):
                return False
        elif kind == "LINK":
            if not all(
                [task, a, b] in graph["collaboration"]
                for a, b in ((member, op["peer"]), (op["peer"], member))
            ):
                return False
        elif kind == "VERIFY":
            if graph["work"][task]["reviewer"] != member:
                return False
        else:
            return False
    return True


def binding(state, op):
    task, actor = op["task"], op["member"]
    target = state["project_graph"]["structural_facts"]["owner_versions"][task]
    route = access_route(state, op)
    if route not in {"same_tree", "granted_patch"}:
        raise ValueError("No accessible verification target")
    grant = state["execution_access"][actor]
    ref = target["object_id"] + "/" + target["version_id"]
    patch = None
    if route == "granted_patch":
        patch = next(
            p
            for p in grant["review_patches"]
            if grant["published_versions"].get(p) == ref
            and task in grant["review_grants_by_patch"].get(p, [])
        )
    return dict(
        task=task,
        reviewer=actor,
        route=route,
        target=ref,
        patch=patch,
        own_source=grant["workspace"],
        recipient=state["organization_graph"]["work"][task]["owner"],
    )


def legal_menu(state):
    packet, products, removed = prior.legal_menu(state, package_access=access_route)
    graph = state["organization_graph"]
    for key, choice in list(packet["choices"].items()):
        ops = choice["operations"]
        reason = shadow_guard(state, ops)
        if redundant(graph, ops):
            reason = "no new responsibility, link or verification role"
        if reason:
            removed[key] = reason
            del packet["choices"][key], products[key]
            continue
        targets = [binding(state, o) for o in ops if o["operation"] == "VERIFY"]
        if targets:
            choice["verification_targets"] = targets
    return packet, products, removed


class Strategy(prior.Strategy):
    def __init__(self, dynamic):
        super().__init__(dynamic)
        self.targets = {}
        self.world = None

    assess = clone_function(
        prior.Strategy.assess, {**vars(prior), "legal_menu": legal_menu, "UPDATE": UPDATE}
    )
    _activate = clone_function(prior.Strategy.apply, {**vars(prior), "legal_menu": legal_menu})

    def apply(self, w, rt, state, decision):
        key = decision["choice"]
        targets = []
        if key not in {"KEEP", "ABSTAIN"}:
            for op in state["candidates"][key]["operations"]:
                if op["operation"] == "VERIFY":
                    route = binding(state, op)
                    current = dict(
                        state,
                        execution_access={
                            a: prior.shared.native.capability(w, rt, a)
                            for a in (op["member"], route["recipient"])
                        },
                    )
                    if binding(current, op) != route:
                        raise ValueError("Verification route changed before activation")
                    targets.append(route)
        result = self._activate(w, rt, state, decision)
        if targets and result["status"] == "CHANGE":
            for target in targets:
                self.targets[target["task"]] = target
            result = {**result, "verification_targets": targets}
        return result

    def project(self, actor, card, summary):
        super().project(actor, card, summary)
        if not self.organize or self.world is None:
            return card
        world = self.world
        g = prior.shared.native.snapshot(world)
        live = []
        for task, b in self.targets.items():
            package = g["work"].get(task)
            if (
                not package
                or package["reviewer"] != actor
                or b["reviewer"] != actor
                or package["owner"] != b["recipient"]
                or package["completed"]
            ):
                continue

            def ref(member):
                src = world.org_current_identity(member)["source_reference"]
                return src["object_id"] + "/" + src["version_id"]

            fresh = ref(package["owner"]) == b["target"] and (
                b["route"] == "granted_patch" or ref(actor) == b["own_source"]
            )
            live.append(
                {**b, "status": "assigned" if fresh else "stale; not evidence for a new version"}
            )
        if live:
            card["verification_targets"] = live
        if any(
            x["owner"] == actor
            and x.get("expected_product", "").startswith(
                ("diagnosis:", "confirmation:", "verification:")
            )
            and x["authors"]
            and not x["completed"]
            for x in g["work"].values()
        ):
            card["temporary_checks"] = (
                "If all temporary edits have been reverted to the baseline, complete_evidence "
                "can retain your authorship with a passing current-version test and the package requirements. "
                "A diagnostic report can also be shared directly. It does not certify the repair or block submission."
            )
        return card


def workflow(team, spec):
    stack = prior.shared.workflow(team, spec)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        if team.organize:
            w.__class__ = World
            team.world = w
        return w

    return SimpleNamespace(**{**vars(stack), "install": install})
