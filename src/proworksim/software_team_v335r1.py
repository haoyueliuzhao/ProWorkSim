"""New sessions only. Preserve the v334 action space and public evidence boundaries."""

from copy import deepcopy
from types import SimpleNamespace
import json

from jsonschema import Draft202012Validator
from . import software_coding_store as storage
from . import software_team_v334 as previous
from .model_policy import _strict_json
from .software_context_builder_v230 import compact
from .software_osa_decision_v263 import obj

VERSION = "coding-surface-v335r1"
A, B, C, D = POOL = previous.POOL
opening, policy, project_state, Fit, mid = (
    previous.opening,
    previous.policy,
    previous.project_state,
    previous.Fit,
    previous.mid,
)
evidence = previous.evidence
finalize_decision = previous.finalize_decision

PROMPT = (
    previous.PROMPT
    + """
Return one tool call. In decision choose exactly one of these forms.
KEEP: current coverage suffices. ABSTAIN: evidence is insufficient. For either, return only choice inside decision.
For a change choose one offered ID, the specific organizational gap and the expected gain.
Do not supply capacity. It follows from that selection. Put review at the top level, outside decision.
Examples of the shapes: {"decision":{"choice":"KEEP"},"review":"new public evidence"}
or {"decision":{"choice":"<offered ID>","gap":"missing independent evidence","gain":"verification"},"review":"handoff outcome"}.
Use your actual judgment, not the example. Do not send any extra fields."""
)


def enum(values):
    return {"type": "string", "enum": list(values)}


def schema(options):
    choices = options["choice"]["enum"]
    keep = [k for k in choices if k in ("KEEP", "ABSTAIN")]
    changes = [k for k in choices if k not in ("KEEP", "ABSTAIN")]
    forms = []
    if keep:
        forms.append(obj(dict(choice=enum(keep))))
    if changes:
        forms.append(
            obj(
                dict(
                    choice=enum(changes),
                    gap=enum(
                        k for k in options["gap"]["enum"] if k not in ("adequate", "uncertain")
                    ),
                    gain=enum(k for k in options["gain"]["enum"] if k != "none"),
                )
            )
        )
    return obj(dict(decision={"anyOf": forms}, review=options["review"]))


def unpack(answer, spec):
    """Only complete, single, validated calls cross the organization boundary."""
    (choice,) = answer["choices"]
    if choice.get("finish_reason") in ("length", "content_filter"):
        raise ValueError("incomplete response")
    (call,) = choice["message"]["tool_calls"]
    fn = call["function"]
    if fn["name"] != "organization":
        raise ValueError("wrong function")
    raw = _strict_json(fn["arguments"])
    Draft202012Validator(spec).validate(raw)
    d = raw["decision"]
    key = d["choice"]
    if key in ("KEEP", "ABSTAIN"):
        capacity, gap = ("covered", "adequate") if key == "KEEP" else ("uncertain", "uncertain")
        return dict(choice=key, capacity=capacity, gap=gap, gain="none", review=raw["review"])
    return dict(**d, capacity="gap", review=raw["review"])


def request(wire, problem=None):
    wire = deepcopy(wire)
    fn = wire["tools"][0]["function"]
    fn["parameters"] = schema(fn["parameters"]["properties"])
    fn["strict"] = True
    fn["description"] = (
        "Choose one listed plan or KEEP or ABSTAIN inside decision. Select review separately."
    )
    wire["messages"][0]["content"] = PROMPT
    if problem:
        data = json.loads(wire["messages"][-1]["content"])
        data["repair"] = {
            "mode": "new_decision",
            "problem": problem,
            "instruction": "No action executed. Select one valid decision and review.",
        }
        wire["messages"][-1]["content"] = compact(data)
    return wire


class Strategy(previous.Strategy):
    def assess(self, state, ask):
        from jsonschema import ValidationError

        errors = []

        def select(wire, phase):
            new = request(wire, errors[-1] if errors else None)
            reply = deepcopy(ask(new, phase))
            try:
                args = unpack(reply, new["tools"][0]["function"]["parameters"])
            except (
                KeyError,
                TypeError,
                ValueError,
                IndexError,
                AttributeError,
                RecursionError,
                ValidationError,
            ):
                # No auto-acceptance of a truncated or contradictory call. The original
                # selector retains its single correction opportunity and accounting.
                errors.append(
                    "One complete decision object and one review enum are required. "
                    "Use only choice for KEEP or ABSTAIN. Changes need choice, gap and gain."
                )
                return {"choices": [{"finish_reason": "invalid", "message": {"tool_calls": []}}]}
            reply["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = compact(args)
            return reply

        answer, trace = super().assess(state, select)
        trace[0]["structured_rejections"] = len(errors)
        return answer, trace


def workflow(strategy, spec, arm, limit):
    stack = previous.workflow(strategy, spec, arm, limit)

    def install(prepared, owner):
        return storage.install(stack.install(prepared, owner))

    return SimpleNamespace(**{**vars(stack), "install": install})


# A stable code denotes one role on one package. Concatenation preserves seat order.
SEATS = dict(
    zip(
        "ABCDEFGHI",
        [
            (role, package)
            for role in previous.old.prior.ROLES
            for package in ("lead", "partner")
            if (role, package) != ("integrate", "lead")
        ],
        strict=True,
    )
)


def staffing(pk):
    """Only expose combinations the opening compiler can execute."""
    funded = pk.get("candidate_member", {}).get("eligible")
    forms = []
    for duties, scopes in [
        (["partner_implements"], ["both"]),
        (["parallel_implementation"], ["R1", "R2"]),
        (["independent_verification", "integration_check"], ["R1", "R2", "both"]),
        (["independent_diagnosis", "bounded_confirmation"], ["R1", "R2", "both"]),
    ]:
        extras = ["pair"]
        roles = []
        for code, (role, package) in SEATS.items():
            if (
                role == "integrate"
                and "partner_implements" not in duties
                and "parallel_implementation" not in duties
            ):
                continue
            if role == "independent_test_designer" and (
                (package == "lead" and "partner_implements" in duties)
                or (package == "partner" and "independent_verification" in duties)
            ):
                continue
            roles.append(code)
        if funded and pk["team_tokens"] >= 3 * previous.planning.CALL_BOUND:
            extras.extend(roles)
            if pk["team_tokens"] >= 4 * previous.planning.CALL_BOUND:
                extras.extend(x + y for x in roles for y in roles if SEATS[x][0] != SEATS[y][0])
        forms.append(obj(dict(duty=enum(duties), scope=enum(scopes), support=enum(extras))))
    return obj(dict(team={"anyOf": forms}, first=enum([A, B])))


def start_wire(pk, spec):
    w = previous.start_wire(pk, spec)
    fn = w["tools"][0]["function"]
    fn.update(
        parameters=staffing(pk), strict=True, description="Select a feasible team and first worker."
    )
    data = json.loads(w["messages"][-1]["content"])
    data["organization_state"]["support_codes"] = {
        code: dict(role=role, package=package) for code, (role, package) in SEATS.items()
    }
    w["messages"][-1]["content"] = compact(data)
    w["messages"][0]["content"] += """
Return team and first. Inside team choose duty, scope and support. Read support_codes in organization_state.
Use pair for two people. One letter adds 003. Two letters assign 003 then 004 in that order.
Use only the combinations listed for your duty. Each letter binds both a role and a package.
Do not output an additional list."""
    return w


def construct(pk, baseline, selection):
    Draft202012Validator(staffing(pk)).validate(selection)
    team = selection["team"]
    extras = (
        []
        if team["support"] == "pair"
        else [dict(role=SEATS[x][0], package=SEATS[x][1]) for x in team["support"]]
    )
    return previous.construct(
        pk,
        baseline,
        dict(duty=team["duty"], scope=team["scope"], first=selection["first"], additional=extras),
    )
