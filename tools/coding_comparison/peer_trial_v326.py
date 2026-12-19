"""Isolate the post-audit repeat from the closed v326 run."""

from pathlib import Path
import re

VERSION = "v326r1"
WORK = Path(__file__).resolve().parents[2] / "runs" / "local-v326r1"
FRACTION = 0.44
MIN_CACHE = 131072
FRACTIONS = {VERSION: FRACTION, "v327": 0.50, "v328": 0.50, "v328r1": 0.50, "v328r2": 0.50, "v330": 0.50, "v330r2": 0.50, "v331": 0.50, "v333": 0.50, "v333r1": 0.50, "v333r3": 0.50, "v333r4": 0.50, "v333r5": 0.50}


def folder(version):
    if version not in FRACTIONS:
        raise ValueError(version)
    if version in ("v333r4", "v333r5"):
        return Path("/data1/proworksim-zhuxinrui/local318") / ("local-" + version)
    return WORK.with_name("local-" + version)


def cache_capacity(text):
    sizes = re.findall(r"GPU KV cache size:\s*([0-9,]+) tokens", text)
    if not sizes:
        raise RuntimeError("Missing measured KV capacity")
    n = int(sizes[-1].replace(",", ""))
    if n < MIN_CACHE:
        raise RuntimeError(f"Insufficient KV capacity for one full context: {n}")
    return n


def concurrency(sizes):
    if not 1 <= len(sizes) <= 4 or any(n < MIN_CACHE for n in sizes):
        raise ValueError("Missing cache or no full context")
    return [min(4, n // MIN_CACHE) for n in sizes]


def physical_slot(version, index):
    if version not in ("v333r1", "v333r3", "v333r4", "v333r5"):
        return index
    import json
    slots = json.loads((folder(version) / "replica-map.json").read_bytes())
    if not slots or not all(type(i) is int and 0 <= i < 4 for i in slots) or sorted(set(slots)) != slots:
        raise ValueError("Invalid replica map")
    return slots[index]
