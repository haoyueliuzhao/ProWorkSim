"""Read-only G2 progress and retrieval audit from model input, including retries."""

from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.lesson_store import project  # noqa: E402

ART = ROOT / "artifacts/local-v371"


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def match(cards, signals):
    return [row for row in cards if row["trigger"] in signals][:2]


def reachable(cards):
    tags = sorted({row["trigger"] for row in cards})
    return {
        r["id"]
        for n in range(1, len(tags) + 1)
        for combo in combinations(tags, n)
        for r in match(cards, combo)
    }


def observe(root):
    books = {
        group: project(read(ART / "G1" / f"{name}-frozen.json"), "G1")
        for group, name in [("DA", "astra"), ("D9", "9b")]
    }
    blocked = {g: sorted({r["id"] for r in cards} - reachable(cards)) for g, cards in books.items()}
    stats = {g: Counter() for g in ("S", "D0", "DA", "D9")}
    shown = defaultdict(Counter)
    flags = []
    for iid, arm in read(ART / "g2.json")["jobs"]:
        g = arm.split("-")[0]
        counts = stats[g]
        path = root / "generation" / arm / iid
        if not path.is_dir():
            continue
        counts["started"] += 1
        term = read(path / "terminal.json")
        score = read(root / "scores" / arm / iid / "score.json")
        seen = set()
        run_tokens = 0
        exercised = False
        for f in path.glob("calls/*/*/response.json"):
            response = read(f)
            if not response:
                continue
            run_tokens += response["usage"]["total_tokens"]
            counts["responses"] += 1
            if f.parents[1].name != "OSA":
                continue
            counts["osa_responses"] += 1
            state = json.loads(read(f.with_name("request.json"))["messages"][1]["content"])
            signals = state["progress_view"]["signals"]
            rows = state.get("experience", [])
            library = books.get(g, [])
            if rows != match(library, signals) or g == "S":
                flags.append([iid, arm, response["id"], "experience mismatch"])
            if rows:
                counts["osa_responses_with_advice"] += 1
                seen.update(r["id"] for r in rows)
                shown[g].update(r["id"] for r in rows)
            if signals:
                exercised = True
        counts["with_signals"] += int(exercised)
        counts["with_advice"] += int(bool(seen))
        counts["tokens"] += run_tokens
        if term:
            counts["finished_generation"] += 1
            if term["tokens"] != run_tokens:
                flags.append([iid, arm, "usage mismatch"])
        if term and score and type(score.get("resolved")) is bool:
            counts["graded"] += 1
            counts["code"] += int(score["resolved"])
            counts["correct"] += int(score["resolved"] and term["finished"])
    return dict(
        groups=stats, observed_in_osa_requests=shown, unreachable_by_order=blocked, flags=flags
    )


if __name__ == "__main__":
    print(json.dumps(observe(Path(sys.argv[1])), ensure_ascii=False, indent=2))
