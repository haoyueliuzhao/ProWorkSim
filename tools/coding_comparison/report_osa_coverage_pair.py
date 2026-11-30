"""Audit actual shared-state branch identity, independent endpoints and physical charges."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
VERSION = "osa-coverage-v1"
OUT = RUN / "generation" / VERSION
ART = ROOT / "artifacts" / VERSION


def read(p):
    return json.loads(p.read_bytes()) if p.is_file() else {}


def score_path(iid, method):
    original = RUN / "scores" / VERSION / method / iid / "score.json"
    if iid != "pylint-dev__pylint-4970" or method.split("-")[0] not in {"current", "coverage"}:
        return original
    evidence = read(ART / "pylint-memory-rescore.json")
    if not evidence:
        return original
    prediction = read(OUT / method / iid / "prediction.json")
    arm = method.removesuffix("-delivery")
    digest = sha256(prediction["model_patch"].encode()).hexdigest()
    if digest != evidence["patch_sha256"][method] or digest != evidence["patch_sha256"][arm]:
        raise ValueError("Rescore prediction identity mismatch")
    return ROOT / evidence["scores"][arm]["receipt"]


def report():
    cases = {}
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        cash = dict(db.execute("select status,sum(amount) from calls group by status"))
        cap = read(ROOT / "artifacts/coding-baselines-25-20261130/closeout25-authority.json")[
            "cap_nanoyuan"
        ]
        for iid in read(ART / "protocol.json")["order"]:
            if not (OUT / "prefix" / iid).exists():
                continue
            case = cases[iid] = {}
            for arm in ("prefix", "current", "coverage"):
                ep = OUT / arm / iid / "episode"
                res = read(ep / "result.json")
                status = res.get("status", "running" if ep.exists() else "not_started")
                events = (
                    [
                        json.loads(l)
                        for l in (ep / "coverage-lifecycle.jsonl").read_text().splitlines()
                    ]
                    if (ep / "coverage-lifecycle.jsonl").exists()
                    else []
                )
                costs = db.execute(
                    "select status,count(*),sum(tokens),sum(amount) from calls where method=? and task=? group by status",
                    (VERSION + "/" + arm, iid),
                ).fetchall()
                case[arm] = dict(
                    status=status,
                    error=res.get("error"),
                    progress=read(ep / "progress.json"),
                    costs=costs,
                    checkpoint=read(ep / "fork.json").get("proof", {}).get("checkpoint_identity"),
                    decisions=res.get("decisions", []),
                    prefix_tokens=res.get("prefix_tokens"),
                    lifecycle=len(events),
                    official_code=read(score_path(iid, arm)).get(
                        "resolved"
                    ),
                    delivery=read(
                        score_path(iid, arm + "-delivery")
                    ).get("resolved"),
                )
            ids = {case[x]["checkpoint"] for x in ("current", "coverage") if case[x]["checkpoint"]}
            if len(ids) > 1:
                raise ValueError("Mismatched branch identity")
    return dict(cases=cases, cash_nanoyuan=cash, available_nanoyuan=cap - sum(cash.values()))


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
