"""Bind selectable expected-behavior passages to the public issue; otherwise request a derivation."""

from copy import deepcopy
import re

from jsonschema import Draft202012Validator

from . import software_osa_verification_v255_4 as paired

original = paired.original
public_state = paired.public_state
Observer = paired.Observer
snapshot = paired.snapshot
old = paired.old

EXPECTED = re.compile(
    r"(?:expected (?:behaviou?r|results?|outcomes?|outputs?)|what did you expect to happen)\s*[?:]?\s*$",
    re.I,
)
HEADER = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$")
OTHER_LABEL = re.compile(
    r"(?:actual (?:behaviou?r|results?|outcomes?|outputs?)|steps to reproduce|versions?|system details)\s*:?\s*$",
    re.I,
)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
COMMENT = re.compile(r"^(?:[ \t\n]*<!--.*?-->)*[\n]*", re.S)


def passages(state):
    graph = state["project_graph"]
    issue = (
        graph.get("issue_source", {}).get("text") or graph.get("coverage", {}).get("issue") or ""
    )
    lines = issue.replace("\r\n", "\n").splitlines(keepends=True)
    found = {}
    start = None
    fence = ""
    comment = False
    for i, line in enumerate([*lines, ""]):
        marker = FENCE.match(line)
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        if comment:
            comment = "-->" not in line
            continue
        if line.lstrip().startswith("<!--"):
            comment = "-->" not in line
            continue
        if marker:
            fence = marker[1]
            continue
        heading = HEADER.match(line)
        label = heading[1].strip() if heading else line.strip()
        bold = len(label) > 4 and label[:2] in {"**", "__"} and label.endswith(label[:2])
        if bold:
            label = label[2:-2].strip()
        expected = EXPECTED.fullmatch(label)
        if not (heading or bold or expected or OTHER_LABEL.fullmatch(label) or i == len(lines)):
            continue
        if start is not None:
            excerpt = COMMENT.sub("", "".join(lines[start:i]), count=1).rstrip("\n")
            if excerpt.strip():
                found[f"@expected:L{start}"] = excerpt
        start = i + 1 if expected else None
    return found


def wire(state):
    req = paired.wire(state)
    items = req["tools"][0]["function"]["parameters"]["properties"]["work_plan"]["properties"][
        "checks"
    ]["items"]
    del items["properties"]["basis"]
    items["required"].remove("basis")
    sources = passages(state)
    # The full issue is already in the public state. These labels point back to it.
    listing = []
    for key, value in sources.items():
        packages = [
            tid
            for tid, work in state["obligation_graph"].items()
            if any(
                value in (c.get("public_quote") or "").replace("\r\n", "\n")
                for c in work.get("behavior_checks", [])
            )
        ]
        if packages:
            listing.append(f"{key} [{', '.join(packages)}] ({' '.join(value.split())[:96]})")
    items["properties"]["reference"]["description"] = (
        "Choose a listed @expected line ID, or describe an independent reproducible method for this input. "
        + (
            "Available: " + " ".join(listing)
            if listing
            else "No labeled expected-behavior section is available for these packages."
        )
    )
    prompt = req["messages"][0]["content"].split("\nFor each check, pair one concrete input", 1)[0]
    req["messages"][0]["content"] = prompt + (
        "\nFor each input give just input and reference. For an applicable labeled expected-behavior "
        "section, copy its @expected line ID. Otherwise explain how to establish the correct result "
        "for this input independently. A transcript of the original failure is evidence about the bug. "
        "Use a separate row for each control. The controller binds the report, version and recipient. "
        "begin_work needs the owner of an open leaf. Review requires the assigned non-author reviewer, "
        "a current published patch and, for review tests, an opened review. Put rationale in reason."
    )
    return req


def translate(state, args):
    schema = wire(state)["tools"][0]["function"]["parameters"]
    Draft202012Validator(schema).validate(args)
    normalized = deepcopy(args)
    sources = passages(state)
    for row in normalized["work_plan"]["checks"]:
        reference = row["reference"].strip()
        if "@expected" in reference.casefold():
            if reference not in sources:
                raise ValueError("Unknown expected-behavior line for the current issue")
            row.update(basis="issue", reference=sources[reference])
        else:
            row["basis"] = "derive"
    return normalized


def intent(state, args):
    return paired.intent(state, translate(state, args))


def apply(world, runtime, state, args):
    return paired.apply(world, runtime, state, translate(state, args))
