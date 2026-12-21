"""Only a truncated first call is replayed. Charge and report the new retry separately."""

from pathlib import Path
import sys
import os
from check_v353r1 import (
    ART,
    OLD,
    DIAG,
    ROOT,
    PLAN,
    public,
    revision,
    read,
    write,
    digest,
    OpeningModel,
    opening,
)
from proworksim_coding.coordination import edges


def verify(slot):
    os.umask(0o077)
    result = read(ART / "routing.json")
    (case,) = [
        c
        for c in result["cases"]
        if c["attempts"][0]["reason"] == "output limit reached; return one concise tool call"
    ]
    task = case["task"]
    src = DIAG / task
    path = ROOT / "runs/v353r1-no-draft-fields" / task
    (response,) = [
        p
        for p in src.glob("calls/OSA/*/response.json")
        if read(p)["id"] == case["attempts"][0]["request"]
    ]
    prior = read(response)
    original = read(response.with_name("request.json"))

    class Retry(OpeningModel):
        replay = True

        def __call__(self, member, wire):
            if self.replay:
                self.replay = False
                self.used = prior["usage"]["total_tokens"]
                return prior
            return super().__call__(member, wire)

    spec = read(PLAN)
    model = Retry(
        OLD / f"runtime-Q-{slot}/inference.sock", path, spec["team_tokens"], spec["model"], 320
    )
    point = opening(public(task), model, path)
    (live,) = path.glob("calls/OSA/*/request.json")
    q = read(live)
    assert original["messages"][0] == q["messages"][0] and original["tools"] == q["tools"]
    t = point["timeline"]
    a, b = [e for e in t["events"] if e["event_type"] == "assessment"]
    assert a["request"] == prior["id"] and b["request"] != prior["id"]
    note = dict(
        task=task,
        files={
            **revision(),
            str(Path(__file__).resolve().relative_to(ROOT)): digest(Path(__file__)),
        },
        replayed_first=a["request"],
        new_call=b["request"],
        extra_tokens=b["tokens"],
        accepted=b["status"] == "accepted",
        reason=b.get("reason"),
        plan=t["plan"],
        routes=sorted(edges(t["plan"])),
        removed=read(path / "opening-review.jsonl")["removed_contacts"],
    )
    write(ART / "fields.json", note)
    print(note)


if __name__ == "__main__":
    verify(sys.argv[1])
