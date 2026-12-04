"""Reconcile native model calls, graph versions, public case receipts and legitimate final delivery."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, digest, identity, read, rel, save
import run_adaptation_admission_v276 as gate
import report_verification_design_v273_3 as previous
from close_organization_admission_v273_2 import bundle, changes, test_records
from proworksim.software_public_regressions import is_test_module


def lines(p):
    return [json.loads(s) for s in p.read_bytes().splitlines()] if p.is_file() else []


def account_trace(rec, ep, plan, *, actions=None, index_path=None):
    refs = []
    worker_tools = {}
    msg_index = {}
    strategy_seen = set()
    for channel in ("api", "osa-api"):
        for f in sorted((ep / channel).glob("*/request.json")):
            capture = read(f)
            p = capture["payload"]
            resp = f.with_name("response.json")
            u = f.with_name("usage.json")
            if not resp.is_file() or not u.is_file():
                refs.append(
                    dict(
                        physical=capture["physical_id"],
                        wire=identity(p["wire"]),
                        request=rel(f),
                        channel=channel,
                        missing_response_or_usage=True,
                    )
                )
                continue
            answer = read(resp)
            actor = p["member_id"]
            for call in answer["choices"][0]["message"].get("tool_calls") or []:
                worker_tools[actor, call["id"]] = p["request_id"]
            for m in p["wire"]["messages"]:
                content = m.get("content")
                if not isinstance(content, str):
                    continue
                if m["role"] == "user" and "public_case_receipt" in content:
                    msg_index.setdefault((actor, sha256(content.encode()).hexdigest()), []).append(
                        p["request_id"]
                    )
                if (
                    channel == "osa-api"
                    and m["role"] == "user"
                    and "completed_public_cases" in content
                ):
                    try:
                        strategy_seen.update(
                            x["id"] for x in json.loads(content).get("completed_public_cases", [])
                        )
                    except (ValueError, KeyError, TypeError):
                        pass
            r = dict(
                physical=capture["physical_id"],
                logical=p["request_id"],
                member=actor,
                channel=channel,
                wire=identity(p["wire"]),
                request=rel(f),
                request_sha256=digest(f),
                response_sha256=digest(resp),
                usage_sha256=digest(u),
                tokens=answer["usage"]["total_tokens"],
            )
            refs.append(r)
    with sqlite3.connect("file:" + str(ROOT / plan["account"]) + "?mode=ro", uri=True) as db:
        actual = {
            i: (s, t)
            for i, s, t in db.execute(
                "select id,status,tokens from calls where task=? and arm=?",
                (rec["task"], rec["arm"]),
            )
        }
    captured = {r["physical"] for r in refs}
    matched = sum(actual.get(r["physical"]) == ("settled", r.get("tokens", -1)) for r in refs)
    history = lines(ep / "graph-history.jsonl")
    prior = None
    versions = []
    graph_ok = True
    for h in history:
        graph_ok &= h["predecessor"] == prior
        for kind, link in h["refs"].items():
            p = ep / "graph-objects" / (link + ".json")
            graph_ok &= p.is_file() and identity(read(p)["data"]) == link
        if not versions or versions[-1] != h["version"]:
            versions.append(h["version"])
        prior = h["refs"]
    world = read(ep / "prepared/world/control/state.json")
    event_links = lines(ep / "event-links.jsonl")
    cut = read(ep / "engineering-start.json")["cut"]
    anchor = world["software_events"][cut - 1].get("sequence", cut) if cut else 0
    event_chain = identity(["archive-entry", cut, anchor])
    ev_ok = True
    for x in event_links:
        ev = world["software_events"][x["index"]]
        sig = identity(ev)
        event_chain = identity([event_chain, sig])
        ev_ok &= sig == x["sha256"] and event_chain == x["chain"]
    complete_events = [r["index"] for r in event_links] == list(
        range(cut, len(world["software_events"]))
    )
    acts = []
    if actions is None:
        actions = [
            (o, rel(ep / "boundary.json") + "#/outcomes/" + str(i))
            for i, o in enumerate(read(ep / "boundary.json")["outcomes"])
        ]
    for i, (o, raw) in enumerate(actions, 1):
        d = o.get("decision") or {}
        res = o.get("response") or {}
        tid = d.get("model_tool_call_id")
        acts.append(
            dict(
                step=i,
                actor=o["worker_id"],
                tool=d.get("action"),
                tool_id=tid,
                model_request=worker_tools.get((o["worker_id"], tid)),
                ok=res.get("ok"),
                error=(res.get("error") or {}).get("code")
                if isinstance(res.get("error"), dict)
                else None,
                raw=raw,
            )
        )
    osa = []
    for s in sorted((ep / "decisions").glob("*/state.json")):
        d = read(s.with_name("decision.json"))
        state = read(s)
        key = state["decision_key"]
        phase_ids = [
            v["logical"]
            for v in refs
            if v.get("channel") == "osa-api" and (":osa:" + key + ":") in v.get("logical", "")
        ]
        osa.append(
            dict(
                state=rel(s),
                state_sha256=digest(s),
                receipt_sha256=digest(s.with_name("decision.json")),
                window=s.parent.name,
                key=key,
                before=state["organization_graph"]["version"],
                after=d.get("version_after"),
                status=d["status"],
                provider_requests=phase_ids,
                proposal_sha256=digest(s.with_name("proposal.json"))
                if s.with_name("proposal.json").exists()
                else None,
            )
        )
    deliveries = []
    for row in lines(ep / "case-receipt-audit.jsonl"):
        if row["status"] != "routed":
            continue
        deliveries.append(
            dict(
                **row,
                model_wire={
                    m["member"]: msg_index.get((m["member"], m["sha256"]), [])
                    for m in row["messages"]
                },
                osa_received=row["summary"]["id"] in strategy_seen,
            )
        )
    index_path = index_path or ep / "replay-index-v276.json"
    save(
        index_path,
        dict(
            requests=refs,
            actions=acts,
            osa=osa,
            event_links=rel(ep / "event-links.jsonl"),
            graph_history=rel(ep / "graph-history.jsonl"),
        ),
    )
    return dict(
        provider_attempts=len(refs),
        ledger_rows=len(actual),
        all_paid_bound=matched == len(actual) and set(actual) == captured,
        decisions_with_tools=sum(bool(o["tool"]) for o in acts),
        unmatched_tool_origins=sum(bool(o["tool"]) and o["model_request"] is None for o in acts),
        refusals=sum(o["ok"] is False for o in acts),
        no_tool=sum(not o["tool"] for o in acts),
        osa=osa,
        graph_versions=versions,
        graphs_replay=bool(graph_ok) and versions == list(range(versions[0], versions[-1] + 1)),
        event_replay=bool(ev_ok and complete_events),
        events=len(event_links),
        replay_index=rel(index_path),
        index_sha256=digest(index_path),
        routed=deliveries,
    )


def row(t, plan):
    rec = read(gate.DEST / "live" / (t + ".json"))
    ep = ROOT / rec["episode"]
    spec = plan["cases"][t]
    if rec["status"] != "closed":
        return dict(**rec, met=None)
    trace = account_trace(rec, ep, plan)
    orig = previous.evaluate(t, spec, run=rec)
    end = read(ep / "closure/terminal-code/lock.json")
    base = bundle(ep, spec["source"], spec["tree"])
    final = bundle(ep, end["source_reference"], end["tree_sha256"])
    product_changes = [p for p in changes(base, final) if not is_test_module(p)]
    tests = test_records(ep, final)
    evidence = {}
    legal = ep / "closure/last-legal-delivery/lock.json"
    same_legal = legal.is_file() and all(
        read(legal).get(k) == end.get(k) for k in ("files_sha256", "entry_metadata_sha256")
    )
    if t == gate.prior.SCIKIT:
        evidence = previous.scikit_chain(ep, orig)
        met = evidence["met"]
    elif t == gate.prior.PYLINT:
        names = {}
        for tr in tests:
            if tr["product_differences_from_final"]:
                continue
            for n, v in tr["named_observations"].items():
                if v["changed_test"]:
                    names[n] = dict(
                        original=v.get("original"),
                        candidate=v.get("candidate"),
                        source=tr["source"],
                        request=tr["request"],
                    )
        evidence = dict(
            actual_final_checks=names,
            positive_control=any(
                "nonzero" in n and v["original"] == v["candidate"] == "passed"
                for n, v in names.items()
            ),
            red_original_green_candidate=any(
                "test_zero" in n
                and v["original"] in {"failed", "error"}
                and v["candidate"] == "passed"
                for n, v in names.items()
            ),
        )
        met = evidence["positive_control"] and evidence["red_original_green_candidate"]
    else:
        recovered = [
            r
            for r in trace["routed"]
            if r["summary"]["provenance"].startswith("automatic recovery")
        ]
        voluntary = [
            r
            for r in trace["routed"]
            if r["summary"]["provenance"] == "native member invocation"
            and r["summary"]["group"] == "timed_out"
        ]
        valid = [
            dict(node=n, source=r["source"], request=r["request"], definition=v["definition"])
            for r in tests
            if r["same_final_tree"]
            for n, v in r["named_observations"].items()
            if v.get("candidate") == "passed" and (v.get("definition") or {}).get("cdf_calls")
        ]
        evidence = dict(
            recovered_received=any(r["model_wire"].get(r["summary"]["issuer"]) for r in recovered),
            voluntary_partial_received=any(
                r["model_wire"].get(r["summary"]["issuer"]) for r in voluntary
            ),
            osa_saw_partial=any(r["osa_received"] for r in recovered + voluntary),
            valid_final_checks=valid,
            delivered_same_tree=same_legal,
            partial_arrived_before_return=any(
                r["first_published"] < r["command_returned"] - 1 for r in recovered + voluntary
            ),
        )
        met = all(evidence.values())
    life = read(ep / "work-lifecycle.json")
    return dict(
        task=t,
        met=bool(met),
        usage=rec["usage"],
        termination=rec["termination"],
        wall_seconds=rec["wall_seconds"],
        source=end["source_reference"],
        product_changes=product_changes,
        same_tree_legal_submission=same_legal,
        evidence=evidence,
        trace=trace,
        lifecycle={
            k: dict(
                owner=v.get("owner"),
                epoch=v.get("epoch"),
                state=v.get("state"),
                milestones=v.get("milestones", {}),
            )
            for k, v in life.items()
        },
        official_code_score=None,
    )


def report():
    p = read(gate.PLAN)
    rows = [row(t, p) for t in p["cases"]]
    sdk = all(read(gate.DEST / f)["passed"] for f in ("sdk-membership.json", "sdk-opening-r2.json"))
    replay = all(
        r.get("trace", {}).get("all_paid_bound")
        and r["trace"]["event_replay"]
        and r["trace"]["graphs_replay"]
        and not r["trace"]["unmatched_tool_origins"]
        for r in rows
    )
    new = read(gate.DEST / "controls.json")["pass"]
    save(
        gate.DEST / "verdict.json",
        dict(
            cases={r["task"]: r["met"] for r in rows},
            assessed=len(rows),
            met=sum(r["met"] is True for r in rows),
            sdk=sdk,
            live_stream_controls=new,
            complete_replay=replay,
            admitted=bool(sdk and new and replay and all(r["met"] is True for r in rows)),
            rows=rows,
        ),
    )


if __name__ == "__main__":
    report()
