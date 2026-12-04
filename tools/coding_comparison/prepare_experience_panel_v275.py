"""Register a public-issue-only, task-disjoint organization-experience comparison."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import sys

from prepare_initial_panel_v266 import ROOT, RUN, read, save, source_packet

VERSION = "osa-experience-v275"
ART = ROOT / "artifacts" / VERSION
GEN = RUN / "generation" / VERSION
# These are recruitment strata inferred from the issue. Observed incidents are separate outcomes.
CASES = (
    ("pytest-dev__pytest-6197", "regression_risk", "tries to import any"),
    ("django__django-15375", "dependency_integration", "reproduced it with SQLite"),
    ("scikit-learn__scikit-learn-13142", "verification_gap", "fit_predict(X) and predict(X)"),
    ("astropy__astropy-14539", "multiple_components", "differences between identical files"),
    ("sympy__sympy-16886", "normal_control", "The correct mapping"),
    ("matplotlib__matplotlib-24149", "regression_risk", "when passed only nan data"),
    ("sphinx-doc__sphinx-11510", "dependency_integration", "source-read event"),
    ("pydata__xarray-6461", "verification_gap", "keep_attrs=True"),
    ("pylint-dev__pylint-6528", "multiple_components", "--ignore-paths"),
    ("sphinx-doc__sphinx-9367", "normal_control", "special case of a 1-element tuple"),
    ("django__django-15572", "regression_risk", "normalized using pathlib.Path"),
    ("scikit-learn__scikit-learn-26323", "dependency_integration", "remainder"),
)
ARMS = ("K", "OSA-Base", "OSA-Exp")


def freeze():
    dest = ART / "intake.json"
    if dest.exists():
        return read(dest)
    wanted = {iid for iid, _, _ in CASES}
    configs = {}
    for p in (ROOT / "runs/software-benchmark-v064/full-verified-r1/configs").glob("*.json"):
        c = read(p)
        if c["group_id"] == "DEEPSEEK_PROJECT_B5000K" and c["instance_id"] in wanted:
            if c["instance_id"] in configs:
                raise ValueError("Duplicate configuration")
            configs[c["instance_id"]] = (p, c)
    rows = []
    for i, (iid, stratum, quote) in enumerate(CASES):
        path, c = configs[iid]
        t = c["public_task"]
        issue = t["problem_statement"]
        mapping = read(c["scorer_request_base"]["baseline_mapping"]["path"])
        if not (
            quote in issue
            and c["public_test_entry"]["admitted"]
            and not c["hidden_material_in_actor_payload"]
            and mapping["actor_tree_equals_official_tree"]
            and mapping["dataset_base"] == t["base_commit"]
        ):
            raise ValueError("Public task or base mismatch: " + iid)
        rows.append(
            dict(
                index=i,
                instance_id=iid,
                repo=t["repo"],
                stratum=stratum,
                base_commit=t["base_commit"],
                image_name=c["scorer_request_base"]["image"]["image_id"],
                configuration=dict(
                    path=str(path),
                    bytes=path.stat().st_size,
                    sha256=sha256(path.read_bytes()).hexdigest(),
                ),
                requirements=[
                    dict(id=f"R{j + 1}", exact_public_quote=s)
                    for j, s in enumerate(dict.fromkeys([issue.splitlines()[0], quote]))
                ],
                actor_image=mapping["actor_image_id"],
                actor_head=mapping["actor_head"],
                base_tree=mapping["actor_tree"],
            )
        )
    data = dict(
        version=VERSION,
        rows=rows,
        arms=ARMS,
        selection="Public issue and availability; historical Verified development pool. No hidden result or reference patch used to choose tasks. Never replace on outcomes.",
        strata=dict(Counter(r["stratum"] for r in rows)),
        planned_runs=len(rows) * len(ARMS),
        team_tokens=5_000_000,
        common=dict(
            model="deepseek-flash",
            thinking=False,
            worker_context="T1",
            tools="same managed team",
            correctness="official code and legal delivery",
            initial_state="original repository",
            membership="same native rights for both OSA arms",
        ),
        analysis="Paired by task. Primary experience effect Exp minus Base. Count all planned tasks and distinguish technical unknown. Report logical tokens including opening, duration, cash, supported/cited/activated recommendations and verified products. No experience updates inside this panel.",
    )
    save(dest, data)
    return data


if __name__ == "__main__":
    intake = freeze()
    if sys.argv[1:] == ["sources"]:
        with ThreadPoolExecutor(2) as pool:
            receipts = list(
                pool.map(
                    lambda r: source_packet(
                        r, generation=GEN, artifacts=ART, container_label="proworksim.v275.intake"
                    ),
                    intake["rows"],
                )
            )
        save(ART / "source-receipts.json", receipts)
