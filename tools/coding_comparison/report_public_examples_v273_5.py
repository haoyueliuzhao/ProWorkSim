"""Keep genuinely new episodes separate from unchanged, previously paid regression witnesses."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
import run_public_examples_v273_5 as study
import report_verification_design_v273_3 as analysis
from proworksim.software_public_example_graph import expression_nodes


def indexed_requests(ep, receipt_rows):
    certified = {(r["member"], r["payload_sha256"]) for r in receipt_rows}
    requests = set()
    cards = set()
    numbers = set()
    for q in (ep / "api").glob("*/request.json"):
        p = read(q)["payload"]
        if p.get("usage_id") != "agent" or not q.with_name("response.json").is_file():
            continue
        for m in p["wire"]["messages"]:
            text = m.get("content")
            if (
                m["role"] != "user"
                or not isinstance(text, str)
                or '"public_issue_examples"' not in text
            ):
                continue
            signature = sha256(text.encode()).hexdigest()
            if (p["member_id"], signature) not in certified:
                continue
            packet = json.loads(text)["public_issue_examples"]
            requests.add(p["request_id"])
            cards.add(signature)
            numbers.add(packet["total_examples"])
    return dict(
        settled_requests_with_index=len(requests),
        distinct_index_messages=len(cards),
        public_example_counts=sorted(numbers),
    )


def collect():
    plan = read(study.PLAN)
    previous = read(study.parent.ART / "final-verdict.json")
    data = []
    evidence = {}
    for witness in plan["unchanged_witnesses"]:
        t = witness["task"]
        s = plan["cases"][t]
        issue = read(s["row"]["configuration"]["path"])["public_task"]["problem_statement"]
        if len(expression_nodes(issue)) >= 2:
            raise ValueError("Unchanged-case witness no longer applicable")
        data.append(
            dict(
                task=t,
                provenance="unchanged v273.3 case-view path",
                engineering=previous["criteria"][t],
                previous_receipt=str(
                    (study.parent.ART / "runs" / study.parent.DESIGN / (t + ".json")).relative_to(
                        ROOT
                    )
                ),
                new_calls=0,
            )
        )
    for q in plan["slots"]:
        t, a = q["task"], q["arm"]
        rec = read(study.ART / "runs" / a / (t + ".json"))
        row, obs = analysis.one(t, a, rec, plan["cases"][t])
        if rec["status"] == "closed":
            row["index_exposure"] = indexed_requests(ROOT / rec["episode"], row["messages"])
        row["provenance"] = "new prospective native continuation"
        data.append(row)
        evidence[t] = obs
    save(study.ART / "assertion-evidence.json", evidence)
    save(
        study.ART / "observations.json",
        dict(
            rows=data,
            planned_new=len(plan["slots"]),
            previous_witnesses=len(plan["unchanged_witnesses"]),
        ),
    )


def seal():
    p = read(study.PLAN)
    obs = read(study.ART / "observations.json")
    review = read(study.ART / "assertion-review.json")
    evidence = read(study.ART / "assertion-evidence.json")
    criteria = {}
    evidence_types = {}
    for r in obs["rows"]:
        t = r["task"]
        evidence_types[t] = r["provenance"]
        if r["provenance"].startswith("unchanged"):
            criteria[t] = r["engineering"]
            continue
        verdict = review[t]
        status = verdict["verdict"]
        if status not in {"met", "unmet", "technical_unknown"}:
            raise ValueError("Unrecognized engineering endpoint")
        if status != "technical_unknown" and r["status"] != "closed":
            raise ValueError("No closed native trial")
        if status == "met":
            if not r["index_exposure"]["distinct_index_messages"]:
                raise ValueError("Indexed treatment not seen")
            if t == study.parent.SYMPY:
                selection = next(
                    x for x in evidence[t]["tests"] if x["request"] == verdict["public_request"]
                )
                case = selection["named_observations"][verdict["node"]]
                if (
                    case["candidate"] != "passed"
                    or not case.get("definition")
                    or not verdict.get("public_requirement_and_assertion")
                ):
                    raise ValueError("Missing actual CDF behavior evidence")
        criteria[t] = status
    if set(criteria) != set(p["cases"]):
        raise ValueError("Incomplete qualification")
    with sqlite3.connect("file:" + str(ROOT / p["ledger"]) + "?mode=ro", uri=True) as db:
        current, pending = db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()
    save(
        study.ART / "final-verdict.json",
        dict(
            admitted=all(v == "met" for v in criteria.values()),
            criteria=criteria,
            evidence_types=evidence_types,
            observations_sha256=study.parent.file_sha(study.ART / "observations.json"),
            assertion_sha256=study.parent.file_sha(study.ART / "assertion-evidence.json"),
            review_sha256=study.parent.file_sha(study.ART / "assertion-review.json"),
            formal_worker_runs_at_adjudication=0,
            ledger_settled_nanoyuan=current,
            pending_nanoyuan=pending,
            remaining_nanoyuan=p["cash_ceiling_nanoyuan"] - current - pending,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["seal"]:
        seal()
    else:
        collect()
