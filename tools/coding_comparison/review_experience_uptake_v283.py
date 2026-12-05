"""Show the same applicable cards alongside every arm, hiding who actually received them."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_organization_memory_v283 as blind
import run_organization_memory_v283 as study
from organization_learning_v280 import GEN, read, save, digest

FOLDER = GEN / "v283-uptake-independent"
CATEGORIES = (
    "specific_application",
    "generic_compatibility",
    "contradicts_boundary",
    "insufficient",
)
INSTRUCTION = """Read each anonymous situation, the common candidate memories, and all four plans. You are not told which plans actually received these memories. For each plan, identify the strongest defensible relationship to any shown memory: specific_application (a concrete matched condition, action/product and at least one specific boundary or receiver); generic_compatibility (could have arisen from ordinary practice); contradicts_boundary (specific conflicting scope or permission); insufficient (no interpretable model plan or relation). Give a short reason naming relevant public evidence. Even specific compatibility does not prove causal memory use. Return {site: {p: {label: ..., reason: ...}, q: ..., r: ..., s: ...}}. Do not read any other records."""


def packets():
    original = blind.packets()
    mapping = read(GEN / "v283/blind-mapping.json")
    FOLDER.mkdir(parents=True, exist_ok=True)
    for key, info in mapping.items():
        arms = {a: read(study.OUT / "decisions" / a / (info["site"] + ".json")) for a in study.ARMS}
        shown = [v["cards"] for v in arms.values() if v["cards"]]
        if not shown:
            continue
        if any(c != shown[0] for c in shown):
            raise ValueError("Shown cards differ within one site")
        opts = {}
        for lab, arm in info["arms"].items():
            r = arms[arm]
            opts[lab] = dict(
                native_status=r["status"],
                proposal=blind.redact(r.get("proposal", {}), [c["id"] for c in shown[0]]),
            )
        cards = [{k: v for k, v in c.items() if k != "id"} for c in shown[0]]
        save(
            FOLDER / (key + ".json"),
            dict(
                public_state=original[key]["public_state"],
                phase=info["phase"],
                candidate_memories=cards,
                proposals=opts,
            ),
        )
    (FOLDER / "instructions.txt").write_text(INSTRUCTION)
    files = sorted(FOLDER.glob("*.json"))
    save(
        study.OUT / "uptake-protocol.json",
        dict(
            packets={p.stem: digest(p) for p in files},
            categories=CATEGORIES,
            instruction=INSTRUCTION,
            mask="Every proposal at a retrieval-eligible site is reviewed against the same cards, including original no-memory proposals. The reviewer is blind to exposure.",
        ),
    )


def finish(f):
    votes = read(f)
    frozen = read(study.OUT / "uptake-protocol.json")
    mapping = read(GEN / "v283/blind-mapping.json")
    if set(votes) != set(frozen["packets"]):
        raise ValueError("Incomplete masked uptake review")
    summary = {}
    rows = []
    for site, v in votes.items():
        if set(v) != set(blind.LABELS):
            raise ValueError("Incomplete four-arm review")
        meta = mapping[site]
        for label, b in v.items():
            if b["label"] not in CATEGORIES or not b["reason"]:
                raise ValueError("Invalid review")
            arm = meta["arms"][label]
            record = read(study.OUT / "decisions" / arm / (meta["site"] + ".json"))
            key = meta["phase"] + ("/shown" if record["cards"] else "/masked_control")
            summary.setdefault(key, Counter())[b["label"]] += 1
            rows.append(
                dict(site=site, arm=arm, phase=meta["phase"], shown=bool(record["cards"]), **b)
            )
    save(
        study.OUT / "uptake-result.json",
        dict(
            counts=summary,
            rows=rows,
            reviewer="Separate clean-session Codex review, masked to card exposure",
            source=digest(f),
            causal_use=None,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "packets":
        packets()
    elif sys.argv[1] == "finish":
        finish(Path(sys.argv[2]))
