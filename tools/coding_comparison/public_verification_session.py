"""Presentation-only adapter over the regular managed workers and their own public test receipts."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proworksim import software_public_regressions as regressions
from proworksim import software_public_verification_view as views
from proworksim.storage import digest, json_bytes
from proworksim.repository_sources_v054 import tree_manifest
from prepare_initial_panel_v266 import read, save
from close_organization_admission_v273_2 import bundle


def bound_input(ep, response, base):
    raw = read(response)
    ex = raw.get("execution") or {}
    request = read(response.with_name("request.json"))
    control = (raw.get("baseline_comparison") or {}).get("test_file_control") or {}
    key = control.get("comparison_id", "")
    if not (re.fullmatch("[0-9a-f]{64}", key) and control.get("status") == "compared"):
        return None
    if ex.get("managed_request_sha256") != digest(json_bytes(request)):
        raise ValueError("Public test has no authentic request")
    cache = ep / "actor/baseline-comparisons" / key / "observations.json"
    if not cache.is_file():
        return None
    baseline = base or read(ep / "actor/initial-tree.json")
    version = bundle(ep, ex["source_reference"], ex["input_tree_sha256"])
    paths = control["paths"]
    if any(
        not regressions.is_test_module(p)
        or version["entry_metadata"].get(p, {}).get("kind") != "file"
        for p in paths
    ):
        raise ValueError("Invalid public comparison paths")
    if "test_assets" in control:
        files, meta, assets = regressions.original_with_test_assets(
            baseline, version["files"], version["entry_metadata"], paths
        )
        if assets != control["test_assets"]:
            raise ValueError("Compared test fixture set differs")
        overlay = tree_manifest(files, meta)
    else:
        overlay = tree_manifest(
            {**baseline["files"], **{p: version["files"][p] for p in paths}},
            {**baseline["entry_metadata"], **{p: version["entry_metadata"][p] for p in paths}},
        )
    if overlay["tree_sha256"] != control["reference_tree"]:
        raise ValueError("Reference is not the unchanged product with the selected tests")
    reference = read(cache)
    card = views.case_view(raw, request, version, baseline, reference)
    if not card:
        return None
    brief = regressions.public_test_design_feedback(
        dict(
            tree_hash=ex["input_tree_sha256"],
            selection=ex["public_test_selection"],
            baseline_comparison=raw["baseline_comparison"],
        )
    )
    return brief, card


class Presentation:
    def __init__(self, rt, ep, design):
        self.rt = rt
        self.ep = ep
        self.design = design
        self.earlier = {}
        self.sent = set()
        self.records = []
        self.baselines = {}

    def inputs(self, ep, p):
        if ep not in self.baselines:
            self.baselines[ep] = read(ep / "actor/initial-tree.json")
        return bound_input(ep, p, self.baselines[ep])

    def present(self, brief, card, *, archive):
        actor = card["member"]
        key = (actor, card["receipt"], card["candidate_tree"])
        if key in self.sent:
            return
        self.sent.add(key)
        previous = self.earlier.get(actor)
        self.earlier[actor] = card
        if self.design:
            msg = views.feedback(card, previous)
            if archive:
                msg["current_public_comparison"] = brief
        elif archive:
            msg = {"current_public_comparison": brief}
        else:
            return
        encoded = json.dumps(msg, ensure_ascii=False, separators=(",", ":"))
        self.rt.policies[actor].conversation.send_message(encoded)
        self.records.append(
            dict(
                member=actor,
                receipt=card["receipt"],
                candidate=card["candidate_tree"],
                when="entry" if archive else "after_test",
                payload_sha256=sha256(encoded.encode()).hexdigest(),
                design=self.design,
                cases=len(card["cases"]),
            )
        )
        save(self.ep / "public-verification-messages.json", self.records)

    def start(self, source, world):
        """In each private conversation show only a member's own last exact-version public report."""
        if source is None:
            return
        versions = {a: world._tree_hash(a, world.org_current_identity(a)) for a in self.rt.labels}
        sent = set()
        for p in reversed(sorted((source / "public-test-rpc").glob("*/response.json"))):
            ex = read(p)["execution"]
            actor = ex["actor_id"]
            if actor in sent or versions.get(actor) != ex["input_tree_sha256"]:
                continue
            values = self.inputs(source, p)
            if values:
                self.present(*values, archive=True)
                sent.add(actor)

    def after(self, o):
        d = o.get("decision") or {}
        v = (o.get("response") or {}).get("result") or {}
        if (
            not self.design
            or d.get("action") not in {"run_tests", "run_patch_review_tests"}
            or not v.get("executed")
        ):
            return
        journal = v.get("versioned_test") or {}
        if not (journal.get("baseline_comparison") or {}).get("test_file_control"):
            return
        # A completed native test synchronously appends exactly this callback. Check the actor and tree.
        files = sorted((self.ep / "public-test-rpc").glob("*/response.json"))
        if not files:
            return
        last = files[-1]
        raw = read(last)["execution"]
        if raw["actor_id"] != o["worker_id"] or raw["input_tree_sha256"] != journal["tree_hash"]:
            raise ValueError("Test presentation identity mismatch")
        values = self.inputs(self.ep, last)
        if values:
            self.present(*values, archive=False)


def with_feedback(parent, *, design=True, source=None):
    class Observer(parent):
        def attach(self, w, rt, row, out, signals, public_task):
            super().attach(w, rt, row, out, signals, public_task)
            self.presentation = Presentation(rt, out, design)
            self.presentation.start(source, w)

        def observe(self, outcome, facts):
            result = super().observe(outcome, facts)
            self.presentation.after(outcome)
            return result

    return Observer
