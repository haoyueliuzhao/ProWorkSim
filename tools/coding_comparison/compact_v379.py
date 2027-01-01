"""Next writer interface smoke test. Do not edit either writer's sealed outputs."""

from inputs_v379 import ART, CACHE, read, fixed, ROOT, digest
import json, re


def choices(packet, raw):
    b = packet["before"]
    if b["routable"] != raw["routable"][:8]:
        raise ValueError("public menu drift")

    def receipts(ids, kinds):
        return [ref for ref in ids if packet["events"][ref]["event_type"] in kinds]

    return dict(
        operations=b["tools"],
        triggers=b["triggers"],
        facts=b["facts"],
        routes=raw["routable"],
        decision=receipts(packet["decision"], {"partner_decision", "organization_result"}),
        observations=receipts(
            packet["later"] + packet["owner_followup"],
            {
                "action",
                "send",
                "artifact_checkpoint",
                "check_result",
                "terminal_test",
                "assignment_result",
                "artifact_review",
                "execution_incident",
                "handoff_saved",
                "independent_inspection",
            },
        ),
    )


def bind_sources(packet, options, decision, observation, basis):
    if decision not in options["decision"] or observation not in options["observations"]:
        raise ValueError("choose one real decision and a later work event")
    refs = {decision, observation, *re.findall(r"\b(?:D0|S):\d+", basis)}
    if not refs <= packet["events"].keys():
        raise ValueError("unavailable citation")
    if packet["events"][decision]["event_id"] >= packet["events"][observation]["event_id"]:
        raise ValueError("invalid order")
    return sorted(refs, key=lambda x: (x.split(":")[0], int(x.split(":")[1])))


def main():
    book = {}
    recovered = []
    unavailable = []
    for w, case in read(ART / "source.json")["cases"].items():
        pkt = read(CACHE / f"inputs/{w}.json")
        binding = pkt["run_bindings"]["D0"]
        folder = ROOT.parent / "generation" / f"D0-{binding['seed']}" / binding["task_id"]
        req = next(
            x["request"]
            for x in read(folder / "timeline.json")
            if x["event_type"] == "partner_decision" and x["source_event"] == case["window"]
        )
        path = next(
            f.with_name("request.json")
            for f in (folder / "calls/OSA").glob("*/response.json")
            if read(f)["id"] == req
        )
        raw = json.loads(read(path)["messages"][1]["content"])
        menu = choices(pkt, raw)
        if len(menu["routes"]) > len(pkt["before"]["routable"]):
            recovered.append(w)
        for ref in pkt["decision"]:
            route = pkt["events"][ref].get("operation_fields", {}).get("delivery")
            if route and pkt["events"][ref]["status"] == "accepted":
                assert route in menu["routes"]
        if menu["observations"]:
            d, e = menu["decision"][0], menu["observations"][0]
            assert bind_sources(pkt, menu, d, e, f"{e} {d} {e}") == [d, e]
        else:
            unavailable.append(w)
        book[w] = menu
    fixed(CACHE / "typed-options.json", book)
    fixed(
        ART / "options.json",
        dict(
            windows=len(book),
            expanded_routes=recovered,
            insufficient_followup=unavailable,
            sha=digest(book),
            stage="offline only",
        ),
    )
    print(recovered, unavailable)


if __name__ == "__main__":
    main()
