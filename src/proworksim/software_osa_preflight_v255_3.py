"""Check the selected worker's first tool and render numeric expectations before graph activation."""

from copy import deepcopy
from decimal import Decimal, DecimalException, localcontext
import re

from jsonschema import Draft202012Validator
from . import software_osa_bound_choice_v255_2 as prior

original = prior.original
public_state = prior.public_state
Observer = prior.Observer
snapshot = prior.snapshot
old = prior.old

# Restricted, non-executable scalar notation. General behavioral requirements stay textual.
NUMBER = r"[+-]?(?:\d{1,40}(?:\.\d{1,40})?|\.\d{1,40})(?:[eE][+-]?\d{1,3})?"
ATOM = rf"(?:sqrt\(\s*{NUMBER}\s*\)|{NUMBER}\s*/\s*{NUMBER}|{NUMBER})"
PLAIN = re.compile(NUMBER)
SCALAR = re.compile(ATOM)
EQUALITY = re.compile(
    rf"\s*(?P<outer>{ATOM})\s*(?:==|=|≈|~=)\s*(?P<inner>{ATOM})(?:\.\.\.|…)?\s*[.]?\s*", re.I
)
# Only match an affirmative scalar restatement, not a second input or a contrasting result.
RESTATED = re.compile(
    rf"^\s*(?:returns?\s+|the call returns\s+)?(?P<outer>{ATOM})\s*\(\s*(?P<inner>{ATOM})"
    rf"(?:\s*(?:≈|~=|=)\s*(?P<approx>{NUMBER})(?:\.\.\.|…)?|(?:\.\.\.|…))?\s*\)",
    re.I,
)


def value(expression):
    with localcontext() as ctx:
        ctx.prec = 80
        expression = expression.strip()
        if not SCALAR.fullmatch(expression):
            raise ValueError("Unsupported scalar notation")
        try:
            if expression.startswith("sqrt("):
                return Decimal(expression[5:-1].strip()).sqrt()
            if "/" in expression:
                n, d = expression.split("/")
                return Decimal(n.strip()) / Decimal(d.strip())
            return Decimal(expression)
        except DecimalException as exc:
            raise ValueError("Undefined expected scalar") from exc


def agrees(exact, literal, *, truncated=False):
    estimate = value(literal)
    if PLAIN.fullmatch(literal) and ("." in literal or truncated):
        unit = Decimal(1).scaleb(Decimal(literal).as_tuple().exponent)
        return abs(exact - estimate) <= unit * (1 if truncated else Decimal("0.5"))
    return exact == estimate


def render_expected(expected, state, target):
    if isinstance(expected, str):
        m = RESTATED.match(expected) or EQUALITY.fullmatch(expected)
        if m:
            left, right = m["outer"], m["inner"]
            if PLAIN.fullmatch(left) and not PLAIN.fullmatch(right):
                exact = value(right)
                consistent = agrees(exact, left)
            else:
                exact = value(left)
                consistent = agrees(
                    exact,
                    right,
                    truncated=("..." in m[0] or "…" in m[0]) and not m.groupdict().get("approx"),
                )
            if not consistent or (
                m.groupdict().get("approx")
                and not agrees(exact, m["approx"], truncated="..." in m[0] or "…" in m[0])
            ):
                raise ValueError(
                    "Inconsistent numeric expectation: give one exact scalar for the public example"
                )
        return expected
    expression = expected["public_scalar"].strip()
    number = value(expression)
    bound = prior.original.targets(state)[target]
    quotes = [
        c.get("public_quote", "")
        for c in state["obligation_graph"][bound["package"]]["behavior_checks"]
    ]
    if not any(
        re.search(r"(?<![\w.])" + re.escape(expression) + r"(?!\w|\.\d)", q or "") for q in quotes
    ):
        raise ValueError("Expected scalar expression absent from this package's public requirement")
    return f"Expected {expression} (numeric value {number:.12g})"


def projected_roles(work, tid, candidate):
    owner, reviewer, children = work["owner"], work["reviewer"], bool(work["children"])
    for op in candidate.get("operations", []):
        if op.get("task") != tid:
            continue
        if op["operation"] == "OWNER":
            owner = op["member"]
        elif op["operation"] == "VERIFY":
            reviewer = op["member"]
        elif op["operation"] == "SPLIT":
            children = True
        elif op["operation"] == "MERGE":
            children = False
    return owner, reviewer, children


def blocked_tools(state, choice, target):
    tid = original.targets(state)[target]["package"]
    work = state["organization_graph"]["work"][tid]
    candidate = state["candidates"].get(choice, {})
    actor = candidate.get("producer", work["owner"])
    owner, reviewer, children = projected_roles(work, tid, candidate)
    blocked = {}
    if actor != owner:
        blocked["begin_work"] = "not_owner"
    elif children or work["completed"]:
        blocked["begin_work"] = "requires_open_leaf"
    if actor != reviewer or actor in work["authors"]:
        for tool in ("open_patch_review", "run_patch_review_tests"):
            blocked[tool] = "requires_assigned_non_author_reviewer"
    return blocked


def wire(state):
    req = prior.wire(state)
    schema = req["tools"][0]["function"]["parameters"]
    plan = schema["properties"]["work_plan"]
    plan["properties"]["expected_result"] = {
        "oneOf": [
            plan["properties"]["expected_result"],
            {
                "type": "object",
                "properties": {"public_scalar": {"type": "string", "maxLength": 128}},
                "required": ["public_scalar"],
                "additionalProperties": False,
            },
        ],
        "description": "For a numeric example use one exact public_scalar from the issue. The controller can calculate its decimal. For multiple cases label each textual expectation with its input.",
    }
    plan["required"].remove("expected_artifact")
    needs_product = []
    groups = {}
    for key, (choice, target, _) in prior.options(state).items():
        if not state["candidates"].get(choice, {}).get("artifact"):
            needs_product.append(key)
        for tool in blocked_tools(state, choice, target):
            groups.setdefault(tool, []).append(key)
    # Publish the very same exclusions that the compiler enforces, without changing the menu.
    if groups:
        schema["allOf"] = [
            {
                "if": {"properties": {"choice": {"enum": choices}}},
                "then": {
                    "properties": {
                        "work_plan": {"properties": {"first_tool": {"not": {"const": tool}}}}
                    }
                },
            }
            for tool, choices in groups.items()
        ]
    if needs_product:
        schema.setdefault("allOf", []).append(
            {
                "if": {"properties": {"choice": {"enum": needs_product}}},
                "then": {"properties": {"work_plan": {"required": ["expected_artifact"]}}},
            }
        )
    req["messages"][0]["content"] += (
        "\nCheck the first tool against the resulting package owner and reviewer. A read-only peer "
        "can inspect accessible code or design a check. begin_work requires the owner of an open leaf. "
        "For a public scalar result, provide the exact expression once instead of guessing its decimal. On CHANGE the offered artifact is the default; KEEP and ABSTAIN must specify their artifact. Keep explanations in declared fields."
    )
    return req


def unpack(state, args):
    options = prior.options(state)
    selected = args.get("choice") if isinstance(args, dict) else None
    plan = args.get("work_plan") if isinstance(args, dict) else None
    if isinstance(selected, str) and selected in options and isinstance(plan, dict):
        choice, target, _ = options[selected]
        tool = plan.get("first_tool")
        reason = blocked_tools(state, choice, target).get(tool) if isinstance(tool, str) else None
        if reason:
            raise ValueError(
                f"First tool {tool} unavailable after selected organization change: {reason}"
            )
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    normalized = deepcopy(args)
    if "expected_artifact" not in plan:
        normalized["work_plan"]["expected_artifact"] = state["candidates"][options[selected][0]][
            "artifact"
        ]
    normalized["work_plan"]["expected_result"] = render_expected(
        plan["expected_result"], state, options[selected][1]
    )
    return normalized


def intent(state, args):
    return prior.intent(state, unpack(state, args))


def apply(world, runtime, state, args):
    normalized = unpack(state, args)
    choice, target, _ = prior.options(state)[args["choice"]]
    binding = original.targets(state)[target]
    candidate = state["candidates"].get(choice, {})
    actor = candidate.get("producer", binding["owner"])
    tool = normalized["work_plan"]["first_tool"]
    # Leave retries to the existing idempotency contract. For new plans check live
    # facts which were unavailable in historical decision-only archives.
    if state["decision_key"] not in world.control().get("verification_jobs", {}):
        if tool == "begin_work" and actor in world.live_members():
            status = world._action_work_readiness(actor, original.ctrl.PROJECT, binding["package"])
            # Owner changes are projected above. All other current gaps survive
            # a pure owner/role assignment on an open package.
            gaps = [g["kind"] for g in status["gaps"] if g["kind"] != "not_owner"]
            if gaps or status.get("mode") == "evidence":
                raise ValueError(f"First tool begin_work is not ready: {gaps or ['evidence_only']}")
        if tool in {"open_patch_review", "run_patch_review_tests"}:
            patches = [
                p
                for p in world._software()["patches"].values()
                if binding["package"] in p.get("task_snapshots", {})
                and p["author"] != actor
                and p["source_reference"] == binding["version"]
                and all(
                    projected_roles(state["organization_graph"]["work"][tid], tid, candidate)[1]
                    == actor
                    and actor not in state["organization_graph"]["work"][tid]["authors"]
                    for tid in p["task_snapshots"]
                )
                and world._artifact_current(p)
            ]
            if not patches:
                raise ValueError("Review requires a current published patch for the target version")
            if tool == "run_patch_review_tests":
                views = world.dynamic()["review_views"].get(actor, {})
                if not any(
                    views.get(p["patch_id"], {}).get("identity")
                    == world.org_patch_identity(p["patch_id"])
                    for p in patches
                ):
                    raise ValueError(
                        "Open a review view of the exact patch before running review tests"
                    )
    return prior.apply(world, runtime, state, normalized)
