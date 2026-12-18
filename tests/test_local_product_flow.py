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

    def test_binding_is_structural_and_transfer_does_not_invert_it(self):
        plan = dict(
            final_signer="a",
            packages=[
                dict(id="task1", owner="a", scope=[], requirement_refs=["r"], recipient="a"),
                dict(id="task2", owner="b", scope=["r"], requirement_refs=["r"], recipient="a"),
            ],
        )
        work = {k: dict(expected_product="arbitrary rewritten label") for k in ("task1", "task2")}
        flow.bind_products(plan, work)
        from proworksim.software_organization_context_v313 import organization

        for key, owner in (("task1", "a"), ("task2", "b")):
            work[key].update(owner=owner, completed=False, children=[], scope=[], dependencies=[])
        graph = dict(
            version=1, members={"a": "live", "b": "live"}, work=work, roles={}, collaboration=[]
        )
        self.assertEqual(organization(graph, "a")["work_packages"][0]["duties"], ["verify"])
        self.assertEqual(organization(graph, "b")["work_packages"][0]["duties"], ["implement"])
        work["task1"]["owner"] = "d"
        self.assertEqual(flow.review_inputs(work), {"task1": ["task2"]})
        self.assertTrue(flow.would_block_own_input(work, [wait("task2", "task1")]))
        plan["packages"][0]["scope"] = ["s"]
        flow.bind_products(plan, work)
        self.assertFalse(flow.review_inputs(work))

    def test_authorship_is_preserved_and_does_not_block_successor(self):
        job = dict(owner="b", reviewer="c", authors=["b"], product_kind="implementation")
        work = dict(code=job)
        active = {"a", "c", "d"}

        def successors(ended):
            return flow.eligible(work, "code", active, ended)

        self.assertFalse(successors(set()))
        self.assertEqual(successors({"b"}), {"a", "d"})
        for restriction in (
            dict(file_scope=["p"]),
            dict(children=["child"]),
            dict(completed=True),
            dict(product_kind="support"),
            dict(dependencies=["missing"]),
        ):
            work["code"] = dict(job, **restriction)
            self.assertFalse(successors({"b"}))
        self.assertEqual(job["authors"], ["b"])
