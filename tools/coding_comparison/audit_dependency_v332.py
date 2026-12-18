"""A seeded dependency in the temporary v332 SDK fixture. No OSA decision or model sampling."""

from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import check_coding_surface as sdk

team = sdk.team
A, B = team.A, team.B
UP = "partner_implementation"
DOWN = "implementation"
OUT = sdk.DEST / "audit/dependency.json"


class Dependency(sdk.Pair):
    completed = False
    check = False
    retry = False

    def action(self, member, wire):
        tools = {t["function"]["name"]: t["function"] for t in wire["tools"]}

        def act(name, **args):
            assert name in tools, (name, list(tools))
            sdk.Draft202012Validator(tools[name]["parameters"]).validate(args)
            return name, args

        if member == B:
            if not self.edited:
                self.edited = True
                return act("replace_file", path="sample.py", old="value = 1", new="value = 2")
            if not self.check:
                self.check = True
                return act("run_tests")
            if not self.published:
                self.published = True
                return act("fix_patch", message="share tested change")
            if self.merged and not self.completed:
                self.completed = True
                self.label = tools["complete_work"]["description"]
                return act("complete_work", task_id=UP)
        elif self.published and not self.merged:
            self.merged = True
            return act("integrate_patch", patch_id="patch-1")
        elif self.completed:
            self.post_tools = dict(
                edit="replace_file" in tools,
                integrate="integrate_patch" in tools,
                submit="submit_integration" in tools,
            )
            if not self.retry and self.second and self.post_tools["integrate"]:
                self.retry = True
                self.before_repeat = self.post_tools
                return act("integrate_patch", patch_id=self.second)
            return act("submit_integration")
        return act("list_files")

    def control(self, w, rt, result):
        w.freeze_worker_graph()
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        plan = team.construct(
            pk,
            sdk.prior.b.r.base.graph(pk),
            dict(duty="parallel_implementation", scope="R2", first=B, additional=[]),
        )
        team.opening.activate(w, rt, pk, plan)
        with w.store.lock():
            w.state = w.store.load()
            op = team.graph.op("DEPEND", member=A, task=DOWN, upstream=UP)
            team.graph.validate(
                w, rt, "O-DYNAMIC", team.graph.candidate([op], A, B, "seeded control")
            )
            team.graph.execute_operation(w, op, "fixture dependency")
            w.store.save(w.state)
        rows = []

        def counts():
            return Counter(
                **w.store.metrics, bundle_hit=w.bundle_cache.hits, bundle_miss=w.bundle_cache.misses
            )

        for _ in range(20):
            rt.select_next()
            before = counts()
            o = rt.step()
            changes = counts() - before
            r = o.get("response") or {}
            assert r.get("ok"), str(o)[:780]
            action = o["decision"]["action"]
            if action == "complete_work":
                self.second = next(
                    (pid for pid in w._software()["patches"] if pid != "patch-1"), None
                )
            bundle = w._bundle(A)[2]
            issues = w._dependency_gaps(A, DOWN)
            row = dict(
                tool=action,
                actor=o["worker_id"],
                caches=changes,
                available_edits=w._editable_packages(A),
                missing=issues,
                included=bundle["included_patch_ids"],
                value=bundle["files"]["sample.py"].strip(),
                published=list(w._software()["patches"]),
            )
            if action == "run_tests":
                row["test_result"] = r["result"]["versioned_test"]["execution_status"]
            print("AUDIT", row, flush=True)
            rows.append(row)
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED"
        pubs = list(w._software()["patches"].values())
        self.report = dict(
            scenario="Synthetic D4 prerequisite inserted at fixture setup. No autonomous selection.",
            steps=rows,
            closure_description=self.label,
            after_completion=getattr(self, "before_repeat", self.post_tools),
            same_published_source=len(pubs) == 2
            and pubs[0]["source_reference"] == pubs[1]["source_reference"],
            terminal=w.protocol()["terminal"],
        )


if __name__ == "__main__":
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    sdk.local.configure("Q")
    scenario = Dependency()
    with (
        TemporaryDirectory() as tmp,
        patch.object(sdk, "DEST", Path(tmp)),
        patch.object(sdk.local, "dump", lambda *a: None),
    ):
        sdk.sdk.test("Q", submit=True, scenario=scenario)
    OUT.parent.mkdir(exist_ok=True, parents=True)
    OUT.write_text(json.dumps(scenario.report, indent=2) + "\n")
