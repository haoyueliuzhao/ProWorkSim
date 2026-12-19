"""Separately registered paired control. Never revise an old model response."""

from copy import deepcopy
import json
import traceback
import run_local_v336 as base
from proworksim import software_evidence_choice_v336 as schema
from proworksim.model_policy import _strict_json

WORK = base.WORK.with_name("local-v337")
DEST = WORK / "decisions"


def options_for(data, options):
    return dict(options, basis=["NONE", *data["independent_evidence"]])


def citations(data):
    return ["NONE"] + [
        k + "|" + relation
        for k in data["independent_evidence"]
        for relation in schema.RELATIONS[:-1]
    ]


def wire(data, options, locked=None, errors=None):
    w = schema.wire(data, options, locked, errors)
    fn = w["tools"][0]["function"]
    props = dict(fn["parameters"]["properties"])
    props.pop("basis", None)
    props.pop("relation", None)
    if not errors or "citation" in errors:
        props["citation"] = schema.enum(citations(data))
    fn["parameters"] = schema.obj(props)
    fn["description"] = (
        "Choose one offered organization decision. Separately cite a relevant finding as key|relation or NONE. Use NONE for uncertainty, a general project gap, or when independent evidence is empty."
    )
    w["messages"][0]["content"] = schema.PROMPT.replace(
        "Cite the supplied evidence keys actually used, or NONE. When no independent material is supplied select undetermined and NONE.",
        "Use one citation key|relation if a particular independent finding supports your judgment. Otherwise choose NONE, including when you only notice a gap in the shared project state. A citation never obliges you to change the team.",
    )
    return w


def parse(answer, data, options, locked=None, errors=None):
    body = deepcopy(answer)
    (response,) = body["choices"]
    if response["finish_reason"] in ("length", "content_filter"):
        raise ValueError("incomplete")
    (call,) = response["message"]["tool_calls"]
    fn = call["function"]
    args = _strict_json(fn["arguments"])
    if not isinstance(args, dict) or set(args) & {"basis", "relation"}:
        raise ValueError("foreign citation")
    if errors and set(args) != set(errors):
        raise ValueError("unlocked repair")
    citation = args.pop("citation", None)
    required = not errors or "citation" in errors
    bad = required and citation not in citations(data)
    if required:
        args["basis"], args["relation"] = (
            ("NONE", "undetermined") if bad or citation == "NONE" else citation.split("|")
        )
    fn["arguments"] = json.dumps(args)
    if errors and required:
        errors = dict(errors)
        del errors["citation"]
        errors.update(basis="", relation="")
    result, missing = schema.parse(body, data, options, locked, errors)
    if bad:
        del result["basis"], result["relation"]
        missing["citation"] = "Return one exact allowed citation or NONE."
    return result, missing


def dispatch(site, arm, slot, expected):
    import local_inference_v318 as local
    import local_tools_v320 as tools

    tools.install(local, slot, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.WORK = WORK
    local.SEED = 336
    local.ROUTES = {arm: ("Q", "Q")}
    local.configure("Q")
    both, opts = base.inputs(site)
    data = both[int(arm == "R1")]
    assert base.hash_json(schema.wire(data, opts)) == site["hashes"][int(arm == "R1")]
    options = options_for(data, opts)
    assert base.hash_json(wire(data, options)) == expected
    root = DEST / arm / site["task"]
    root.mkdir(parents=True, exist_ok=False)
    meter = local.Meter(dict(instance_id=site["task"]), arm, site["remaining"], root)
    audit = dict(
        task=site["task"], step=site["step"], arm=arm, slot=slot, status="INVALID", correction=[]
    )
    prior = errors = None
    try:
        for attempt in range(2):
            w = wire(data, options, prior, errors)
            estimate = local.estimate("Q", w) + 64
            if estimate > local.INPUT:
                raise RuntimeError("input limit")
            answer = meter.call(w, "osa", "osa", root / "api", estimate)
            try:
                prior, errors = parse(answer, data, options, prior, errors)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
                audit.update(error=str(exc)[:185])
                break
            if not errors:
                audit.update(schema.resolve(data, prior))
                break
            audit["correction"].append(dict(locked=prior, invalid=errors))
    except Exception as exc:
        audit.update(status="technical_unknown", error=repr(exc)[:360])
        traceback.print_exc()
    audit.update(
        tokens=meter.tokens,
        calls=len(meter.calls),
        seconds=sum(c["seconds"] for c in meter.calls),
        output=sum(c["output_tokens"] for c in meter.calls),
        thinking=sum(c["reasoning_tokens"] or 0 for c in meter.calls),
    )
    base.archive(root / "decision.json", audit)
    print(site["task"], arm, audit["status"], meter.tokens, flush=True)
