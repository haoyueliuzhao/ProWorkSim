"""Recover uniquely attributable read-only ballots, mask decision quality, and close the panel."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json, random, secrets, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_response_retrieval_v284 as study
from study_response_retrieval_v284 import OUT, RUN, TXT, OBJ, ENUM, read, save, identity, digest
from proworksim.software_organization_decision_transport import unique_fields
from jsonschema import Draft202012Validator

LABELS = ("p", "q", "r")
PFILE = OUT / "quality-protocol.json"


def decode(role, key, schema):
    folder = RUN / "decisions" / role / key
    files = list((folder / "api").glob("*/response.json"))
    if len(files) != 1:
        return {}
    message = read(files[0])["choices"][0]
    m = message["message"]
    parts = []
    for c in m.get("tool_calls") or []:
        try:
            v = json.loads(c["function"]["arguments"], object_pairs_hook=unique_fields)
            parts.append((c["function"]["name"], v))
        except (TypeError, ValueError):
            continue
    if not parts and message.get("finish_reason") == "stop":
        try:
            parts = [
                ("record_result", json.loads(m.get("content", ""), object_pairs_hook=unique_fields))
            ]
        except (TypeError, ValueError):
            return {}
    result = {}
    conflicts = set()
    props = schema["properties"]
    for name, v in parts:
        if not isinstance(v, dict):
            continue
        if name in props:
            fields = {name: v}
        elif name == "record_result":
            keys = set(v) & props.keys()
            if len(keys) == 1 and set(v) == keys | {"reason"}:
                k = next(iter(keys))
                fields = {k: dict(label=v[k], reason=v["reason"])}
            else:
                fields = {k: v[k] for k in keys}
        else:
            continue
        for k, b in fields.items():
            if Draft202012Validator(props[k]).is_valid(b):
                if k in result and result[k] != b:
                    conflicts.add(k)
                result[k] = b
    return {k: v for k, v in result.items() if k not in conflicts}


def repair_references():
    original = OUT / "deepseek-reference-original.json"
    if not original.exists():
        save(original, read(OUT / "deepseek-reference.json"))
    votes = read(original)
    cards = read(OUT / "catalogue.json")
    schema = study.ref_schema(cards)
    log = {}

    def one(pair):
        site, b = pair
        if b:
            return site, b, None
        recovered = {}
        for source in ("applicability-reference", "reference-format"):
            values = decode(source, site, schema)
            for k, v in values.items():
                recovered.setdefault(k, v)
        saved = len(recovered)
        for k in cards.keys() - recovered.keys():
            pk = read(OUT / "oracle-inputs" / (site + ".json"))
            v = study.paid(
                "one-card-reference",
                site + "-" + k,
                study.ORACLE
                + " Assess only the one supplied card. Top-level fields label and reason.",
                dict(public_state=pk["public_state"], card=cards[k]),
                schema["properties"][k],
                800,
            )
            if v.get("answer"):
                recovered[k] = v["answer"]
        return (
            site,
            recovered,
            dict(from_raw=saved, single_missing=len(cards) - saved, final=len(recovered)),
        )

    with ThreadPoolExecutor(8) as pool:
        for site, b, notes in pool.map(one, votes.items()):
            votes[site] = b
            if notes:
                log[site] = notes
    save(OUT / "reference-format-evidence.json", log)
    save(OUT / "deepseek-reference.json", votes)


def quality_schema():
    return OBJ(
        **{
            k: OBJ(
                scores=OBJ(
                    **{d: {"type": "integer", "minimum": -1, "maximum": 2} for d in study.AXES}
                ),
                unnecessary=ENUM(("YES", "NO", "UNKNOWN")),
                reason=TXT,
            )
            for k in LABELS
        }
    )


def anonymize(v, ids):
    if isinstance(v, dict):
        return {k: anonymize(x, ids) for k, x in v.items()}
    if isinstance(v, list):
        return [anonymize(x, ids) for x in v]
    if isinstance(v, str):
        import re

        sentences = re.split(r"(?<=[.!?])\s+", v)
        return " ".join(
            s
            for s in sentences
            if not (
                any(i in s for i in ids)
                or re.search(
                    r"(?i)experience card|historical card|retrieved memor|provided memor|no (?:prior )?memor|applicability assessment",
                    s,
                )
            )
        )
    return v


def packets():
    if PFILE.exists():
        return read(PFILE)
    p = read(study.PLAN)
    ids = list(read(OUT / "catalogue.json"))
    if any(len(list((OUT / "decisions" / a).glob("*.json"))) != 40 for a in ("R0", "R1", "R2")):
        raise ValueError("Wait for all fixed slots")
    sf = RUN / "quality-salt.json"
    if not sf.exists():
        save(sf, dict(salt=secrets.token_hex(24)))
    salt = read(sf)["salt"]
    mapping = {}
    hashes = {}
    for row in p["rows"]:
        site = row["id"]
        key = identity([salt, site])[:14]
        arms = ["R0", "R1", "R2"]
        random.Random(int(identity([salt, site, "order"]), 16)).shuffle(arms)
        pk = read(OUT / "oracle-inputs" / (site + ".json"))
        options = {}
        for lab, arm in zip(LABELS, arms):
            v = read(OUT / "decisions" / arm / (site + ".json"))
            options[lab] = dict(status=v["status"], decision=anonymize(v.get("proposal", {}), ids))
        packet = dict(site=key, public_state=pk["public_state"], options=options)
        save(OUT / "quality-inputs" / (key + ".json"), packet)
        mapping[key] = dict(site=site, labels=dict(zip(LABELS, arms)))
        hashes[key] = identity(packet)
    save(RUN / "quality-mapping.json", mapping)
    save(
        PFILE,
        dict(
            inputs=hashes,
            mapping_commitment=identity(mapping),
            rubric=quality_schema(),
            instructions=study.RUBRIC,
        ),
    )
    return read(PFILE)


def primary():
    p = packets()
    schema = quality_schema()

    def one(k):
        packet = read(OUT / "quality-inputs" / (k + ".json"))
        v = study.paid("decision-quality", k, study.RUBRIC, packet, schema, 2400)
        b = v.get("answer") or decode("decision-quality", k, schema)
        for label in set(LABELS) - b.keys():
            single = study.paid(
                "quality-one",
                k + "-" + label,
                study.RUBRIC + " Return one rating with scores, unnecessary and reason.",
                dict(public_state=packet["public_state"], option=packet["options"][label]),
                schema["properties"][label],
                750,
            )
            if single.get("answer"):
                b[label] = single["answer"]
        return k, b

    with ThreadPoolExecutor(10) as pool:
        save(OUT / "deepseek-quality.json", dict(pool.map(one, p["inputs"])))


if __name__ == "__main__":
    {"repair-references": repair_references, "packets": packets, "primary": primary}[sys.argv[1]]()
