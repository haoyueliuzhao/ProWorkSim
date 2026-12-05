"""Cross-family evaluation of matched organization decisions; anonymize the cards and outcomes."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import random
import re
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_memory_v283 as trial
import review_organization_openings_v281 as prev
from organization_learning_v280 import GEN, ROOT, design, read, save, digest, identity
from jsonschema import Draft202012Validator

OUT = trial.OUT / "blind"
LABELS = ("p", "q", "r", "s")
REVIEW = """Judge four anonymous proposals for the same public software organization state. Use only the public situation, permitted alternatives and what the anonymous proposals actually offer. For each dimension score 0 (unsupported/wrong), 1 (plausible/partial), 2 (specific/justified), or -1 (cannot assess). Assess public grounding, an executable next action with access and resources, preserving unresolved work, and the expected new value versus ordinary continuation. KEEP can be excellent when appropriate. Multiple workers or references are not inherently useful. Flag only clear responsibility conflicts or clear resource waste. Identical visible proposals should get the same ratings. Explain each judgment with a particular fact or obligation. Historical memory exposure, hidden tests and actual work/official outcomes are not supplied."""


def rubric():
    return design.object_of(
        **{
            k: design.object_of(
                scores=design.object_of(
                    **{d: {"type": "integer", "minimum": -1, "maximum": 2} for d in trial.MEASURES}
                ),
                faults=design.array(
                    design.strings(("role_conflict", "clear_resource_waste")), uniqueItems=True
                ),
                reason=design.TEXT,
            )
            for k in LABELS
        }
    )


def redact(v, card_ids):
    if isinstance(v, list):
        return [redact(x, card_ids) for x in v]
    if isinstance(v, dict):
        return {
            k: redact(x, card_ids)
            for k, x in v.items()
            if k not in {"organization_experience", "experience_cards"}
        }
    if isinstance(v, str):
        for cid in card_ids:
            v = v.replace(cid, "[reference]")
        return " ".join(
            s
            for s in re.split(r"(?<=[.?!])\s+", v)
            if not re.search(r"(?i)historical card|experience card|retrieved memor|past memor", s)
        )
    return v


def packets():
    f = OUT / "packets.json"
    if f.exists():
        return read(f)
    if read(trial.OUT / "generation.json")["actual"] != 80:
        raise ValueError("All original decision identities required")
    spec = read(trial.OUT / "protocol.json")
    secret = GEN / "v283" / "review-key.json"
    if not secret.exists():
        save(secret, dict(salt=secrets.token_hex(24)))
    salt = read(secret)["salt"]
    mapping = {}
    masked = {}
    for row in spec["rows"]:
        stable = identity([trial.SALT, row["stage"], row["task"]])[:16]
        key = identity([salt, stable])[:14]
        arms = list(trial.ARMS)
        random.Random(int(identity([salt, stable, "permutation"]), 16)).shuffle(arms)
        src = read(ROOT / row["input"])
        state = {
            k: v
            for k, v in src.items()
            if k not in {"condition", "base_commit", "repo", "task", "decision_key", "base_hash"}
        }
        if "candidates" in state:
            state["candidates"] = {
                k: {
                    z: x
                    for z, x in j.items()
                    if z
                    in {
                        "operations",
                        "artifact",
                        "producer",
                        "consumer",
                        "role_product",
                        "reserved_worker_actions",
                        "base_version",
                        "target_version",
                    }
                }
                for k, j in state["candidates"].items()
            }
        opts = {}
        for label, arm in zip(LABELS, arms):
            value = read(trial.OUT / "decisions" / arm / (stable + ".json"))
            proposal = value.get("proposal") or {}
            if row["stage"] == "opening":
                proposal = {k: v for k, v in proposal.items() if k != "reason"}
            opts[label] = dict(
                proposal=redact(proposal, [c["id"] for c in value["cards"]]),
                native_status=value["status"],
            )
        masked[key] = dict(id=key, phase=row["stage"], public_state=state, proposals=opts)
        mapping[key] = dict(
            site=stable, repo=row["repo"], phase=row["stage"], arms=dict(zip(LABELS, arms))
        )
        save(GEN / "v283-independent" / (key + ".json"), masked[key])
    save(GEN / "v283" / "blind-mapping.json", mapping)
    save(f, masked)
    save(GEN / "v283-independent" / "rubric.json", rubric())
    (GEN / "v283-independent" / "instructions.txt").write_text(REVIEW + "\n")
    save(
        OUT / "protocol.json",
        dict(
            inputs=digest(f),
            mapping_commitment=identity(mapping),
            review=REVIEW,
            dimensions=trial.MEASURES,
            required=80,
        ),
    )
    return masked


def rate():
    allpk = packets()

    def one(item):
        key, data = item
        reply = prev.paid("v283-blind", key, REVIEW, data, rubric(), 3000)
        rated = reply.get("answer") or {}
        # An incomplete scoring response gives no control arm permission to produce a replacement proposal.
        if not rated:
            for lab in LABELS:
                schema = rubric()["properties"][lab]
                solo = prev.paid(
                    "v283-blind-missing",
                    key + "-" + lab,
                    REVIEW
                    + " This packet contains one option. Return scores, faults and reason directly.",
                    {**data, "proposals": {lab: data["proposals"][lab]}},
                    schema,
                    850,
                )
                if solo.get("answer"):
                    rated[lab] = solo["answer"]
        return key, rated

    with ThreadPoolExecutor(8) as pool:
        votes = dict(pool.map(one, allpk.items()))
    save(OUT / "deepseek.json", votes)


def aggregate(name, ballots):
    path = GEN / "v283" / "blind-mapping.json"
    mapping = read(path if path.exists() else OUT / "released-mapping.json")
    pk = packets()
    rows = []
    for key, meta in mapping.items():
        scores = {}
        for label, arm in meta["arms"].items():
            option = pk[key]["proposals"][label]
            b = ballots.get(key, {}).get(label)
            ds = (b or {}).get("scores", {})
            if option["native_status"] in ("invalid", "controller_fallback"):
                q = (0, 0)
            elif option["native_status"] == "valid":
                q = tuple(
                    sum(ds.get(d) if ds.get(d, -1) >= 0 else u for d in trial.MEASURES)
                    for u in (0, 2)
                )
            else:
                q = (0, 8)
            harm = (len(b["faults"]), len(b["faults"])) if b else (0, 2)
            scores[arm] = dict(quality=q, harm=harm, native=option["native_status"], raw=b)
        rows.append(dict(id=key, phase=meta["phase"], repo=meta["repo"], scores=scores))
    effects = {}
    for phase, high, low in (("opening", "BD", "AC"), ("response", "CD", "AB")):
        selected = [r for r in rows if r["phase"] == phase]
        result = {}
        for field in ("quality", "harm"):
            by = defaultdict(list)
            for r in selected:
                s = r["scores"]
                by[r["repo"]].append(
                    [
                        (sum(s[a][field][j] for a in high) - sum(s[a][field][1 - j] for a in low))
                        / 2
                        for j in (0, 1)
                    ]
                )
            result[field] = [
                sum(sum(v[j] for v in vals) / len(vals) for vals in by.values()) / len(by)
                for j in (0, 1)
            ]
        result["eligible"] = result["quality"][0] > 0 and result["harm"][1] <= 0
        effects[phase] = result
    return dict(
        reviewer=name,
        sites=len(rows),
        votes=sum(len(v) for v in ballots.values()),
        effects=effects,
        rows=rows,
    )


def completed_primary():
    original = read(OUT / "deepseek.json")
    recovered = {}
    for site, options in original.items():
        for label in set(LABELS) - options.keys():
            path = GEN / "decisions/v283-blind-missing" / (site + "-" + label) / "api"
            sources = list(path.glob("*/response.json"))
            if len(sources) != 1:
                continue
            choice = read(sources[0])["choices"][0]
            calls = choice["message"].get("tool_calls") or []
            if (
                choice["finish_reason"] != "length"
                or len(calls) != 1
                or calls[0]["function"]["name"] != "record_result"
            ):
                continue
            raw = calls[0]["function"]["arguments"]
            try:
                ballot = json.loads(raw + '"}')
                if list(ballot) != ["scores", "faults", "reason"] or not isinstance(
                    ballot["reason"], str
                ):
                    continue
                Draft202012Validator(rubric()["properties"][label]).validate(ballot)
            except (ValueError, KeyError):
                continue
            ballot["reason"] += " [Original explanation ends here at the output limit.]"
            options[label] = ballot
            recovered[site + "/" + label] = dict(
                source=digest(sources[0]),
                method="The scores and faults were complete; only the final rationale string was truncated. Original prefix retained.",
            )
    save(OUT / "primary-recovery.json", recovered)
    save(OUT / "deepseek-complete.json", original)
    return original


def finish(paths=()):
    pk = packets()
    if paths:
        combined = {}
        for f in paths:
            v = read(f)
            if set(v) & combined.keys():
                raise ValueError("Overlapping masked site")
            for ballot in v.values():
                Draft202012Validator(rubric()).validate(ballot)
            combined.update(v)
        if set(combined) != set(pk):
            raise ValueError("Incomplete independent ballot")
        save(OUT / "independent.json", combined)
        save(OUT / "released-mapping.json", read(GEN / "v283" / "blind-mapping.json"))
        save(
            OUT / "independent-custody.json",
            dict(
                inputs=digest(OUT / "packets.json"),
                ballots=[dict(hash=digest(f), sites=sorted(read(f))) for f in paths],
                reviewers="Two separate clean-session Codex reviewers, each scored ten full sites blind to condition and primary scores. Each plan has one Codex vote.",
            ),
        )
    result = {
        n: aggregate(n, completed_primary() if n == "deepseek" else read(OUT / (n + ".json")))
        for n in ("deepseek", "independent")
        if (OUT / (n + ".json")).exists()
    }
    eligible = len(result) == 2 and all(
        r["effects"]["response"]["eligible"] for r in result.values()
    )
    save(
        trial.OUT / "results.json",
        dict(
            reviewers=result,
            admit_response_pilot=eligible,
            status="awaiting_cross_family"
            if len(result) < 2
            else "response_improvement_supported"
            if eligible
            else "response_improvement_not_supported",
            interaction="Unidentified. Each site observes one phase; future feedback from solving is unobserved.",
            official_scores=0,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "packets":
        packets()
    elif sys.argv[1] == "rate":
        rate()
        finish()
    elif sys.argv[1] == "finish":
        finish([Path(s) for s in sys.argv[2:]])
