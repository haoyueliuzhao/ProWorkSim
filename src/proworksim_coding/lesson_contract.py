"""One recommended operation. All narrative instructions are rendered by the host."""

from pydantic import BaseModel, ConfigDict, Field
import re

VERBS = {
    "KEEP": "Keep current assignments",
    "ADD_MEMBER": "Recruit a peer for an uncovered question",
    "REVISE_ASSIGNMENT": "Reassign an existing peer to the uncovered question",
    "FOCUS_OWNER": "Change the owner priority",
    "ROUTE": "Forward an available item to an eligible recipient",
    "END": "End a redundant active assignment",
    "PAUSE": "Pause an active assignment until its input arrives",
    "RESUME": "Resume an unfinished suspended assignment",
}


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    trigger: str
    preconditions: list[str] = Field(min_length=1)
    recommended_operation: str
    observation: str
    gap: str
    expected: str
    unless: str
    risk: str


def compile_lesson(packet, refs, record):
    if record is None:
        return None
    x = Draft.model_validate(record)
    b = packet["BEFORE"]
    op = x.recommended_operation
    if op not in VERBS or op not in b["tools"]:
        raise ValueError("unavailable action")
    if (
        x.trigger not in b["triggers"]
        or not set(x.preconditions) <= set(b["facts"])
        or len(set(x.preconditions)) != len(x.preconditions)
    ):
        raise ValueError("unavailable condition")
    if op == "ROUTE" and not b["routes"]:
        raise ValueError("no offered delivery")
    if op in ("END", "PAUSE") and not b["active_peer_count"]:
        raise ValueError("no active peer")
    if x.observation not in packet["AFTER"] or x.observation not in refs["labels"]:
        raise ValueError("unknown observation")
    fields = (x.gap, x.expected, x.unless, x.risk)
    if not all(s and len(s) <= 300 for s in fields):
        raise ValueError("missing or long clause")
    if any(
        re.search(r"\b(?:[FPVR]\d+|h\d+|version\d+|D0:\d+|[0-9a-f]{12,})\b|instance_", s)
        for s in fields
    ):
        raise ValueError("local identifier")
    if any(
        re.match(
            r"(?:add|recruit|hire|end|pause|resume|reassign|route|keep|wait|focus|transfer)\b",
            s,
            re.I,
        )
        for s in fields
    ):
        raise ValueError("second imperative")
    if (
        any(
            re.search(
                r"\b(?:ownership (?:shift|chang|transfer)|change of owner|replacement of the owner|new delivery owner|delivery handover)",
                s,
                re.I,
            )
            for s in (x.gap,)
        )
        and b["owner_assignment_changed"] is not True
    ):
        raise ValueError("unsupported ownership change")
    outcome = packet["DECISION"]
    return dict(
        trigger=x.trigger,
        requires=x.preconditions,
        operation=op,
        action=VERBS[op] + ". Open question: " + x.gap,
        expected=x.expected,
        unless=x.unless,
        risk=x.risk,
        recipient="OSA",
        latest_useful_stage="While these facts hold",
        observed_operation=outcome["observed_operation"],
        recommended_operation=op,
        observation=x.observation,
        source=sorted(
            {refs["actor"], refs["result"], refs["labels"][x.observation]},
            key=lambda v: int(v.split(":")[1]),
        ),
    )


TRANSITIONS = {
    None: {"draft"},
    "draft": {"quarantined", "rejected"},
    "quarantined": {"validated", "rejected"},
    "validated": {"active", "rejected", "deprecated"},
    "active": {"quarantined", "deprecated"},
    "deprecated": set(),
    "rejected": set(),
}


def catalog(log):
    entries = {}
    for e in log:
        key = e["id"]
        prior = entries.get(key)
        v = e["version"]
        status = e["state"]
        if (
            not e["reason"]
            or not e["source"]
            or e["feedback"] not in ("review", "fact", "scope", "behavior", "release")
        ):
            raise ValueError("missing provenance")
        if status == "draft":
            if v != (prior["version"] if prior else 0) + 1:
                raise ValueError("bad revision")
            prev = None
        else:
            if (
                not prior
                or v != prior["version"]
                or any(e[k] != prior[k] for k in ("source", "card_sha"))
            ):
                raise ValueError("content drift")
            prev = prior["state"]
        if status not in TRANSITIONS[prev]:
            raise ValueError("forbidden transition")
        if status == "validated" and not (
            e.get("votes") == [True, True]
            or e.get("adjudicated") is True
            and set(e.get("votes", [])) == {True, False}
        ):
            raise ValueError("missing review")
        if status == "active" and not e.get("release_id"):
            raise ValueError("no release decision")
        entries[key] = e
    return entries
