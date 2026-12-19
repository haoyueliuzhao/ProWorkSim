"""One approved prefix-only substitute after an offline control failure."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v335 as source
from prepare_v335 import DEST, WORK, GEN, V, STRATA, old, base, REPEAT

ASTRO = "astropy__astropy-14309"
EXCLUDE = "psf__requests-1766"
SPECS = {
    k if k != EXCLUDE else ASTRO: v
    if k != EXCLUDE
    else ("fmts = identify_format", "identify_format", "format lookup", "other file types")
    for k, v in source.SPECS.items()
}
TASKS = list(SPECS)
scope_map = old.bind(source.scopes, SPECS=SPECS)()
PANEL = DEST / "qualified-panel.json"


def replace():
    assert not old.read(WORK / "scores/gold" / EXCLUDE / "score.json")["resolved"]
    assert all(p.parts[-3] == "osa-pattern-index-v287" for p in GEN.parent.glob("*/*/" + ASTRO))
    original = old.read(source.PANEL)
    rows = original["rows"]
    k = source.TASKS.index(EXCLUDE)
    f = GEN / "substitution.json"
    old.bind(
        base.prior.prepare,
        PLAN=f,
        GEN=GEN,
        DEST=DEST,
        TASKS=[ASTRO],
        QUOTES=[SPECS[ASTRO][0]],
        STRATA=[STRATA[k]],
        V=V,
        create=lambda path: None,
    )()
    rows[k] = dict(
        old.read(f)["rows"][0], index=rows[k]["index"], exposure="four_steps_v287_no_local_full_run"
    )
    assert [r["instance_id"] for r in rows] == TASKS and len(set(r["repo"] for r in rows)) == 8
    old.freeze_file(
        PANEL, dict(original, rows=rows, pilot=TASKS, exclude_sensitivity=ASTRO, repeat=REPEAT)
    )
    old.bind(
        base.prev.controls, GEN=GEN, DEST=DEST / "substitute", V=V, TASKS=[ASTRO], __file__=__file__
    )()


if __name__ == "__main__":
    if sys.argv[1] == "official":
        i, a = sys.argv[2:]
        assert i == ASTRO and a in ("gold", "empty")
        source.install_scorer().score(i, a, V, V, frozen_panel=PANEL)
    else:
        (DEST / "substitute").mkdir(exist_ok=True)
        replace()
