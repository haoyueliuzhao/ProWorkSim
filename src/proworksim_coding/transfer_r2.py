"""Pure public-state projection for offline and live retrieval. Unknown facts never pass a gate."""

from collections import Counter
from math import log, sqrt
from functools import lru_cache
import json, os, struct
from pathlib import Path
import re


def state(data, tools, events, *, retrieval=False):
    current = data["owner_tree"]
    peers = {k: v for k, v in data["members"].items() if k != "A" and v.get("status") == "active"}
    pending = [
        x
        for x in data["pending_returns"]
        if x["member"] in peers
        and (x.get("latest_artifact") or x.get("last_receipt") or x.get("unseen"))
    ]
    open_jobs = {k: v["task"] for k, v in data["members"].items() if v.get("status") == "active"}
    view = data["progress_view"]
    checks = data["open_checks"]
    tr = list(dict.fromkeys(x["kind"] for x in data["triggers"]))
    signals = set(view.get("signals", []))
    recent = [e for e in events if e["actor"] == "A" and e["event_type"] == "artifact_checkpoint"]
    last_change = max(
        (x["event_id"] for x in recent if x["status"] in ("created", "applied", "reverted")),
        default=0,
    )
    conflict = any(x["status"] == "conflict" and x["event_id"] > last_change for x in recent)
    reqs = data["requirements"]
    facts = set()

    def mark(name, x):
        if x:
            facts.add(name)

    mark("solo", not peers)
    mark("peers", peers)
    mark("multiple_peers", len(peers) > 1)
    mark("multiple_requirements", len(set(reqs.values())) >= 2)
    # Require both an explicit edge condition and a separately stated positive path.
    edge = r"\b(?:empty|invalid|error|fail(?:s|ure)?|missing|without|unchanged|existing|idempotent|backward|preserve|null|none|fallback|not|never|unavailable)\b"
    scopes = [v.lower() for v in reqs.values() if len(v.split()) >= 6]
    mark(
        "independent_scopes",
        retrieval
        and any(re.search(edge, v) for v in scopes)
        and any(
            not re.search(edge, v) and re.search(r"\b(?:must|should|shall|can|allow|support)\b", v)
            for v in scopes
        ),
    )
    mark("candidate", data.get("candidate_id"))
    mark("no_candidate", not data.get("candidate_id"))
    mark("owner_changed", data["owner_progress"].get("changed"))
    mark("active_return", pending)
    mark("has_report", data.get("reported_to_owner"))
    mark("unreturned", "unreturned" in signals)
    mark("review_gap", "review_gap" in tr)
    mark("blocked", "blocked" in signals or "blocker" in tr)
    mark("conflict", conflict)
    mark("fresh_draft", "patch" in tr)
    mark("pending_recheck", checks.get("pending_rechecks"))
    mark("open_failure", checks.get("open_failures"))
    mark("no_current_check", data.get("candidate_id") and not checks.get("current_checks"))
    mark("current_check", checks.get("current_checks"))
    mark("repeated", "repeated_check" in signals or "repeated_input" in tr)
    mark("closing", "closing" in tr or data["team_budget_left"] < 1000000)
    mark("has_time", "closing" not in facts and data["team_budget_left"] >= 1000000)
    mark(
        "awaiting_peer",
        any(
            dep.get("consumer") == "A"
            and dep.get("producer") == q["member"]
            and dep.get("assignment") == q["assignment"]
            and dep.get("status") == "waiting"
            for dep in data.get("work_dependencies", [])
            if isinstance(dep, dict)
            for q in pending
        ),
    )
    mark("routable", "ROUTE" in tools)
    mark("adopted", view.get("last_adoption") and view["last_adoption"].get("tree") == current)
    mark(
        "owner_active",
        data["members"]["A"]["progress"].get("state") not in (None, "blocked", "starting", "stuck")
        and data["owner_progress"].get("steps", 0) > 0,
    )
    mark("progress_gap", "no_new_product" in tr)
    mark("recent_report", "report" in tr)
    mark("completion", "completion" in tr)
    mark("opening", "start" in tr)
    return dict(
        facts=sorted(facts),
        triggers=tr,
        tools=sorted(tools),
        remaining=data["team_budget_left"],
        task=dict(
            issue=data["issue"],
            requirements=reqs,
            work_dependencies=data.get("work_dependencies", []),
            environment_issues=data.get("dependencies", []),
        ),
        evidence=dict(
            signals=sorted(signals),
            reports=data.get("reported_to_owner", []),
            failures=checks["open_failures"][:2],
            rechecks=checks.get("pending_rechecks", [])[:2],
        ),
        artifact=dict(
            tree=current,
            candidate=data.get("candidate_id"),
            current_checks=checks.get("current_checks", [])[:2],
            conflict=conflict,
        ),
        organization=dict(
            active={
                k: {x: v[x] for x in ("product", "input_case", "objective") if x in v}
                for k, v in open_jobs.items()
            },
            pending=pending,
        ),
    )


def terms(x):
    return [
        w
        for w in re.findall(r"[a-z]{3,}", x.lower())
        if w
        not in {
            "the",
            "and",
            "consider",
            "offered",
            "that",
            "when",
            "for",
            "with",
            "than",
            "only",
            "from",
            "while",
            "not",
            "already",
            "are",
            "before",
            "through",
            "appropriate",
        }
    ]


def unit(v):
    mag = sqrt(sum(x * x for x in v)) or 1
    return tuple(x / mag for x in v)


class StaticVectors:
    """Local input embeddings only. No generation, network or sentence encoder."""

    def __init__(self, folder):
        p = Path(folder)
        self.vocab = json.loads((p / "vocab.json").read_text())
        key = "model.language_model.embed_tokens.weight"
        name = json.loads((p / "model.safetensors.index.json").read_text())["weight_map"][key]
        self.f = (p / name).open("rb")
        size = int.from_bytes(self.f.read(8), "little")
        info = json.loads(self.f.read(size))[key]
        self.n, self.width = info["shape"]
        assert info["dtype"] == "BF16" and self.width == 4096
        self.start = 8 + size + info["data_offsets"][0]
        self.lookup = lru_cache(8192)(self._read)

    def _read(self, w):
        i = self.vocab.get("Ġ" + w, self.vocab.get(w))
        if i is None or i >= self.n:
            return ()
        buf = os.pread(self.f.fileno(), self.width * 2, self.start + i * self.width * 2)
        return unit(
            [struct.unpack("<f", b"\0\0" + buf[j : j + 2])[0] for j in range(0, len(buf), 32)]
        )

    def encode(self, words):
        rows = [v for w in sorted(set(words)) if (v := self.lookup(w))]
        return unit([sum(x) for x in zip(*rows)])


def eligible(c, s):
    return (
        c["operation"] in s["tools"]
        and set(c["requires"]) <= set(s["facts"])
        and c["trigger"] in s["triggers"]
    )


class Ranker:
    def __init__(self, cards, encoder=None, *, contextual=False):
        self.contextual = contextual
        self.cards = cards
        self.encoder = encoder
        self.docs = {
            c["id"]: Counter(terms(" ".join([c["action"], c["expected"], *c["requires"]])))
            for c in cards
        }
        assert len(self.docs) == len(cards)
        df = Counter(w for d in self.docs.values() for w in d)
        self.idf = {w: log(1 + (len(cards) - n + 0.5) / (n + 0.5)) for w, n in df.items()}
        self.avg = sum(sum(d.values()) for d in self.docs.values()) / max(len(cards), 1) or 1
        self.vectors = {k: encoder.encode(d) for k, d in self.docs.items()} if encoder else {}

    def retrieve(self, s, history):
        history = list(history)
        seen = {i for e in history for i in e.get("experience_ids", [])}
        if self.contextual:
            # Same material, same problem: suppress. A genuinely new owner tree can merit one reminder.
            counts = Counter(i for e in history for i in e.get("experience_ids", []))
            seen = {
                i
                for j, e in enumerate(history)
                for i in e.get("experience_ids", [])
                if j >= len(history) - 2
                or e.get("retrieval_tree") == s["artifact"]["tree"]
                or counts[i] >= 2
            }
            facts = set(s["facts"])
            if "owner_changed" in facts and "blocked" not in facts and "fresh_owner_edit" in facts:
                facts.add("owner_active")
            s = dict(s, facts=sorted(facts))
        words = set(
            terms(
                json.dumps(
                    [
                        s["task"]["issue"][:1300],
                        s["task"]["requirements"],
                        s["organization"]["active"],
                        s["facts"],
                        s["evidence"]["signals"],
                        s.get("owner_known", []),
                    ],
                    ensure_ascii=False,
                )
            )
        )
        vec = self.encoder.encode(words) if self.encoder else ()
        ranked = []
        for c in self.cards:
            k = c["id"]
            if k in seen:
                continue
            exact = c["trigger"] in s["triggers"]
            if not eligible(c, s):
                # A source trigger is not always a necessary condition. Relax only
                # for explicitly state-based records; never relax tool or fact gates.
                if not (
                    self.contextual
                    and c["trigger"] in {"candidate", "no_new_product", "review_gap"}
                    and c["operation"] in s["tools"]
                    and set(c["requires"]) <= set(s["facts"])
                    and "opening" not in s["facts"]
                ):
                    continue
            d = self.docs[k]
            bm = sum(
                self.idf[w] * d[w] * 2.5 / (d[w] + 1.5 * (0.25 + 0.75 * sum(d.values()) / self.avg))
                for w in sorted(d.keys() & words)
            )
            sim = sum(a * b for a, b in zip(vec, self.vectors.get(k, ())))
            score = 0.25 * min(4, len(c["requires"])) + bm / (5 + bm) + 0.25 * sim
            if self.contextual:
                score += 0.2 * exact
                if not exact and bm < 2:
                    continue
            ranked.append(
                dict(
                    id=k,
                    score=round(score, 7),
                    bm25=round(bm, 6),
                    similarity=round(sim, 6),
                    requires=c["requires"],
                    operation=c["operation"],
                    trigger=c["trigger"],
                )
            )
        ranked.sort(key=lambda a: -a["score"])
        selected = []
        types = set()
        for item in ranked:
            if item["trigger"] in types:
                continue
            c = next(c for c in self.cards if c["id"] == item["id"])
            selected.append(
                {
                    k: c[k]
                    for k in (
                        "id",
                        "trigger",
                        "action",
                        "expected",
                        "recipient",
                        "unless",
                        "latest_useful_stage",
                        "requires",
                    )
                }
            )
            types.add(item["trigger"])
            if len(selected) == 2:
                break
        return selected, dict(
            retrieval_tree=s["artifact"]["tree"],
            matched_ids=[x["id"] for x in ranked],
            ranked=ranked[:3],
            available_facts=s["facts"],
        )
