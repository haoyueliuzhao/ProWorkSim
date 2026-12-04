"""First source-verified delivery of the helper trace; preserve the R1 wiring failure and costs."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, GEN, digest, read, rel, save
import qualify_adaptation_helpers as prior
from proworksim.software_fixed_organization_clone_v131 import clone_function

DEST = prior.DEST.with_name("helper-qualification-r2")
BASE = GEN / "engineering-helper-r2"
ARM = "osa-v276-1-verified-helper"


def source_card(ep, path, member_identity, tree):
    ref = member_identity.get("source_reference", member_identity)
    return prior.card(ep, path, ref, tree)


def design():
    path = DEST / "protocol.json"
    if path.is_file():
        return read(path)
    p = prior.design()
    t, spec = next(iter(p["cases"].items()))
    interrupted = prior.BASE / t / "episode"
    requests = sorted((interrupted / "api").glob("*/request.json"))
    if not requests or (interrupted / "result.json").exists():
        raise ValueError("The corrective decision must precede knowledge of the comparison outcome")
    seen = any(
        "public_nested_assertion" in str(read(f)["payload"]["wire"]["messages"]) for f in requests
    )
    if seen or (interrupted / "nested-assertion.jsonl").exists():
        raise ValueError("The original arm actually presented the material")
    raw = ROOT / p["controls"][t][-1]["response"]
    ep = ROOT / spec["episode"]
    real_identity = dict(
        source_reference=spec["source"],
        files_sha256=read(ep / "closure/terminal-code/lock.json")["files_sha256"],
    )
    expected = p["controls"][t][-1]["evidence"]
    check = source_card(ep, raw, real_identity, spec["tree"])
    if (
        not check
        or check[0] != expected
        or source_card(
            ep, raw, dict(source_reference=dict(spec["source"], version_id="other")), spec["tree"]
        )
    ):
        raise ValueError("Actual native identity evidence does not survive routing")
    save(
        path,
        dict(
            **{**p, "version": ARM},
            qualification="One new technical correction at the identical still-open archived world, independent of R1. R1 remains zero-exposure and cannot qualify the corrected presentation regardless of its subsequent outcome. Verify private delivery before the first paid request. Do not regenerate an exposed slot.",
            cutoff=time.time(),
            original_control=dict(
                requests_so_far=len(requests),
                observed_exposure=seen,
                request_sha256=[digest(f) for f in requests],
                terminal_result_existed=False,
            ),
            inputs_r2={
                rel(Path(__file__)): digest(__file__),
                rel(prior.DEST / "protocol.json"): digest(prior.DEST / "protocol.json"),
            },
        ),
    )
    return read(path)


def decorate(parent, source):
    cls = prior.decorate(parent, source)
    actual_emit = clone_function(cls.emit, {**vars(prior), "card": source_card})

    class Verified(cls):
        emit = actual_emit

        def attach(self, w, rt, row, out, signals, public_task):
            super().attach(w, rt, row, out, signals, public_task)
            if source:
                expected = [
                    v["evidence"]["native_receipt"]
                    for v in design()["controls"][row["instance_id"]]
                ]
                seen = {rid for actor, rid in self.presented}
                if not expected or not set(expected) <= seen:
                    raise ValueError(
                        "Nested public assertion did not reach its original member session"
                    )

    return Verified


def run():
    p = design()
    if any(digest(ROOT / f) != h for f, h in p["inputs_r2"].items()):
        raise ValueError("Changed R2 configuration")
    clone_function(
        prior.worker,
        {
            **vars(prior),
            "design": design,
            "DEST": DEST,
            "BASE": BASE,
            "ARM": ARM,
            "decorate": decorate,
        },
    )()


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        run()
