"""Scripted SDK check. Same work across two conditions; no model or new benchmark score."""

from native_v377 import ART, OLD, RAW, pro, fixed, read, r
from check_v376 import Script, run
from tempfile import TemporaryDirectory
from pathlib import Path
import json


class Check(Script):
    def __init__(self, cards):
        super().__init__("D")
        self.lessons = cards
        self.transfer_v377 = bool(cards)
        self.seen_cards = []

    def __call__(self, m, wire):
        if m == "OSA":
            data = json.loads(wire["messages"][1]["content"])
            self.seen_cards += [x["id"] for x in data.get("experience", [])]
        else:
            text = json.dumps(wire)
            assert "v377_control_only" not in text and "X377" not in text
        return super().__call__(m, wire)


def verify():
    i = RAW[76]["instance_id"]
    row = read(OLD / "cal.json")["pro"][i]
    task = dict(pro.public(i, row), restart=True)
    out = []
    for enabled in [False, True]:
        model = Check(
            [
                dict(
                    id="X377",
                    trigger="start",
                    action="v377_control_only",
                    recipient="A",
                    expected="report",
                    latest_useful_stage="early",
                    unless="no need",
                )
            ]
            if enabled
            else []
        )
        with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
            d = Path(tmp) / "demo"
            term = run(task, "D0", model, d)
            ev = read(d / "timeline.json")
            ids = [
                x for e in ev if e["event_type"] == "partner_decision" for x in e["experience_ids"]
            ]
            assert ids == model.seen_cards == (["X377"] if enabled else [])
            assert (
                term["finished"]
                and model.calls["B"]
                and len([e for e in ev if e["event_type"] == "handoff_at_exit"]) == 2
            )
            out.append(
                dict(
                    enabled=enabled,
                    actors=dict(model.calls),
                    osa_card_ids=ids,
                    ops=[
                        e.get("operation") for e in ev if e["event_type"] == "organization_result"
                    ],
                )
            )
    assert out[0]["ops"] == out[1]["ops"]
    fixed(ART / "sdk.json", dict(ok=True, scripted=True, control=out))
    print(out)


if __name__ == "__main__":
    verify()
