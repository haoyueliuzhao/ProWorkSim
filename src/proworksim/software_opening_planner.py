"""Build a runtime opening from a public packet using the canonical object binder on the first reply."""

import json
from jsonschema import ValidationError

from . import software_initial_organization_v266 as initial
from .software_initial_organization_v266 import schema
from .software_opening_bindings_v266 import bind
from .software_osa_decision_v263 import request
from .software_context_builder_v230 import identity

PROMPT = (
    initial.PROMPT
    + """ Check the whole public Issue against the quoted anchors. Distinguish the user's example, the observable expected behavior, and any compatibility behavior that the example does not exercise. Name a discriminating public check instead of assuming a green suite proves the requirement. Keep one accountable package per behavior; a different worker may independently challenge or test the same requirement without adding a second owner. Split only for distinct usable outputs. Compare with what one owner could finish and verify directly."""
)


def submit(packet, body):
    calls = body["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "submit_initial_graph":
        raise ValueError("Submit exactly one initial organization")
    return bind(packet, json.loads(calls[0]["function"]["arguments"]))


def build(packet, ask):
    """The caller supplies a metered dispatcher. Only an invalid submission consumes the optional repair."""
    spec = schema(packet)
    material = packet
    receipts = []
    for phase in ("draft", "repair"):
        wire = request(PROMPT, material, spec, "submit_initial_graph")
        wire["max_tokens"] = 4096
        result = ask(wire, phase)
        receipts.append(dict(phase=phase, tokens=result["usage"]["total_tokens"]))
        try:
            return dict(status="compiled", opening=submit(packet, result), requests=receipts)
        except (ValueError, ValidationError) as exc:
            problem = str(exc).splitlines()[0][:900]
            if phase == "repair":
                return dict(status="graph_rejected", reason=problem, requests=receipts)
            material = dict(
                original=packet,
                previous=result["choices"][0]["message"],
                error=problem,
                instruction="Return the complete corrected graph. Verification can refer to an obligation owned by another member; represent that work through a scoped support or reviewer duty. Each obligation has exactly one responsible package.",
            )


def planning_debit(opening):
    rows = opening.get("requests", [])
    if any(type(r["tokens"]) is not int or r["tokens"] < 0 for r in rows):
        raise ValueError("Invalid opening request usage")
    value = opening.get("planning_tokens", sum(r["tokens"] for r in rows))
    if type(value) is not int or value < 0 or (rows and sum(r["tokens"] for r in rows) != value):
        raise ValueError("Opening usage differs from its metered receipts")
    if (
        not rows
        and "planning_tokens" not in opening
        and opening["graph"] != initial.baseline(opening["packet"])
    ):
        raise ValueError("Supply the planning debit with a precomputed opening")
    return value


def opening_observer(parent, opening):
    packet = opening["packet"]
    bound = bind(packet, opening["graph"])

    class WithOpening(parent):
        def attach(self, w, rt, task, out, signals, public_task):
            if (
                packet["task"] != public_task["instance_id"]
                or packet["issue"] != public_task["problem_statement"]
                or packet["base_commit"] != public_task["base_commit"]
            ):
                raise ValueError("Opening belongs to a different original task")
            super().attach(w, rt, task, out, signals, public_task)
            w.freeze_worker_graph()
            receipt = initial.activate(w, rt, packet, bound["graph"], identity(packet))
            with w.store.lock():
                w.state = w.store.load()
                w.audit_state()["opening_file_hints"] = [r["path"] for r in packet["code"]]
                w.store.save(w.state)
            hashes = {}
            for actor in rt.labels:
                view = member_brief(packet, bound["graph"], actor, receipt["native_version"])
                hashes[actor] = identity(view)
                rt.policies[actor].conversation.send_message(json.dumps(view, ensure_ascii=False))
            (out / "opening-contract.json").write_text(
                json.dumps(
                    dict(
                        receipt=receipt,
                        member_views=hashes,
                        planning_tokens=planning_debit(opening),
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )

    return WithOpening


def member_brief(packet, graph, actor, version):
    packages = []
    for p in graph["packages"]:
        roles = []
        if p["owner"] == actor:
            roles.append("implement")
        elif p["support_role"] != "none":
            roles.append(p["support_role"])
        if p["reviewer"] == actor:
            roles.append("verify")
        if p["integrator"] == actor:
            roles.append("integrate")
        if roles or p["collaborate"]:
            packages.append(
                dict(
                    package=p["id"],
                    owner=p["owner"],
                    duties=roles,
                    requirements=p["scope"],
                    expected=p["product"],
                    verify=p["verify_behavior"],
                )
            )
    return dict(
        graph_version=version,
        member=actor,
        packages=packages,
        requirements=packet["obligations"],
        public_paths=[r["path"] for r in packet["code"]],
        signer=graph["final_signer"],
        current_objects="dynamic_status",
        organization="dynamic_status(view=organization)",
    )


def review_material(packet, candidates):
    """Supply public issue and symmetric factual cards to an external reviewer. No grade or provenance labels."""
    checks = {}
    alternatives = {}
    for label, proposal in candidates.items():
        try:
            bound = bind(packet, proposal)
        except (ValueError, ValidationError) as err:
            checks[label] = dict(legal=False, reason=str(err).splitlines()[0])
            continue
        g = bound["graph"]
        checks[label] = dict(
            legal=True, packages=len(g["packages"]), operations=len(bound["operations"])
        )
        alternatives[label] = dict(
            people=g["members"],
            packages=[
                {
                    k: p[k]
                    for k in (
                        "id",
                        "scope",
                        "owner",
                        "support_role",
                        "reviewer",
                        "integrator",
                        "product",
                        "verify_behavior",
                        "evidence",
                        "collaborate",
                    )
                }
                for p in g["packages"]
            ],
            relationships=g["relations"],
            turns=g["schedule"],
            signer=g["final_signer"],
        )
    return checks, dict(
        issue=packet["issue"],
        requirements=packet["obligations"],
        public_files=packet["code"],
        prerequisites=packet["confirmed_prerequisites"],
        alternatives=alternatives,
        review_questions=[
            "Quote any public behavior absent from the extracted requirements.",
            "For each concern name the accountable package and a public discriminating check.",
            "Would a simpler allocation cover the same independent products? Ties and insufficient evidence are valid.",
        ],
    )
