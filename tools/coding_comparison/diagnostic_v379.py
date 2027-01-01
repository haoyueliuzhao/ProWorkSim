"""Measure reference failures without rewriting a single original output."""

from review_v379 import inputs, check, CACHE, ART, fixed, read
from collections import Counter
import re


def run():
    a, b = inputs()
    assert a.keys() == b.keys()
    errors = Counter()
    trunc = Counter()
    attention = []
    for w, v in sorted(b.items()):
        data = read(CACHE / f"inputs/{w}.json")
        refs = data["events"]
        c = v["card"]
        if v.get("invalid"):
            trunc[
                (v["finish"], v["usage"]["completion_tokens_details"]["reasoning_tokens"] >= 8000)
            ] += 1
        if check(data, c) == "reference":
            source = set(c["source"])
            basis = set(re.findall(r"\b(?:D0|S):\d+", c["basis"]))
            errors[
                "outside_packet" if (source | basis) - refs.keys() else "omitted_from_source"
            ] += 1
        for ref in data["decision"]:
            choice = refs[ref]
            if choice["event_type"] != "partner_decision" or choice["status"] != "accepted":
                continue
            delivery = choice.get("operation_fields", {}).get("delivery")
            if delivery and delivery not in data["before"]["routable"]:
                attention.append(w)
    out = dict(
        broken_reference=dict(errors),
        truncated=[dict(finish=k[0], reasoning_ge_8000=k[1], n=n) for k, n in trunc.items()],
        missing_selected_route=attention,
    )
    fixed(ART / "diagnostic.json", out)
    print(out)


if __name__ == "__main__":
    run()
