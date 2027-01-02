"""Independent diagnostic reattempts only. Never alter original pilot records."""

from native_v385 import r, PLAN, ART, read, fixed, fingerprint
from probe_v385 import OUT, affected


def freeze():
    data = read(PLAN)
    panel = affected()
    jobs = []
    reasons = {}
    for name, (iid, arm, d, term, row) in panel.items():
        reason = "declined_after_rollback" if term.get("declined") else "import_failure"
        if reason == "declined_after_rollback":
            assert term["empty_candidate"] and term["tree"] == row["base_tree"]
        else:
            probe = read(OUT / "collection.json").get(name) or read(OUT / "reproduction.json")[name]
            assert "regression" in probe["checks"].values()
        jobs.append([iid, arm])
        reasons[name] = dict(
            reason=reason, prior_tokens=term["tokens"], prior_digest=term["digest"]
        )
    assert len(jobs) == len(set(map(tuple, jobs))) == 6 and all(j in data["jobs"] for j in jobs)
    assert read(OUT / "sdk.json")["ok"]
    plan = {k: data[k] for k in ("cap", "model", "seed", "thinking", "api", "cn")}
    plan.update(fingerprint())
    plan.update(
        pro={i: data["pro"][i] for i, a in jobs},
        jobs=jobs,
        reasons=reasons,
        max_cards=4,
        prior=r.digest(PLAN),
        scope="Only six affected episodes; same initial state, arm and seed. No sampling to success. Do not replace the v385 panel or its reflection corpus.",
    )
    fixed(OUT / "pilot.json", plan)


if __name__ == "__main__":
    freeze()
