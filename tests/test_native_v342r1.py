from unittest import TestCase

from proworksim_coding.coordination import fixed
from proworksim_coding.temporal import Timeline


class StructuredReceipt(TestCase):
    def test_current_stale_and_invalid(self):
        for status, tree, ok in [
            ("passed", "original", False),
            ("passed", "patch", True),
            ("failed", "patch", None),
        ]:
            t = Timeline(
                dict(base_tree="original", issue="example", requirements={"R1": "behavior"})
            )
            t.graph(fixed(), 1)
            t.current.update(A="patch", B=tree)
            t.step(
                dict(
                    member="B",
                    actions=[dict(tool="public_test")],
                    turn_tokens=10,
                    status="paused",
                    visible={},
                    before=tree,
                    after=tree,
                    check=dict(
                        runner="django",
                        tree=tree,
                        method="compare",
                        tests=32,
                        status=status,
                        invocation="abc",
                        exit_code=0 if status == "passed" else 1,
                    ),
                )
            )
            source = t.last_action["B"]
            with self.assertRaises(ValueError):
                t.receipts("B", tree, source, "verified", tests=31)
            if ok is None:
                with self.assertRaises(ValueError):
                    t.receipts("B", tree, source, "verified", tests=32)
            else:
                self.assertEqual(t.receipts("B", tree, source, "verified", tests=32), ok)
