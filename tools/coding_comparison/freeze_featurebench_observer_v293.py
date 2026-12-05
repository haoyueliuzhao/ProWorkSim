"""Freeze prospective observer predictions before each independent split is released."""

import hashlib
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_featurebench_states_v292 import DEST, ROOT, RUN, freeze_file, identity, read


def publication_requests(state):
    project = state["project_graph"]
    org = state["organization_graph"]
    access = state.get("execution_access") or {}
    obligations = state["obligation_graph"]
    results = []
    for finding in (project.get("peer_findings") or {}).get("open", []):
        sender, recipient = finding.get("sender"), finding.get("recipient")
        if sender == recipient or any(org["members"].get(m) != "live" for m in (sender, recipient)):
            continue
        writable = access.get(recipient, {}).get("editable")
        if not isinstance(writable, list):
            continue
        for message in finding.get("excerpts", []):
            if not isinstance(message, str) or not re.search(
                r"\b(?:implement in your|please implement|you (?:implement|publish)|publish via)\b",
                message,
                re.I,
            ):
                continue
            # A mere mention of a patch API has no recipient, scope or directive.
            match = re.search(r"""\bfix_patch\(task_ids=\[["']([\w.-]+)["']\]\)""", message)
            if not match:
                continue
            scope = match[1]
            if (
                scope in writable
                or obligations.get(scope, {}).get("owner") != sender
                or org["work"].get(scope, {}).get("completed") is not False
            ):
                continue
            results.append(
                dict(
                    kind="requested_patch_without_write_access",
                    scope=scope,
                    sender=sender,
                    recipient=recipient,
                    sequence=finding["sequence"],
                    evidence=identity(finding),
                    version=finding.get("sender_version"),
                    organization_version=org["version"],
                    project_node=identity(project),
                    obligation_node=identity(obligations),
                    organization_node=identity(org),
                    paths=["peer_findings.open", "permissions", "obligations", "organization.work"],
                    dimensions=["D2", "D3"],
                    impact="A live recipient received a scoped patch request but cannot edit the named package.",
                    alternative="The sender may still carry the implementation or a writable subpackage may cover the same work.",
                    compatible_options=[
                        k
                        for k, c in state["candidates"].items()
                        if any(op["dimension"] in ("D2", "D3") for op in c["operations"])
                    ],
                    requires_impact_review=True,
                )
            )
    return results


def lock(split):
    prior = {"revision": "discovery", "holdout": "revision"}[split]
    path = DEST / ("observer-" + split + ".json")
    if path.exists():
        return
    previous_sites = sorted((DEST / "blind" / ("mismatch-" + prior)).glob("*.json"))
    assert len(previous_sites) == 20
    previous = {}
    for f in previous_sites:
        refs = {}
        for rater in ["deepseek", "codex"]:
            ballot = DEST / "ballots" / ("mismatch-" + prior) / rater / f.name
            if ballot.exists():
                refs[rater] = {"vote": identity(read(ballot))}
            elif (
                rater == "deepseek"
                and (
                    ex := DEST
                    / "unsettled-review"
                    / ("mismatch-" + prior)
                    / rater
                    / (f.stem + "-bound-options-v2.json")
                ).exists()
            ):
                refs[rater] = {"missing": identity(read(ex))}
            else:
                raise RuntimeError("Prerequisite judgment absent: " + str(ballot))
        previous[f.stem] = refs
    predictions = {}
    sites = sorted((DEST / "blind" / ("mismatch-" + split)).glob("*.json"))
    assert len(sites) == 20
    for f in sites:
        saved = read(DEST / "predictions" / f.name)
        state = read(ROOT / saved["state"])
        assert identity(state) == saved["hash"]
        predictions[f.stem] = {
            "original": saved["baseline_candidates"],
            "additional": publication_requests(state),
        }
    freeze_file(
        path,
        dict(
            split=split,
            prior=prior,
            prior_seals=previous,
            predictions=predictions,
            revision="Discovery-based narrow additional candidate for a directed publication request on a nonwritable package; baseline retained. Requires independent judgment of impact.",
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        ),
    )


if __name__ == "__main__":
    lock(sys.argv[1])
