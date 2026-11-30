"""Summarize a live or finished matched retest, including ungraded tasks."""

import json
import sqlite3
from verified25_provider import ROOT, RUN

PANEL = json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())["rows"]


def report():
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        for method in ("OpenHands-Single", "Agentless", "MAGIS", "OSA-P2.2", "OSA-P2.2-delivery"):
            resolved = known = locked = errors = started = scoring_unknown = 0
            for row in PANEL:
                iid = row["instance_id"]
                out = RUN / "generation/r3" / method / iid
                receipt = RUN / "scores/r3" / method / iid / "score.json"
                locked += (out / "prediction.json").is_file()
                started += out.is_dir()
                state = out / "status.json"
                errors += state.is_file() and "technical_unknown" in json.loads(state.read_text())
                if receipt.is_file():
                    result = json.loads(receipt.read_text())["resolved"]
                    scoring_unknown += result is None
                    known += isinstance(result, bool)
                    resolved += result is True
            tokens, settled, holds = db.execute(
                """select coalesce(sum(case when status='settled' then tokens end),0),
                coalesce(sum(case when status='settled' then amount end),0),
                coalesce(sum(case when status='pending' then amount end),0)
                from calls where method=?""",
                ("r3/" + method,),
            ).fetchone()
            print(
                json.dumps(
                    dict(
                        method=method,
                        planned=len(PANEL),
                        started=started,
                        locked=locked,
                        graded=known,
                        passed=resolved,
                        generation_errors=errors,
                        scoring_unknown=scoring_unknown,
                        remaining_ungraded=len(PANEL) - known,
                        actual_tokens=tokens,
                        cost_yuan=settled / 1e9,
                        pending_yuan=holds / 1e9,
                    )
                )
            )


if __name__ == "__main__":
    report()
