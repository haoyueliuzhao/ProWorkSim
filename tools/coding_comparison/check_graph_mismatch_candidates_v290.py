"""Regress exposed cross-graph mismatches and a previously missed external patch-apply diagnostic."""

from collections import Counter
from pathlib import Path
import re, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_pattern_sites_v288 import OUT
from organization_learning_v280 import ROOT, read, save, digest
from proworksim.software_graph_mismatch_candidates import candidates


def integration_failure(command, output):
    import shlex

    try:
        words = shlex.split(command.removeprefix("[command]").strip())
        if (
            len(words) == 3
            and Path(words[0]).name in {"sh", "bash", "dash"}
            and words[1] in ("-c", "-lc")
        ):
            words = shlex.split(words[2])
    except ValueError:
        return False
    if words[:2] != ["git", "apply"] or "--check" in words:
        return False
    return bool(
        re.search(
            r"(?im)^(?:error|fatal): [^\n]*(?:does not match index|patch does not apply|already exists in (?:the )?working directory|with conflicts)",
            output,
        )
    )


def run():
    v = ROOT / "artifacts/osa-response-retrieval-v284"
    pan = read(v / "protocol.json")
    rows = {}
    for r in pan["rows"]:
        rows[r["id"]] = candidates(read(ROOT / r["input"]))
    ext = ROOT / "artifacts/osa-anomaly-preparation-v286"
    panel = read(ext / "panel.json")
    origin = read(ext / "cross-family.json")
    known = {x["site"] for x in origin["rows"] if x["confirmed"]}
    external = {}
    for row in panel["windows"]["holdout"]:
        packet = read(ext / "holdout-packets.json")[row["id"]]
        matched = []
        raw = (
            ROOT
            / "runs/coding-baselines-25-20261130/generation/osa-response-retrieval-v284/v286-external"
            / row["source"]
        )
        if raw.exists() and row["lane"] != "team":
            data = read(raw)
            if digest(raw) != row["file_sha256"]:
                raise ValueError("Changed public corpus")
            for e in packet["events"]:
                if e["id"] not in packet["focus_ids"]:
                    continue
                msg = data["messages"][int(e["id"].split(":m")[1])]
                cmd, _, log = msg["content"].partition("\n")
                if integration_failure(cmd, log):
                    matched.append(e["id"])
        external[row["id"]] = matched
    assert not integration_failure(
        "git apply --check example.patch", "error: f.py: does not match index"
    )
    assert not integration_failure("rg conflict", "error: f.py: patch does not apply")
    save(
        OUT / "v290/regression.json",
        dict(
            rows=rows,
            category_counts=Counter(c["category"] for values in rows.values() for c in values),
            presence_sites=sum(bool(v) for v in rows.values()),
            external=external,
            prior_confirmed=list(known),
            recognized_prior=sum(bool(external[k]) for k in known),
            external_alerts=sum(bool(v) for v in external.values()),
            role="Development regression on known cases; external confirmations and organization actions unchanged.",
        ),
    )


if __name__ == "__main__":
    run()
