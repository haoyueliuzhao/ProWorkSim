"""Paired retrieval, independent labels, passive observation and physical expense accounting."""

from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_featurebench_states_v292 import DEST, ROOT, RUN, PLAN, read, identity, index, save

RATERS = ("codex", "deepseek")
ARMS = ("R0", "R1", "R2", "R3")


def div(a, b):
    return a / b if b else None


def agreement(pairs):
    n = len(pairs)
    if not n:
        return dict(n=0, observed=None, kappa=None)
    left, right = (Counter(row[i] for row in pairs) for i in range(2))
    same = sum(a == b for a, b in pairs)
    exp = sum(x * right[k] for k, x in left.items())
    return dict(
        n=n,
        same=same,
        observed=same / n,
        kappa=div(same * n - exp, n * n - exp),
        cells={a + "/" + b: v for (a, b), v in sorted(Counter(pairs).items())},
    )


def ballot(stage, rater, key):
    p = DEST / "ballots" / stage / rater / (key + ".json")
    return read(p) if p.exists() else None


def measures(rows, arm, rater=None):
    ct = Counter()
    for row in rows:
        selected = set(row["choices"][arm])
        label = row["reference"] if rater is None else row["votes"][rater]
        yes = {k for k in label if label[k] == "applicable"}
        no = {k for k in label if label[k] == "inapplicable"}
        ct.update(
            sites=1,
            positive=len(yes),
            returned=len(selected),
            tp=len(selected & yes),
            fp=len(selected & no),
            uncertain=len(selected - yes - no),
            empty=int(not selected),
            tokens=row["tokens"][arm],
        )
        if all(v == "no_observed_need" for v in row["needs"].values()):
            ct["normal"] += 1
            ct["normal_keep_or_empty"] += int(
                not selected or selected == {"KEEP"} and "KEEP" in yes
            )
    return dict(
        counts=dict(ct),
        recall=div(ct["tp"], ct["positive"]),
        precision=div(ct["tp"], ct["tp"] + ct["fp"]),
        f1=div(2 * ct["tp"], ct["positive"] + ct["tp"] + ct["fp"]),
        normal=div(ct["normal_keep_or_empty"], ct["normal"]),
    )


def position_diagnostic(rows):
    """Post hoc diagnostic on frozen recommendations, without any new decisions or workers."""
    counters = defaultdict(Counter)
    for row in rows:
        for arm in ARMS:
            for rank, option in enumerate(row["choices"][arm], 1):
                counts = counters[f"{arm}-{rank}"]
                verdict = row["reference"][option]
                counts[verdict] += 1
                if verdict == "applicable":
                    counts["keep_hit" if option == "KEEP" else "change_hit"] += 1
    return {k: dict(v) for k, v in counters.items()}


def retrieval(predictions, archived=None):
    rows = []
    need_pairs = []
    fit_pairs = []
    invalid = []
    for p in predictions:
        if "v292" not in p["roles"]:
            continue
        key = p["key"]
        n = [ballot("need", r, key) for r in RATERS]
        f = [ballot("fit", r, key) for r in RATERS]
        if all(n):
            need_pairs.append(tuple(x["ballot"]["verdict"] for x in n))
        if not all(n) or not all(f):
            continue
        votes = {r: {k: v["verdict"] for k, v in x["votes"].items()} for r, x in zip(RATERS, f)}
        a, b = votes.values()
        assert a.keys() == b.keys()
        ref = {k: a[k] if a[k] == b[k] else "disputed" for k in a}
        fit_pairs.extend((a[k], b[k]) for k in a)
        state = archived[key] if archived is not None else read(ROOT / p["state"])
        choices = {
            arm: list(dict.fromkeys(h["choice"] for h in v["hits"])) for arm, v in p["arms"].items()
        }
        for arm, items in choices.items():
            assert len(items) <= 2 and p["arms"][arm]["incremental"] <= 180
            for k in items:
                if k not in a:
                    invalid.append([key, arm, k])
                index.bind(state, k)
        rows.append(
            dict(
                site=key,
                repo=p["repo"],
                stage=p["phase"],
                needs=dict(zip(RATERS, need_pairs[-1])),
                votes=votes,
                reference=ref,
                choices=choices,
                tokens={a: p["arms"][a]["incremental"] for a in ARMS},
            )
        )
    repos = {
        k: {a: measures([r for r in rows if r["repo"] == k], a) for a in ARMS}
        for k in sorted({r["repo"] for r in rows})
    }
    positive = [m for m in repos.values() if m["R2"]["recall"] is not None]
    return dict(
        rows=rows,
        agreement_need=agreement(need_pairs),
        agreement_fit=agreement(fit_pairs),
        pooled={a: measures(rows, a) for a in ARMS},
        position_diagnostic=position_diagnostic(rows),
        by_repo=repos,
        macro_recall={
            a: mean(m[a]["recall"] for m in positive) if positive else None for a in ARMS
        },
        informative_repos=len(positive),
        wins=sum(m["R3"]["recall"] > m["R2"]["recall"] for m in positive),
        invalid=invalid,
        rater_sensitivity={r: {a: measures(rows, a, r) for a in ARMS} for r in RATERS},
    )


def observation(predictions):
    result = {}
    for split in ("discovery", "revision", "holdout"):
        stage = "mismatch-" + split
        frozen = (
            read(DEST / ("observer-" + split + ".json"))["predictions"]
            if split != "discovery"
            else {}
        )
        rows = []
        for p in predictions:
            if "v293-" + split not in p["roles"]:
                continue
            k = p["key"]
            raters = {r: ballot(stage, r, k) for r in RATERS}
            original = p["baseline_candidates"]
            added = frozen.get(k, {}).get("additional", [])
            if frozen:
                assert original == frozen[k]["original"]
            rows.append(
                dict(
                    site=k,
                    repo=p["repo"],
                    task=p["task"],
                    step=p["opportunity"],
                    votes={r: x["verdict"] if x else "missing" for r, x in raters.items()},
                    categories={r: x["category"] if x else None for r, x in raters.items()},
                    original=[v["kind"] for v in original],
                    additional=[v["kind"] for v in added],
                )
            )
        counts = Counter()
        for r in rows:
            a, b = r["votes"].values()
            flagged = bool(r["original"] or r["additional"])
            counts["flagged"] += flagged
            if a == b and a in ("normal", "confirmed"):
                counts[a] += 1
                counts[a + "_flagged"] += flagged
            else:
                counts["unresolved"] += 1
        result[split] = dict(
            rows=rows,
            counts=dict(counts),
            agreement=agreement(
                [tuple(r["votes"].values()) for r in rows if "missing" not in r["votes"].values()]
            ),
            normal_false_positive_rate=div(counts["normal_flagged"], counts["normal"]),
            positive_window_flag_rate=div(counts["confirmed_flagged"], counts["confirmed"]),
        )
    return result


def audit_relations():
    from freeze_featurebench_observer_v293 import publication_requests

    rows = []
    controls = []
    for f in sorted((DEST / "predictions").glob("*.json")):
        p = read(f)
        stages = [k.removeprefix("v293-") for k in p["roles"] if k.startswith("v293-")]
        if not stages:
            continue
        s = read(ROOT / p["state"])
        pg = s["project_graph"]
        stage = stages[0]
        if stage == "discovery":
            extra = publication_requests(s)
            for candidate in extra:
                # Same positive event with restored permission should clear this exact alert.
                t = deepcopy(s)
                t["execution_access"][candidate["recipient"]]["editable"].append(candidate["scope"])
                assert not any(
                    x["evidence"] == candidate["evidence"] for x in publication_requests(t)
                )
                controls.append(
                    dict(
                        site=f.stem,
                        repo=p["repo"],
                        task=p["task"],
                        step=p["opportunity"],
                        kind=candidate["kind"],
                        permission_restored_clears=True,
                    )
                )
        for c in p["baseline_candidates"]:
            key = c["request"]
            scope = c["scope"]
            request = next(x for x in pg["channel_requests"] if x["id"] == key)
            wp = pg["work_product_states"][scope]
            explicit = pg.get("triggering_channel_message") or {}
            assert c["evidence"] == identity(
                [request, wp, explicit if explicit.get("request") == key else None]
            )
            assert (
                c["kind"] == "collaboration"
                and request["status"] == "pending"
                and wp["state"] == "BLOCKED"
            )
            assert any(
                b.get("request") == key and b.get("reason") == "ungranted_channel"
                for b in wp["open_blockers"]
            )
            assert (
                request["sender"] == c["sender"]
                and request["recipient"] == c["recipient"]
                and scope in request["tasks"]
            )
            rows.append(
                dict(
                    site=f.stem,
                    split=stage,
                    sequence=p["opportunity"],
                    scope=scope,
                    request=key,
                    dimensions=c["dimensions"],
                    requires_impact_review=c["requires_impact_review"],
                )
            )
    save(DEST / "relation-audit.json", dict(reference_checks=rows, discovery_only_replay=controls))


def audit_collection(plan):
    rows = []
    for task in plan["rows"]:
        i = task["index"]
        receipt = read(DEST / "receipts" / f"{i}.json")
        log = RUN / "workers" / str(i) / "episode/runtime/experience.jsonl"
        counts = Counter()
        steps = 0
        if log.exists():
            with log.open() as src:
                for line in src:
                    if '"tool_call"' not in line and '"organization_population"' not in line:
                        continue
                    event = json.loads(line)
                    v = event["payload"]
                    if event["kind"] == "organization_population":
                        steps = max(steps, v.get("opportunities", 0))
                    elif event["kind"] == "tool_call" and isinstance(v, dict):
                        action = v.get("action", "")
                        response = v.get("response") or {}
                        if response.get("ok") is True:
                            counts[action] += 1
        rows.append(
            dict(
                index=i,
                repo=task["repo"],
                task=task["instance_id"],
                phase=task["phase"],
                status=receipt["status"],
                main=receipt.get("main"),
                observed_opportunities=steps,
                successful_tools=counts,
            )
        )
    return rows


def money(plan):
    ledger = ROOT / plan["opening_account"]["ledger"]
    accounts = defaultdict(Counter)
    with sqlite3.connect(f"file:{ledger}?mode=ro", uri=True) as db:
        for arm, status, amount, usage in db.execute(
            "select arm,status,amount,usage from calls where arm glob 'v292-*'"
        ):
            g = accounts[arm.removeprefix("v292-")]
            g[status] += 1
            if status == "settled":
                u = json.loads(usage)
                g.update(
                    nano_yuan=amount,
                    input=u["prompt_tokens"],
                    output=u["completion_tokens"],
                    cache=u.get("prompt_cache_hit_tokens", 0),
                )
            elif status == "pending":
                g["reserved_nano_yuan"] += amount
    total = sum((Counter(v) for v in accounts.values()), Counter())
    assert total["nano_yuan"] + total["reserved_nano_yuan"] <= plan["batch_yuan"] * 10**9
    return dict(total=dict(total), by_role=dict(accounts))


def main():
    audit_relations()
    plan = read(PLAN)
    preds = [read(f) for f in sorted((DEST / "predictions").glob("*.json"))]
    # Preserve the exact public states for offline replay independent of scratch storage.
    with (
        (DEST / "public-states.jsonl.gz").open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as out,
    ):
        for p in preds:
            state = read(ROOT / p["state"])
            assert identity(state) == p["hash"]
            out.write(
                (
                    json.dumps(
                        dict(site=p["key"], hash=p["hash"], state=state),
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                    + "\n"
                ).encode()
            )
    save(
        DEST / "results.json",
        dict(
            collection=audit_collection(plan),
            retrieval=retrieval(preds),
            observation=observation(preds),
            money=money(plan),
        ),
    )


def verify_archive():
    saved = read(DEST / "results.json")
    predictions = [read(f) for f in sorted((DEST / "predictions").glob("*.json"))]
    with gzip.open(DEST / "public-states.jsonl.gz", "rt") as bundle:
        archived = {entry["site"]: entry["state"] for line in bundle if (entry := json.loads(line))}
    assert set(archived) == {p["key"] for p in predictions}
    assert all(identity(archived[p["key"]]) == p["hash"] for p in predictions)
    assert saved["retrieval"] == retrieval(predictions, archived)
    assert saved["observation"] == observation(predictions)
    source = Path(__file__).with_name("freeze_featurebench_observer_v293.py")
    for split in ("revision", "holdout"):
        contract = read(DEST / f"observer-{split}.json")
        assert hashlib.sha256(source.read_bytes()).hexdigest() == contract["source_sha256"]
        for site, raters in contract["prior_seals"].items():
            for rater, record in raters.items():
                assert record["vote"] == identity(
                    ballot("mismatch-" + contract["prior"], rater, site)
                )
    print(
        f"Verified {len(archived)} public snapshots, both split locks, retrieval and observation results."
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify-archive"]:
        verify_archive()
    else:
        main()
