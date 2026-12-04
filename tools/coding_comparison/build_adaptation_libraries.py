"""Reconstruct event/obligation/product outcomes, and freeze separate initial-graph and response stores."""

from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, GEN, ROOT, digest, identity, read, rel, repo, save
from freeze_adaptation_windows import HIST, RUNDIR
from proworksim.software_adaptation_memory import ExperienceStore, features, response_features

DEST = ART / "libraries"
PACKETS = GEN / "public-openings"
ADA = ART / "ada"


def make_packet(task, ep):
    supplied = ROOT / "artifacts/osa-initial-v266/inputs" / (task + ".json")
    if supplied.is_file():
        p = read(supplied)
    else:
        src = read(ep / "actor/source-manifest.json")["tasks"][0]
        base = read(ep / "actor/initial-tree.json")
        files = base["files"]
        issue = src["problem_statement"]
        words = set(re.findall(r"\b[A-Za-z_]\w{3,}\b", issue))
        common = {
            "from",
            "test",
            "None",
            "True",
            "False",
            "class",
            "import",
            "return",
            "this",
            "that",
            "when",
            "with",
            "self",
            "pandas",
            "print",
            "raise",
        }
        words -= common
        candidates = []
        for path, body in files.items():
            if not path.endswith(".py") or not isinstance(body, str) or len(body) > 700000:
                continue
            declarations = re.findall(r"^(?:\s{0,8})(?:class|def)\s+([A-Za-z_]\w*)", body, re.M)
            overlap = sorted(words & set(declarations), key=lambda x: (-len(x), x))[:5]
            stem = Path(path).stem
            score = (
                (100 if path in issue else 0)
                + sum(min(len(x), 18) for x in overlap)
                + (8 if stem in words else 0)
            )
            if score:
                candidates.append((-score, path, overlap))
        code = [
            dict(
                id="F" + str(i + 1),
                path=path,
                public_symbols=syms,
                basis="issue names and original source declarations",
            )
            for i, (_, path, syms) in enumerate(sorted(candidates)[:8])
        ]
        module = {x[:-3].replace("/", "."): x for x in files if x.endswith(".py")}
        edges = []
        for f in code:
            for line, text in enumerate(files[f["path"]].splitlines(), 1):
                m = re.match(r"\s*from\s+([\w.]+)\s+import\b", text)
                if m and m[1] in module:
                    edges.append(
                        dict(
                            id="E" + str(len(edges) + 1),
                            source=f["path"],
                            target=module[m[1]],
                            line=line,
                            rank="static_candidate",
                        )
                    )
                    break
        lines = [
            s.strip()
            for s in issue.splitlines()
            if len(s.strip()) > 15 and not s.lstrip().startswith(("```", "http://", "https://"))
        ]
        anchors = (
            lines[:1]
            + [
                s
                for s in lines[1:]
                if re.search(r"should|expect|instead|when|must|want|error", s, re.I)
            ]
        )[:4]
        if not anchors:
            anchors = [issue.strip()[:260]]
        c = read(ep / "actor/create-intent.json")["configuration"]
        p = dict(
            task=task,
            repo=repo(task),
            base_commit=src["source_identity"]["base_commit"],
            base_tree=src["tree_sha256"],
            issue=issue,
            code=code,
            relations=edges,
            confirmed_prerequisites=[],
            obligations=[
                dict(id="R" + str(i + 1), exact_public_quote=s[:380])
                for i, s in enumerate(dict.fromkeys(anchors))
            ],
            test_entry=c["public_test_entry"]["argv"],
            member_pool=[
                dict(
                    id=m,
                    available=True,
                    capability="same coding model; own workspace edits and public tests",
                )
                for m in ("member_001", "member_002")
            ],
            team_tokens=5000000,
            final_signer="member_001",
        )
    return dict(
        p,
        candidate_member=dict(
            id="member_003",
            active=False,
            eligible=True,
            conditions="distinct executable work, an accessible recipient, funded action and an exit condition",
        ),
    )


def source_events(ep):
    path = ep / "prepared/world/control/state.json"
    world = read(path)
    events = world.get("software_events", [])
    groups = Counter()
    items = []
    index = {}
    for i, e in enumerate(events):
        kind = e.get("kind", "")
        groups[kind] += 1
        # Native immutable objects and reachability. Keep the original event pointer for fields not in this projection.
        v = {
            k: e[k]
            for k in (
                "sequence",
                "kind",
                "actor_id",
                "logical_time",
                "operation_id",
                "task_id",
                "patch_id",
                "from_member",
                "to_member",
                "recipient",
                "producer",
                "receiver",
                "owner",
                "previous_owner",
                "source_reference",
                "files_sha256",
                "entry_metadata_sha256",
                "decision",
                "evidence_id",
                "delivery_id",
                "test_sequence",
            )
            if k in e and isinstance(e[k], (str, int, bool, dict))
        }
        v["raw_index"] = i
        items.append(v)
        if v.get("patch_id"):
            index.setdefault(v["patch_id"], []).append(v.get("sequence"))
    return dict(
        source=rel(path),
        raw_count=len(events),
        type_counts=dict(groups),
        events=items,
        patch_event_index=index,
    )


def deliveries(assignment):
    products = assignment.get("artifacts", []) + assignment.get("native_products", [])
    return dict(
        formed=bool(products),
        adopted=any(x.get("adoptions") for x in products),
        verified=any(x.get("verification_ids") or x.get("verified") is True for x in products),
        products=[
            {
                k: p[k]
                for k in (
                    "id",
                    "kind",
                    "actor",
                    "producer",
                    "receiver",
                    "source",
                    "source_reference",
                    "version",
                    "verification_ids",
                    "adoptions",
                    "verified",
                )
                if k in p
            }
            for p in products
        ],
    )


def reconstruct():
    f = HIST / "raw-projections.json"
    runs = read(HIST / "archives.json")
    if f.exists():
        return read(f)
    seen = set()
    rows = []
    for rk, r in runs.items():
        ep = ROOT / r["episode"]
        task = r["task"]
        if task not in seen:
            p = make_packet(task, ep)
            save(PACKETS / (task + ".json"), p)
            seen.add(task)
        projection = RUNDIR / "world-history" / (rk + ".json")
        if not projection.exists():
            save(projection, source_events(ep))
        native = read(projection)
        b = read(ep / "boundary.json")
        tests = list((ep / "public-test-rpc").glob("*/response.json"))
        assignments = (
            read(ep / "assignment-ledger.json")
            if (ep / "assignment-ledger.json").is_file()
            else None
        )
        mapped = {
            a["assignment_id"]: dict(
                producer=a.get("producer_id"),
                recipient=a.get("receiver_id"),
                packages=a.get("work_package_ids"),
                cutoff=a.get("after_sequence"),
                from_version=a.get("graph_from"),
                to_version=a.get("graph_to"),
                expected=a.get("expected"),
                **deliveries(a),
            )
            for a in (assignments if isinstance(assignments, list) else [])
        }
        decisions = []
        for q in sorted((ep / "decisions").glob("*/decision.json")):
            sfile = q.with_name("state.json")
            if not sfile.is_file():
                continue
            s = read(sfile)
            d = read(q)
            key = d.get("key") or s["decision_key"]
            decisions.append(
                dict(
                    step=int(q.parent.name),
                    key=key,
                    state=rel(sfile),
                    receipt=rel(q),
                    before=d.get("version_before"),
                    after=d.get("version_after"),
                    status=d["status"],
                    operations=[o["operation"] for o in d.get("completed", [])],
                    features=response_features(s),
                    assignment=mapped.get(key),
                    future_outcome=r["outcome"],
                )
            )
        rows.append(
            dict(
                run=rk,
                task=task,
                repository=repo(task),
                source=rel(projection),
                raw_events=native["raw_count"],
                types=native["type_counts"],
                worker_actions=len(b["outcomes"]),
                refusals=sum((o.get("response") or {}).get("ok") is False for o in b["outcomes"]),
                public_test_commands=len(tests),
                assignment_tracking_available=isinstance(assignments, list),
                decisions=decisions,
                native_opening=rel(ep / "opening.json")
                if (ep / "opening.json").is_file()
                else None,
                outcome=r["outcome"],
            )
        )
    data = dict(
        rows=rows,
        tasks=len(seen),
        raw_event_rows=sum(r["raw_events"] for r in rows),
        actions=sum(r["worker_actions"] for r in rows),
        public_commands=sum(r["public_test_commands"] for r in rows),
        note="Raw event rows are per archived trajectory and can include inherited prefixes. They are not unique tasks or independent successes.",
    )
    save(f, data)
    return data


def compact_outcome(r):
    return {
        k: v
        for k, v in r["outcome"].items()
        if k in {"code", "delivery", "tokens", "nanoyuan", "wall_seconds"}
    }


def build():
    if (DEST / "freeze.json").exists():
        return
    idx = read(HIST / "index.json")
    data = reconstruct()
    fr = read(ADA / "frozen.json")
    stores = {s: ExperienceStore(s) for s in ["mapping", "response"]}
    cards = defaultdict(list)
    for row in data["rows"]:
        if idx["repositories"][row["repository"]] != "discovery":
            continue
        task = row["task"]
        features0 = features(read(PACKETS / (task + ".json")))
        opening = row["native_opening"]
        if opening:
            o = read(ROOT / opening)
            ops = sorted({x["operation"] for x in o["operations"]})
            topology = ops or ["KEEP"]
            fact = dict(
                task=task,
                repository=repo(task),
                source=opening,
                public_packet=rel(PACKETS / (task + ".json")),
                before=o["before"],
                after=o["after"],
                conditions=features0,
                topology=topology,
                outcome=compact_outcome(row),
            )
            cards[("mapping", tuple(topology), tuple(features0))].append(fact)
        for d in row["decisions"]:
            if d["status"] not in {"CHANGE", "KEEP"}:
                continue
            state = read(ROOT / d["state"])
            trigger = state["project_graph"].get("trigger") or {}
            if trigger.get("type") in (None, "normal"):
                continue
            ops = sorted(set(d["operations"]))
            fact = dict(
                task=task,
                repository=repo(task),
                source=d["receipt"],
                context=d["state"],
                conditions=d["features"],
                topology=ops or ["KEEP"],
                trigger={k: trigger.get(k) for k in ("type", "id", "reason", "step")},
                version=[d["before"], d["after"]],
                assignment=d["assignment"],
                outcome=compact_outcome(row),
            )
            cards[("response", tuple(ops or ["KEEP"]), tuple(d["features"]))].append(fact)
    for (stage, ops, feats), facts in sorted(cards.items()):
        rid = identity(["capacity-v1", stage, ops, feats])[:16]
        store = stores[stage]
        structured = list(ops) if list(ops) != ["KEEP"] else []
        advice = (
            "Retain ownership while the incumbent has an executable next step."
            if not structured
            else "Consider the observed composition "
            + ", ".join(ops)
            + " only if scoped work, access, a recipient and a later verification opportunity exist."
        )
        boundary = "The matching traces establish feasibility or occurrence. Outcome correlation does not identify improvement. Check current roles, actual version and resources."
        conditions = list(feats) or ["no_discriminating_public_feature"]
        store.apply(
            "ADD",
            rid,
            dict(
                source=facts[0]["source"],
                conditions=conditions,
                advice=advice,
                operations=structured,
                level="E2",
                boundary=boundary,
            ),
        )
        live = store.rules[rid]
        live["observations"] = [dict(evidence="E1", **f) for f in facts]
        live["unknowns"] = ["effect relative to the unchanged organization"]
        # Preserve genuine negative observations without treating unsuccessful tasks as causal damage.
        live["counterobservations"] = [
            dict(
                source=f["source"],
                task=f["task"],
                interpretation="same antecedent/action with failed formal delivery; attribution unknown",
            )
            for f in facts
            if f["outcome"]["delivery"] is False
        ]
        live["tested_counterexamples"] = []
        live["evidence_task_count"] = len({v["task"] for v in facts})
    for s, store in stores.items():
        save(DEST / (s + ".json"), store.export())
    # Discovery hypotheses with no executed response remain separate from action recommendations.
    save(
        DEST / "open-response-hypotheses.json",
        dict(discovered=fr["hypotheses"], eligible=fr["eligible"], experimental_response_only=True),
    )
    save(
        DEST / "freeze.json",
        dict(
            versions={s: st.export()["version"] for s, st in stores.items()},
            source=rel(HIST / "raw-projections.json"),
            source_digest=digest(HIST / "raw-projections.json"),
            supports="discovery repositories only; code/delivery stored only as post-task outcomes and never exported to OSA",
            counts={s: len(st.rules) for s, st in stores.items()},
            old_scale="v274 E3 (proposal only) remains unverified; it does not migrate to effect evidence. Historic E2 remains a hypothesis, and no current E3 effect is asserted.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["raw"]:
        reconstruct()
    else:
        build()
