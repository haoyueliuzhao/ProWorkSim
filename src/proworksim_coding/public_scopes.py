"""Public excerpts for organization choices. Keep issue text and previously bound IDs intact."""

import re

# Match a whole label. A sentence such as "Description should be optional" is a task.
_LABEL = re.compile(
    r"(?:title|description|problem(?: statement)?|summary|context|background|overview|"
    r"motivation|details|example[s]?|requirements?|new interfaces?|acceptance criteria|"
    r"(?:expected|actual|current|desired)(?: (?:behaviou?r|results?|output|outcome))?|"
    r"(?:steps? to )?reproduc(?:e|tion)|proposed (?:solution|fix)|environment|"
    r"additional (?:context|information)|versions?|notes?|hi|hello|hey|thanks|thank you)"
    r"(?: (?:all|everyone|there|team))?[\s:,.!：-]*",
    re.I,
)
_META = re.compile(
    r"(?:\(?last modified by\b.*|(?:the )?(?:pr|patch|pull request) (?:generated )?is\s+https?://\S+|"
    r"(?:from\s+)?https?://\S+|\[\d+\]\s*:?\s*https?://\S+|"
    r"(?:given|consider|using|with) (?:the )?following [^:]{1,50}:|"
    r"(?:here is|here's) (?:a |an |the )?(?:test case|example|reproducer)\b[^.!?]*:?)",
    re.I,
)


_CODE = re.compile(
    r"^(?:(?:async )?(?:def|class) \w.*:|from \S+ import .+|import \S+|"
    r"(?:\w+\.)*\w+\s*=(?!=).*|[@$>].*|traceback .*|file \".+\", line \d+.*)$",
    re.I,
)
_BEHAVIOR = re.compile(
    r"\b(?:should|must|shall|expected|expects?|fails?|failure|incorrect(?:ly)?|regression|"
    r"missing|unable|cannot|instead|unchanged|wrong|doesn't|does not|raises?|crashes?|"
    r"invalid|always|never|needs? to|no longer|preserve[sd]?|returns?|allow[sed]*)\b",
    re.I,
)


def normalized(line):
    value = re.sub(r"[\u200b\ufeff]", "", line).strip()
    value = re.sub(r"^(?:#{1,6}|[-*+]|\d+[.)])\s+", "", value)
    return " ".join(value.strip(" *_#\t").casefold().split())


def useful(line):
    if not isinstance(line, str):
        raise TypeError("expected public text")
    text = normalized(line)
    if not text or _LABEL.fullmatch(text) or _META.fullmatch(text):
        return False
    if "\n" not in line and (_CODE.fullmatch(text) or text.endswith(":")):
        return False
    if text.startswith(("~~~", "```", "<pr_description>", "</pr_description>")):
        return False
    return any(ch.isalnum() for ch in text)


def clean(refs):
    """Filter a supplied mapping without rebinding any surviving citation."""
    return {k: v for k, v in refs.items() if useful(v)}


def excerpts(issue, *, pro=False):
    """Build new IDs only at task preparation. Never infer requirements from outcomes."""
    lines = []
    fence = None
    section = False
    has_requirements = False
    for raw in issue.splitlines():
        line = raw.strip()
        if fence:
            if line.startswith(fence):
                fence = None
            continue
        if line.startswith(("```", "~~~")):
            fence = line[:3]
            continue
        if pro and re.match(r"^#{1,6}\s+", line):
            section = normalized(line).rstrip(":") in (
                "requirements",
                "requirement",
                "acceptance criteria",
            )
            has_requirements |= section
            continue
        if pro and (
            line.startswith("A code repository is available")
            or line.startswith("</pr_description>")
        ):
            continue
        if raw.startswith(("    ", "\t")) or len(line) > 400 or not useful(line):
            continue
        lines.append((line, section, line.startswith(("- ", "* ", "+ "))))
    if pro:
        if has_requirements:
            lines = [x for x in lines if x[1]]
        if any(x[2] for x in lines):
            lines = [x for x in lines if x[2]]
    result = {}
    seen = set()
    for line, _, _ in lines:
        value = normalized(line)
        # A quoted title gives an initial anchor. Additional free-form prose
        # needs an observable behavior or explicit expectation to be a scope.
        if not pro and result and not _BEHAVIOR.search(value):
            continue
        if value in seen:
            continue
        seen.add(value)
        result[f"R{len(result) + 1}"] = line
        if len(result) == (4 if pro else 3):
            break
    return result
