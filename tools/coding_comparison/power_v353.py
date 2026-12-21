"""Planning scenario only: one Bernoulli matched contrast per independent task."""

from math import sqrt
from statistics import NormalDist
from pathlib import Path
import json


def power(n, discordance, effect):
    # Exact two-sided conditional sign test mixed over discordant counts.
    chance = (1 + effect / discordance) / 2
    total = 0.0
    for m in range(6, n + 1):
        from math import comb

        w = comb(n, m) * discordance**m * (1 - discordance) ** (n - m)
        tail = 0
        for k in range(m // 2 + 1):
            tail += comb(m, k) * 0.5**m
            if tail > 0.025:
                break
            total += (
                w
                * comb(m, k)
                * (chance**k * (1 - chance) ** (m - k) + chance ** (m - k) * (1 - chance) ** k)
            )
    return total


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "artifacts"
    hist = json.loads((root / "local-v351-review/audit.json").read_bytes())["rows"]
    by = {(x["task"], x["arm"]): x["correct"] for x in hist}
    diff = [int(v) - int(by[i, "I"]) for (i, a), v in by.items() if a == "D"]
    rate = sum(abs(v) for v in diff) / len(diff)
    delta = 0.15
    N = NormalDist()
    from math import ceil

    approx = ceil(
        ((N.inv_cdf(0.975) * sqrt(rate) + N.inv_cdf(0.8) * sqrt(rate - delta**2)) / delta) ** 2
    )
    data = dict(
        source="v351 seed 318 D versus I correct delivery",
        tasks=len(diff),
        signed_differences=diff,
        estimated_discordance=rate,
        assumed_minimum_effect=delta,
        alpha=0.05,
        target_power=0.8,
        normal_approximation_tasks=approx,
        power_at_12=power(12, rate, delta),
        power_at_16=power(16, rate, delta),
        power_at_approximation=power(approx, rate, delta),
        interpretation="Exploratory. Not calibrated for interaction or multiple testing. Repetitions are not independent tasks.",
    )
    (root / "local-v353/power.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data)
