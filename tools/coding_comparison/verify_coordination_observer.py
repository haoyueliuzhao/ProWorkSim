"""Freeze, replay and blind-review the public coordination observer on historical worker actions."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_campaign as campaign
from adaptation_campaign import ROOT, account, digest, identity, read, rel, repo, save
from freeze_adaptation_windows import legacy_action
import review_adaptation_windows as review
from proworksim import software_coordination_observer as coordination
from proworksim import software_public_actions as projection
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_open_anomalies import seeds

VERSION = "osa-coordination-observer-v277-2"
ART = ROOT / "artifacts" / VERSION
GEN = campaign.RUN / "generation" / VERSION
PLAN = ART / "protocol.json"
OLD = campaign.ART
PARTS = ("discovery", "revision", "holdout")
PANEL_VERSIONS = (217, 218, 219, 223, 227, 228, 229, 241, 243, 246)
NATURAL = 48
ENRICHED = 16
SALT = "coordination-observer-v277-2-blind-panel"


def archived():
    history = read(OLD / "history/index.json")
    runs = read(OLD / "history/archives.json")
    for part in PARTS:
        for w in history["windows"]:
            if w["split"] == part:
                run = runs[w["run"]]
                yield {
                    **w,
                    "source": run["episode"] + "/boundary.json",
                    "sha256": run["boundary_sha256"],
                }


def sources(excluded):
    # Only the native result's task identity and evidence of actual model use enter eligibility.
    # One trajectory per task prevents paired branches from sharing prefix events between test windows.
    choices = defaultdict(list)
    for version in PANEL_VERSIONS:
        base = ROOT / "runs" / f"software-benchmark-v{version}"
        for f in sorted(base.glob("*/*/*/boundary.json")):
            ep = f.parent
            if any("sdk" in p or p == "restored" for p in ep.relative_to(base).parts):
                continue
            result = ep / "result.json"
            ledger = ep / "model-ledger/ledger.json"
            if not (result.is_file() and ledger.is_file()):
                continue
            task = read(result).get("instance_id")
            if not task or task in excluded or (read(ledger).get("known_actual_tokens") or 0) <= 0:
                continue
            if len(read(f).get("outcomes", ())) < 8:
                continue
            choices[task].append((version, identity([SALT, rel(f)]), f))
    return {k: min(v, key=lambda row: (-row[0], row[1]))[2] for k, v in choices.items()}


def events(row, raw, decoder):
    return [decoder(v, i) for i, v in enumerate(raw[row["first"] - 1 : row["last"]], row["first"])]


def round_robin(pools, maximum):
    tasks = sorted(pools, key=lambda k: identity([SALT, k]))
    return [
        pools[t][n]
        for n in range(max((len(x) for x in pools.values()), default=0))
        for t in tasks
        if n < len(pools[t])
    ][:maximum]


def new_panel():
    excluded = {r["task"] for r in read(OLD / "history/archives.json").values()}
    full, pools = {}, {}
    for task, f in sources(excluded).items():
        raw = read(f)["outcomes"]
        path = rel(f)
        full[path] = raw
        bound = digest(f)
        available = []
        for start in range(0, len(raw) - 3, 8):
            end = min(start + 8, len(raw))
            wid = identity([SALT, path, start, end])[:18]
            available.append(
                dict(
                    id=wid,
                    first=start + 1,
                    last=end,
                    task=task,
                    repository=repo(task),
                    source=path,
                    sha256=bound,
                )
            )
        pools[task] = sorted(available, key=lambda w: identity([SALT, w["id"]]))
    natural = round_robin(pools, NATURAL)
    used = {w["id"] for w in natural}
    # A second, explicitly enriched stress set. Selection uses any raw tool rejection, never the new predicate.
    eligible = {
        t: [
            w
            for w in ws
            if w["id"] not in used
            and any(e["status"] == "refused" for e in events(w, full[w["source"]], legacy_action))
        ]
        for t, ws in pools.items()
    }
    extra = round_robin(eligible, ENRICHED)
    return [dict(w, split="fresh_random") for w in natural] + [
        dict(w, split="fresh_refusal") for w in extra
    ]


def predict(facts):
    watcher = coordination.CoordinationObserver()
    alerts, transitions = {}, []
    for i, e in enumerate(facts):
        changes = watcher.observe(e)
        transitions.extend(changes)
        for v in changes:
            if v["status"] == "candidate":
                alerts[v["id"]] = v
        for kind, ids in seeds(facts[: i + 1]):
            k = identity([kind, ids])
            alerts.setdefault(
                k, dict(id=k, pattern=kind, observed=ids, step=e["step"], status="candidate")
            )
    return dict(alerts=list(alerts.values()), transitions=transitions, current=watcher.current())


def freeze():
    if PLAN.exists():
        return read(PLAN)
    old = list(archived())
    fresh = new_panel()
    cash = account()
    protected = read(OLD / "protocol.json")["protected_nanoyuan"]
    material = [
        Path(__file__),
        Path(coordination.__file__),
        Path(projection.__file__),
        ROOT / "src/proworksim/software_open_anomalies.py",
        ROOT / "src/proworksim/software_osa_events_v264.py",
        ROOT / "src/proworksim/software_assignment_policy.py",
        ROOT / "tools/coding_comparison/adaptation_runtime.py",
    ]
    p = dict(
        version=VERSION,
        implementation={rel(f): digest(f) for f in material},
        historical=old,
        fresh=fresh,
        excluded_original_tasks=47,
        seed=SALT,
        selection=dict(
            versions=PANEL_VERSIONS,
            random=NATURAL,
            separate_refusal_stress=ENRICHED,
            rule="Latest eligible native archive per previously unseen task, opaque-hash tie/order, task-round-robin nonoverlapping chunks of 4 to 8 actions. The stress sample takes remaining windows containing any refusal. No model result, score or detector in selection.",
        ),
        endpoint="Primary: any alert actually emitted by the last action and sharing reference evidence in a CONFIRMED window. Score candidates and NORMAL false alarms separately. Record later observed recovery without deleting an alert. UNKNOWN remains unscored. A detection is not a warranted or successful reorganization.",
        review="One window per call. Two independent, order-blind DeepSeek Flash nonthinking contexts see public receipts, no predictions, outcomes, repository/task identities or counterpart opinions. Third call on finding disagreement, incompatible evidence or missing votes. Evidence must be chronological and in-window. References are model judgments.",
        original_report=digest(OLD / "ada/sequence/evaluation.json"),
        opening_account=cash,
        protected_nanoyuan=protected,
        spending_ceiling=min(cash["paid"] + 4_000_000_000, cash["ceiling"] - protected),
    )
    save(PLAN, p)
    return p


def capture(plan):
    store = ART / "predictions.json"
    if store.exists() and (ART / "blind-packets.json").exists():
        return
    if any(digest(ROOT / k) != v for k, v in plan["implementation"].items()):
        raise ValueError("The detector or assessment changed after the panel was frozen")
    raw, packets, preds = {}, {}, {}
    for row in plan["historical"] + plan["fresh"]:
        path = row["source"]
        if path not in raw:
            if digest(ROOT / path) != row["sha256"]:
                raise ValueError("Archive identity changed")
            raw[path] = read(ROOT / path)["outcomes"]
        facts = events(row, raw[path], projection.public_action)
        former = events(row, raw[path], legacy_action)
        wid = row["id"]
        preds[wid] = dict(
            **predict(facts),
            previous=[dict(pattern=k, observed=ids) for k, ids in seeds(former)],
            decoded_only=[dict(pattern=k, observed=ids) for k, ids in seeds(facts)],
            projections=[
                dict(
                    id=a["id"],
                    before=b.get("error"),
                    after=a.get("error"),
                    source=a.get("error_source"),
                    family=a.get("exception_family"),
                )
                for a, b in zip(facts, former, strict=True)
                if a["status"] == "refused"
            ],
        )
        if row["split"].startswith("fresh_"):
            # Omit UUIDs and paths to archives/tasks; per-window event IDs identify the original receipts.
            packets[wid] = dict(
                id=wid, events=[{k: v for k, v in e.items() if k != "command_id"} for e in facts]
            )
    save(ART / "blind-packets.json", packets)
    save(store, preds)


def review_fresh(*, output=1000):
    plan = freeze()
    capture(plan)
    packets = read(ART / "blind-packets.json")
    prediction_hash = digest(ART / "predictions.json")
    paid = clone_function(campaign.paid, {**vars(campaign), "PLAN": PLAN, "GEN": GEN, "V": VERSION})

    def query(role, wid, opinions=()):
        packet = packets[wid]
        schema = deepcopy(review.LABEL)
        schema["properties"]["id"] = {"enum": [wid]}
        schema["properties"]["evidence_ids"]["items"] = {
            "enum": [x["id"] for x in packet["events"]]
        }
        material = {"window": packet}
        if opinions:
            material["independent_opinions"] = opinions
        rec = paid(role, wid, review.PROMPTS[role], material, schema, output=output)
        ans = rec.get("answer")
        return ans if ans and ans["id"] == wid and review.validate(ans, packet) else None

    todo = [(r, k) for k in packets for r in ("reader-A", "reader-B")]
    with ThreadPoolExecutor(8) as pool:
        votes = dict(zip(todo, pool.map(lambda x: query(*x), todo), strict=True))
    ref = {}
    disputed = []
    for k in packets:
        a, b = votes["reader-A", k], votes["reader-B", k]
        agree = (
            a
            and b
            and a["finding"] == b["finding"]
            and (
                a["finding"] != "CONFIRMED"
                or a["layer"] == b["layer"]
                and set(a["evidence_ids"]) & set(b["evidence_ids"])
            )
        )
        ref[k] = dict(first=a, second=b)
        if agree:
            ref[k].update(
                label=dict(a, evidence_ids=sorted(set(a["evidence_ids"] + b["evidence_ids"]))),
                provenance="two_independent_votes",
            )
        else:
            disputed.append(k)
    with ThreadPoolExecutor(8) as pool:
        judges = pool.map(
            lambda k: query("adjudicator", k, [v for v in ref[k].values() if v]), disputed
        )
        for k, j in zip(disputed, judges, strict=True):
            ref[k].update(
                third=j,
                label=j or dict(finding="UNKNOWN", evidence_ids=[], reason="unresolved review"),
                provenance="adjudicated" if j else "unavailable",
            )
    save(ART / "blind-reference.json", dict(predictions_frozen=prediction_hash, rows=ref))


def evaluate():
    p = freeze()
    capture(p)
    pred = read(ART / "predictions.json")
    rows = p["historical"] + p["fresh"]
    reference = {
        k: v["label"]
        for part in PARTS
        for k, v in read(OLD / f"blind-review/final/{part}.json").items()
    }
    fresh = ART / "blind-reference.json"
    if fresh.is_file():
        review_file = read(fresh)
        if review_file["predictions_frozen"] != digest(ART / "predictions.json"):
            raise ValueError("Predictions changed after review")
        reference.update({k: v["label"] for k, v in review_file["rows"].items()})
    scored, splits = {}, {}
    for part in (*PARTS, "fresh_random", "fresh_refusal"):
        counts = Counter()
        for row in (r for r in rows if r["split"] == part and r["id"] in reference):
            wid = row["id"]
            label = reference[wid]
            rec = pred[wid]
            for x in rec["projections"]:
                counts["refusals"] += 1
                counts["changed_reason"] += int(x["before"] != x["after"])
                counts["explicit_unclassified"] += int(x["after"] == "unclassified_exception")
            finding = label["finding"]
            counts[finding] += 1

            def related(hit):
                return finding == "CONFIRMED" and bool(
                    set(hit["observed"]) & set(label["evidence_ids"])
                )

            for key in ("previous", "decoded_only", "alerts"):
                hits = rec[key]
                linked = [x for x in hits if related(x)]
                counts[key + "_linked_windows"] += bool(linked)
                counts[key + "_flagged_windows"] += bool(hits)
                counts[key + "_normal_windows"] += bool(hits) and finding == "NORMAL"
                counts[key + "_unknown_windows"] += bool(hits) and finding == "UNKNOWN"
                counts[key + "_unlinked_confirmed_windows"] += (
                    bool(hits) and finding == "CONFIRMED" and not linked
                )
                counts[key + "_total"] += len(hits)
                counts[key + "_linked"] += len(linked)
                counts[key + "_unknown"] += len(hits) if finding == "UNKNOWN" else 0
            scored[wid] = dict(
                split=part,
                task=row["task"],
                finding=finding,
                evidence=label["evidence_ids"],
                reason=label["reason"],
                predicted=[x["pattern"] for x in rec["alerts"]],
                matched=[x["pattern"] for x in rec["alerts"] if related(x)],
            )
        splits[part] = dict(counts)
    with sqlite3.connect(
        "file:" + str(ROOT / p["opening_account"]["ledger"]) + "?mode=ro", uri=True
    ) as db:
        billing = {
            s: dict(calls=n, tokens=t, nanoyuan=v)
            for s, n, t, v in db.execute(
                "select status,count(*),sum(tokens),sum(amount) from calls where arm in (?,?,?) group by status",
                [VERSION + "-" + r for r in ("reader-A", "reader-B", "adjudicator")],
            )
        }
    save(
        ART / "evaluation.json",
        dict(
            splits=splits,
            fresh_tasks=len({x["task"] for x in p["fresh"]}),
            fresh_repositories=len({x["repository"] for x in p["fresh"]}),
            historical_result_unchanged=digest(OLD / "ada/sequence/evaluation.json")
            == p["original_report"],
            billing=billing,
            account=account(),
            rows=scored,
        ),
    )


if __name__ == "__main__":
    {"freeze": lambda: capture(freeze()), "review": review_fresh, "evaluate": evaluate}[
        sys.argv[1]
    ]()
