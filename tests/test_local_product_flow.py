from unittest import TestCase
from proworksim import software_product_flow as flow


def wait(task, upstream):
    return dict(operation="DEPEND", task=task, upstream=upstream)


class ProductFlow(TestCase):
    def setUp(self):
        self.work = dict(
            create=dict(expected_product="implementation: supply a patch", scope=["a"]),
            accept=dict(expected_product=flow.FINAL_REVIEW, requirement_refs=["a"]),
            other=dict(expected_product="implementation: parallel", scope=["b"]),
        )

    def test_owner_transfer_cannot_hide_cycle(self):
        ops = [dict(operation="OWNER", task="create", member="someone"), wait("create", "accept")]
        self.assertTrue(flow.would_block_own_input(self.work, ops))
        self.assertFalse(flow.would_block_own_input(self.work, ops[:1]))
        self.assertFalse(flow.would_block_own_input(self.work, [wait("accept", "create")]))
        self.assertFalse(flow.would_block_own_input(self.work, [wait("other", "accept")]))

    def test_release_and_reorder(self):
        self.work["create"]["dependencies"] = ["accept"]
        release = dict(wait("create", "accept"), operation="REMOVE_DEPENDENCY")
        self.assertFalse(flow.would_block_own_input(self.work, [release]))
        self.assertFalse(
            flow.would_block_own_input(self.work, [dict(release, operation="REORDER")])
        )
        self.work["create"]["dependencies"] = []
        self.work["accept"]["dependencies"] = ["create"]
        self.assertTrue(
            flow.would_block_own_input(
                self.work, [dict(wait("accept", "create"), operation="REORDER")]
            )
        )

    def test_transitive_split_and_completed(self):
        self.work["create"]["children"] = ["piece"]
        self.work["piece"] = {}
        self.work["other"]["dependencies"] = ["accept"]
        self.assertTrue(flow.would_block_own_input(self.work, [wait("piece", "other")]))
        self.work["other"]["completed"] = True
        self.assertFalse(flow.would_block_own_input(self.work, [wait("piece", "other")]))

    def test_early_check_is_not_final_acceptance(self):
        self.work["accept"]["expected_product"] = "verification: design a counterexample"
        self.assertFalse(flow.would_block_own_input(self.work, [wait("create", "accept")]))
        self.assertEqual(flow.review_inputs(self.work), {})
