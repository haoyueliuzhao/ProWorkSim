"""Review bindings. Factual review is not inferred from score, trigger or a valid citation."""

import sys
from pathlib import Path
import json
import hashlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.experience import digest  # noqa: E402
from proworksim_coding.lesson_store import candidate, freeze  # noqa: E402

ART = ROOT / "artifacts/local-v371"


def read(path):
    return json.loads(path.read_bytes())


def write_new(path, data):
    with path.open("x") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def proposals(batch, name):
    src = ART / batch
    index = read(src / "index.json")
    if batch == "G1":
        g1 = read(ART / "g1.json")
        assert len(index) == 30
        assert [row["run"] for row in index.values()] == [
            f"local-v371g1/generation/{a}/{i}" for i, a in g1["jobs"]
        ]
    cards = read(src / (name + ".json"))
    assert name in ("astra", "9b") and set(cards) == set(index)
    sources = {}
    for key, row in index.items():
        path = src / (key + ".json")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
        rec = cards[key]
        if name == "9b":
            assert rec["packet"] == row["sha256"]
            rec = rec["card"]
        sources[key] = dict(card=rec, packet=read(path))
    return sources


def curate(batch, name):
    assert batch in ("pilot", "G1")
    src = ART / batch
    sources = proposals(batch, name)
    path = src / (name + "-review.json")
    if not path.exists():
        form = {}
        for key, x in sources.items():
            card, packet = x["card"], x["packet"]
            form[key] = dict(
                binding=digest([packet, card]),
                valid_structure=candidate(packet, card),
                factual=None,
                actionable=None,
                scope=None,
                novel=None,
                rationale="",
                use=False,
            )
        write_new(path, form)
        return
    form = read(path)
    assert set(form) == set(sources)
    revisions = []
    for key, v in form.items():
        card = sources[key]["card"]
        packet = sources[key]["packet"]
        assert digest([packet, card]) == v["binding"] and v["rationale"].strip()
        if v["use"]:
            revisions.append(dict(v, id=name + "-" + key, packet=key, op="add"))
    strategy = hashlib.sha256((src / "prompt.txt").read_bytes()).hexdigest()
    library = freeze(batch, name, strategy, sources, revisions)
    write_new(src / (name + "-frozen.json"), library)
    print(batch, name, len(library["entries"]))


if __name__ == "__main__":
    curate(*sys.argv[1:])
