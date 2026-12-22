"""Owner-only continuation. The pre-exchange snapshot is the only permitted source."""

from copy import deepcopy
import json
import time

from proworksim_coding.compact import fixed_work
from proworksim_coding.continuation import resume
from proworksim_coding.graph_window import GraphWindow
from proworksim_coding.independence import intervention
from proworksim_coding.managed import deactivate
from proworksim_coding.temporal import Timeline


def branch(task, point, condition, model, folder, *, receipt_only=False):
    actor = point["owner"]
    if actor != "A" or point["remaining"] != model.remaining:
        raise ValueError("different owner or budget")
    state = point["owner_state"]
    if state["base"] != task["base_tree"] or state["attachments"] or state["member"] != actor:
        raise ValueError("not a clean common owner state")
    if receipt_only:
        text, artifact = ("" if condition == "C0" else point["packet"]["fields"]["report"]), None
    else:
        text, artifact = intervention(point, condition)
    t = Timeline(
        dict(
            task,
            arm="K",
            flow=True,
            verification=True,
            unified=True,
            adaptive=True,
            run_id=point["run"] + "/" + condition,
            evidence_arm="owner",
            save_exchange=False,
        )
    )
    t.clock = time.time()
    t.graph(fixed_work(task["requirements"], True), 1)
    t.current[actor] = state["candidate"]["tree"]
    t.work[t.package[actor]]["tree"] = t.current[actor]
    t.registry["current_files"][actor] = state["candidate"]["manifest"]
    mail = []
    if text:
        msg = deepcopy(artifact or {})
        fields = point["packet"]["fields"]
        if fields["source"] != "B" or (
            artifact
            and (
                msg["tree"] != fields["version"]
                or msg["recipient"] != actor
                or msg["author"] != "B"
            )
        ):
            raise ValueError("packet lineage mismatch")
        msg.update(
            author="B",
            recipient=actor,
            id="F1",
            mode="paired_replay",
            message=text,
            tree=fields["version"],
            sent_at=t.clock,
            workspace="frozen/B",
            organization_version=1,
        )
        msg.pop("details", None)
        t.send(msg)
        mail = [msg]
    t.closed.add("B")
    t.graph(deactivate(t.plan, t.closed), 2)
    t.emit("opening", "controller", condition, status="restored_owner", graph=t.plan, order=[])
    t.emit(
        "same_owner",
        "controller",
        actor,
        tree=t.current[actor],
        remaining=model.remaining,
        origin=point["pre_event"],
    )
    model.audit_contract = True
    coordinator = GraphWindow("frozen", folder)
    if artifact:
        from base64 import b64decode
        from hashlib import sha256

        data = b64decode(artifact["patch"], validate=True)
        assert sha256(data).hexdigest() == artifact["digest"]
    result = resume(t, {actor: deepcopy(state)}, mail, model, folder, coordinator=coordinator)
    if artifact:
        from proworksim_coding.team import store

        store(folder, artifact)
    (folder / "terminal.json").write_text(json.dumps(result))
    (folder / "organization.json").write_text(json.dumps(coordinator.final(t)))
    from proworksim_coding.independence import journal

    journal(folder, t)
    (folder / "timeline.json").write_text(json.dumps(t.events))
    return result, t
