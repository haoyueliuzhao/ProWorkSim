"""Extend an inconclusive paired public-test receipt with examples already present in the issue."""

from types import SimpleNamespace
from proworksim import software_public_example_graph as examples
from proworksim.software_fixed_organization_clone_v131 import clone_function
import public_verification_session as paired


def with_feedback(parent, *, design=True, source=None):
    standard = paired.with_feedback(parent, design=design, source=source)

    class Observer(standard):
        def attach(self, w, rt, row, out, signals, public_task):
            nodes = examples.expression_nodes(public_task["problem_statement"]) if design else []
            if len(nodes) < 2:
                return super().attach(w, rt, row, out, signals, public_task)
            parent.attach(self, w, rt, row, out, signals, public_task)

            class IndexedPresentation(paired.Presentation):
                def present(self, brief, card, *, archive):
                    def feedback(current, previous):
                        msg = paired.views.feedback(current, previous)
                        if not any(
                            r["candidate"]["outcome"] in {"failed", "error"}
                            for r in current["cases"]
                        ):
                            return msg
                        base = source if archive else self.ep
                        b = paired.bundle(
                            base, current["candidate_source"], current["candidate_tree"]
                        )
                        return examples.extend(msg, nodes, current, b["files"])

                    verb = clone_function(
                        paired.Presentation.present,
                        {**vars(paired), "views": SimpleNamespace(feedback=feedback)},
                    )
                    return verb(self, brief, card, archive=archive)

            self.presentation = IndexedPresentation(rt, out, design)
            self.presentation.start(source, w)

    return Observer
