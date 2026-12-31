"""Aggregate only reviewed non-patch findings, never infer a finding from a message."""

from source_v377 import ART, LOCAL, read, fixed, digest
from evidence_v376 import rates
from collections import Counter


def main():
    ids = read(ART / "blind-index.json")
    all_rows = []
    seen = set()
    refs = 0
    for j in range(3):
        msgs = read(LOCAL / f"messages-{j}.json")
        judgments = read(LOCAL / f"assessment-{j}.json")
        assert set(msgs) == set(judgments) and not seen.intersection(msgs)
        seen.update(msgs)
        for task, rows in judgments.items():
            messages = {x["id"]: x["seen_by_A"] for x in msgs[task]["messages"]}
            assert (
                set(messages)
                == set(ids[task]["reports"])
                == {k for row in rows for k in row["refs"]}
            )
            refs += len(messages)
            for row in rows:
                shown = [messages[k] for k in row["refs"] if messages[k] is not None]
                all_rows.append(dict(row, match=task, presented=min(shown, default=None)))
    assert seen == set(ids) and refs == 233
    findings = [x for x in all_rows if "excluded" not in x]
    for item in findings:
        for k in ("effective", "timely", "usage", "issue_closed"):
            assert item[k] is None or type(item[k]) is bool
    out = dict(
        texts=refs,
        review_sessions=3,
        pairs_with_text=len(seen),
        atomic=len(findings),
        excluded=len(all_rows) - len(findings),
        rates=rates(findings),
        direct_evidence=[x for x in findings if x["effective"] and x["usage"]],
        review_digest=digest(all_rows),
        annotation="One blinded Codex review per packet; correct-use rates apply to deduplicated text findings only, not draft patches or all D0 trajectories.",
    )
    fixed(ART / "information.json", out)
    fixed(LOCAL / "all-ratings.json", all_rows)
    print(out["rates"])
    for x in out["direct_evidence"]:
        print(x["match"], x["refs"], x["evidence"][:120])


if __name__ == "__main__":
    main()
