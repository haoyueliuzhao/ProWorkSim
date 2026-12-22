"""A real, new owner-only prefix followed by blinded historical information interventions."""

import json
import time
from contextlib import closing
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn
from proworksim_coding.graph_window import initialize
from proworksim_coding.independence import first, observe, journal
from proworksim_coding.temporal import Timeline
from owner_v3566 import branch


def prefix(task, model, folder):
    folder.mkdir(parents=True)
    t = Timeline(dict(task, arm="K", evidence_arm="B2", unified=True, verification=True, flow=True))
    t.clock = time.time()
    model.audit_contract = True
    initialize(t, model, "K")
    with closing(Actor(t.task, "A", True, folder, model.model)) as actor:
        while model.remaining > 4000000:
            ctx = dict(
                phase="independent", remaining_team_tokens=model.remaining, delivery_phase="working"
            )
            r = worker_turn(actor, t, "A", [], model, None, ctx)
            t.clock = time.time()
            t.step(dict(r, member="A"))
            t.events[t.last_action["A"] - 1].update(
                requests=r["responses"], tokens=r["turn_tokens"]
            )
            observe(t, "A", r)
            journal(folder, t)
            if r["status"] != "paused":
                break
            if first(t, "A"):
                actor.send(dict(save_point=True))
                s = actor.read(120)["state"]
                if s["candidate"]["tree"] != t.current["A"] or s["attachments"] or t.messages:
                    raise ValueError("unsafe prefix")
                return dict(
                    run=task["run_id"],
                    owner="A",
                    remaining=model.remaining,
                    owner_state=s,
                    pre_event=len(t.events),
                    initial=first(t, "A"),
                )
    raise ValueError("No complete independent checkpoint before prefix limit")


def arm(task, point, packet, condition, model, folder):
    if packet["head"] != task["actor_head"] or task["run_id"] != point["run"]:
        raise ValueError("different task")
    if condition not in ("C0", "C1", "C2", "C3"):
        raise ValueError(condition)
    # An archived claim is never labelled a result from the current checkout.
    text = (
        "Archived peer excerpt, uncertain. It concerns a separate run at the same repository baseline. "
        "Candidate names, tests and claims in it do not certify your version. Check independently.\n"
    )
    text += packet["challenge" if condition == "C3" else "report"]
    if condition == "C2":
        text += (
            "\nRead-only source attachment from the pinned original checkout (not a proposed edit):\n"
            + json.dumps(packet["source"], ensure_ascii=False)
        )
    material = dict(fields=dict(report=text, source="B", version=task["base_tree"], details={}))
    return branch(task, dict(point, packet=material), condition, model, folder, receipt_only=True)
