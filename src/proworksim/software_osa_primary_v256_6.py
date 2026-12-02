"""One required behavioral check, isolated optional checks and source-bound Worker evidence."""

import ast
from copy import deepcopy
import json
import re

from jsonschema import Draft202012Validator, ValidationError

from . import software_osa_reference_v255_5 as previous
from .software_organization_patch_v247 import sha

paired = previous.paired
preflight = paired.preflight
public_state = paired.public_state
snapshot = paired.snapshot
old = paired.old
TEXT = {"type": "string", "pattern": r"\S"}
TAG = "primary-verification-v256.6"


def catalog(state):
    rows = {}
    for key, text in previous.passages(state).items():
        packages = [
            tid
            for tid, work in state["obligation_graph"].items()
            if any(
                text in (c.get("public_quote") or "").replace("\r\n", "\n")
                for c in work.get("behavior_checks", [])
            )
        ]
        if packages:
            rows[key] = {"packages": packages, "text": text}
    return rows


def wire(state):
    req = preflight.prior.wire(state)
    plan = req["tools"][0]["function"]["parameters"]["properties"]["work_plan"]
    for key in ("public_input", "expected_result", "expected_artifact"):
        del plan["properties"][key]
        plan["required"].remove(key)
    sources = catalog(state)
    row = paired.original.obj(
        input={**TEXT, "maxLength": 2000},
        source={"type": "string", "enum": ["independent", *sources]},
        expected={**TEXT, "maxLength": 2000},
        method=TEXT,
    )
    plan["properties"]["primary_check"] = row
    plan["required"].append("primary_check")
    plan["properties"]["additional_checks"] = {"type": "array", "items": row}
    req["messages"][0]["content"] += (
        "\nSupply one primary_check for the actual public entrypoint. input is the exact invocation or scenario. "
        "source is a selector from its enum. expected describes the desired result on precisely that input. "
        "method explains how to establish it independently of the candidate and distinguish the reported bug. "
        "Put the old symptom in competing_behavior. With no suitable source select independent. "
        "Add additional_checks only for genuinely different risks. An unresolved optional check is recorded separately. "
        "The controller binds the worker, version, recipient and report. begin_work is for the owner of an open leaf; "
        "a read-only peer can inspect code. Do not claim execution in a plan."
    )
    if sources:
        req["messages"][0]["content"] += (
            "\nPublic expected sections (metadata only): "
            + json.dumps(
                {
                    k: {"packages": v["packages"], "preview": v["text"][:120]}
                    for k, v in sources.items()
                },
                ensure_ascii=False,
            )
        )
    return req


def literal(text):
    """Identity for an entire public literal. JSON and Python strings preserve case and type."""
    text = text.strip()
    if len(text) > 2000:
        return None
    try:
        value = ast.literal_eval(text)
        if type(value) not in (int, float, bool, str, bytes, type(None)):
            return None
        return (type(value).__name__, repr(value))
    except (ValueError, SyntaxError, RecursionError):
        return None


def prepare(state, args):
    schema = wire(state)["tools"][0]["function"]["parameters"]
    plan_schema = schema["properties"]["work_plan"]
    row_schema = plan_schema["properties"]["primary_check"]
    # The published schema describes valid rows. Only optional rows have a local error boundary.
    plan_schema["properties"]["additional_checks"] = {}
    Draft202012Validator(schema).validate(args)
    normalized = deepcopy(args)
    plan = normalized["work_plan"]
    choice, target, recipient = preflight.prior.options(state)[args["choice"]]
    binding = paired.original.targets(state)[target]
    sources = catalog(state)
    row_validator = Draft202012Validator(row_schema)

    def bind(row):
        row_validator.validate(row)
        source = row["source"]
        expected = row["expected"].strip()
        method = row["method"].strip()
        if method in (expected, row["input"].strip()) or preflight.SCALAR.fullmatch(method):
            raise ValueError("An independent comparison method is missing")
        if expected == plan["competing_behavior"].strip():
            raise ValueError("The proposed expected behavior repeats the competing behavior")
        preflight.render_expected(expected, state, target)
        result = {**row, "evidence_status": "awaiting_same_input_test"}
        if source != "independent":
            entry = sources[source]
            if binding["package"] not in entry["packages"]:
                raise ValueError("Source outside selected work package")
            quote = entry["text"]
            value = literal(quote)
            if value is not None and literal(expected) is not None and value != literal(expected):
                raise ValueError("Expected literal contradicts selected public expectation")
            result["expected_passage"] = quote
        return result

    primary = bind(plan.pop("primary_check"))
    optional = plan.pop("additional_checks", [])
    accepted, deferred = [], []
    if not isinstance(optional, list):
        deferred.append(
            {"location": "additional_checks", "reason": "expected array", "digest": sha(optional)}
        )
    else:
        for i, row in enumerate(optional):
            try:
                accepted.append(bind(row))
            except (ValueError, ValidationError) as error:
                reason = (
                    f"Optional check violates {error.validator}"
                    if isinstance(error, ValidationError)
                    else str(error)
                )
                deferred.append({"index": i, "reason": reason[:160], "digest": sha(row)})
    bundle = dict(
        protocol=TAG,
        primary=primary,
        additional=accepted,
        deferred=deferred,
        requirement=binding["requirement"],
        version=binding["version"],
        instruction="Check the desired behavior independently for exactly this input. Report actual observation or exception separately. "
        "Use record_public_check with the primary input and expected text and your executed test sequence. "
        "A generic test pass or a reported historical failure does not establish the requirement.",
    )
    plan["public_input"] = primary["input"]
    plan["expected_result"] = json.dumps(bundle, ensure_ascii=False)
    product = state["candidates"].get(choice, {}).get("artifact") or "Verification report"
    plan["expected_artifact"] = (
        f"{product} for {recipient} on {target}, including receipt and unresolved checks."
    )
    return normalized, bundle


def intent(state, args):
    normalized, _ = prepare(state, args)
    return preflight.intent(state, normalized)


def apply(world, runtime, state, args):
    normalized, _ = prepare(state, args)
    return preflight.apply(world, runtime, state, normalized)


def exact_assertion(source, node, public_input, desired):
    """Recognize only a simple executed pytest function with one unconditional literal comparison."""
    try:
        module = ast.parse(source)
        expr = ast.parse(public_input.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        return False
    defs = [s for s in module.body if isinstance(s, ast.FunctionDef) and s.name == node]
    if len(defs) != 1:
        return False
    test = defs[0]
    if (
        test.decorator_list
        or test.args.args
        or test.args.kwonlyargs
        or test.args.posonlyargs
        or test.args.vararg
        or test.args.kwarg
        or not test.body
        or not isinstance(test.body[-1], ast.Assert)
    ):
        return False
    if any(not isinstance(s, (ast.Import, ast.ImportFrom)) for s in test.body[:-1]):
        return False
    cmp = test.body[-1].test
    if not isinstance(cmp, ast.Compare) or len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq):
        return False
    return (
        any(isinstance(n, ast.Name) for n in ast.walk(expr))
        and ast.dump(cmp.left) == ast.dump(expr)
        and literal(ast.unparse(cmp.comparators[0])) == desired
        and desired is not None
    )


def paired_public_input(issue, source_id, public_input):
    """Only an adjacent, explicit Input / Expected section pair can grant literal evidence."""
    match = re.fullmatch(r"@expected:L([1-9][0-9]*)", source_id)
    if not match:
        return False
    lines = issue.replace("\r\n", "\n").splitlines()[: int(match[1]) - 1]
    for i in range(len(lines) - 1, -1, -1):
        heading = previous.HEADER.match(lines[i])
        if heading:
            body = "\n".join(lines[i + 1 :]).strip()
            return heading[1].strip().casefold() in {
                "input",
                "example input",
                "public input",
            } and body in (public_input.strip(), "`" + public_input.strip() + "`")
    return False


class Observer(paired.Observer):
    """Link actual own public-test bindings to their dispatched primary check."""

    def __init__(self, *args):
        super().__init__(*args)
        self.orders = {}

    def attach(self, world, runtime, task, out, signals, public_task):
        super().attach(world, runtime, task, out, signals, public_task)
        path = out / "coverage-lifecycle.jsonl"
        if path.is_file():
            for line in path.read_text().splitlines():
                event = json.loads(line)
                if event.get("status") == "PLAN_SENT" and "after_sequence" in event:
                    self._remember(event)

    def _remember(self, event):
        order = json.loads(event["plan"]["expected_result"])
        if order.get("protocol") == TAG:
            self.orders[event["plan_id"]] = (event["actor"], event["after_sequence"], order)

    def record(self, status, **data):
        if status == "PLAN_SENT":
            data["after_sequence"] = max(
                (e["sequence"] for e in self.w.state["software_events"]), default=0
            )
            self._remember(data)
        super().record(status, **data)

    def evidence(self, pid):
        actor, after, order = self.orders[pid]
        check = order["primary"]
        claims = self.w._software().get("navigation_v221", {}).get("checks", [])
        matches = [
            c
            for c in claims
            if c["actor"] == actor
            and c["test_sequence"] > after
            and c["requirement_id"] == order["requirement"]
            and c["source_reference"] == order["version"]
            and c["executed"] is True
            and c["public_input"] == check["input"]
            and c["expected_result"] == check["expected"]
        ]
        if not matches:
            return {"status": "awaiting_matching_binding"}
        c = max(matches, key=lambda r: r["binding_sequence"])
        result = dict(status="bound_test_semantics_unconfirmed", test_sequence=c["test_sequence"])
        if c.get("passed") is False:
            return {**result, "status": "bound_test_did_not_pass"}
        desired = literal(check.get("expected_passage", ""))
        if desired is None or desired != literal(check["expected"]):
            return result
        # This positive classification is restricted to inputs also present in the original public issue.
        if not paired_public_input(self.issue, check["source"], check["input"]):
            return result
        event = next(
            (e for e in self.w.state["software_events"] if e["sequence"] == c["test_sequence"]),
            None,
        )
        if (
            not event
            or event["kind"] != "test"
            or event.get("actor_id") != actor
            or event.get("source_reference") != order["version"]
            or event.get("executed") is not True
        ):
            return result
        counts = event.get("public_execution", {}).get("execution", {}).get("counts", {})
        if counts.get("tests_run", 0) < 1 or any(
            counts.get(k, 0) for k in ("skipped", "xfailed", "xpassed", "errors")
        ):
            return result
        try:
            _, _, tree = self.w._bundle(actor, reference=order["version"])
        except (ValueError, PermissionError, FileNotFoundError):
            return result
        source = tree["files"].get(c["check_path"])
        if not isinstance(source, str):
            return result
        for group in event.get("groups", {}).values():
            for t in group.get("tests", []):
                path, _, node = t.get("test_id", "").partition("::")
                if (
                    path == c["check_path"]
                    and t.get("passed") is True
                    and event.get("passed") is True
                    and exact_assertion(source, node, check["input"], desired)
                ):
                    result["status"] = "executed_public_literal_assertion_passed"
                    return result
        return result

    def context(self):
        view = super().context()
        view["primary_check_receipts"] = {
            pid: {**self.evidence(pid), "target_version": order["version"]}
            for pid, (_, _, order) in self.orders.items()
        }
        return view
