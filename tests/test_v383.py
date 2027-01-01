"""Local payload parity and the committed v383 study design."""

import json
from pathlib import Path
from collections import Counter
import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text())


def test_disjoint():
    plan = load(ROOT / "artifacts/local-v383/plan.json")
    old = ROOT / "artifacts/local-v381"
    used = {Path(v["source"]).name for v in load(old / "source.json")["cases"].values()}
    used.update(v["iid"] for v in load(old / "retrieval.json")["confirmation"].values())
    fresh = [v["iid"] for kind in ("writer", "panel") for v in plan[kind].values()]
    assert len(set(fresh)) == len(fresh) == 58 and used.isdisjoint(fresh)
    assert Counter(x["group"] for x in plan["panel"].values()) == dict(
        opening=10, candidate=10, other=10, control=4
    )
    assert Counter(x["arm"] for x in plan["calls"].values()) == dict(R=24, S=24, B=68, A=68, Q=68)


def test_identical_except_treatment():
    folder = ROOT / "runs/v383/requests"
    if not folder.exists():
        pytest.skip("Local request archive absent")
    plan = load(ROOT / "artifacts/local-v383/plan.json")
    for w in plan["writer"]:
        a, b = [load(folder / (w + k + ".json")) for k in "RS"]
        assert b["messages"][0]["content"].startswith(a["messages"][0]["content"])
        assert b["messages"][1:] == a["messages"][1:] and a["max_tokens"] == b["max_tokens"]
    for q, x in plan["panel"].items():
        for seed in "12":
            keys = [q + seed + a for a in "BAQ"]
            assert len({plan["calls"][k]["seed"] for k in keys}) == 1
            b, a, m = [load(folder / (k + ".json")) for k in keys]
            if not x["ids"]:
                assert x["group"] == "control" and a == m == b
            else:
                body = json.loads(a["messages"][1]["content"])
                cards = body.pop("experience")
                a["messages"][1]["content"] = json.dumps(body, ensure_ascii=False)
                assert a == b
                body["experience"] = [{k: v for k, v in r.items() if k != "action"} for r in cards]
                assert all("action" in r for r in cards)
                a["messages"][1]["content"] = json.dumps(body, ensure_ascii=False)
                assert a == m
