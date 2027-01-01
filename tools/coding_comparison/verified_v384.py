"""Audit the actual isolated client wire receipt and its working assignment."""

from readout_v384 import DATA, ART, read, accepted, sha, score, normalize, fixed
from verify_v384 import PLAN, REQUESTS
from collections import Counter
import json


def run():
    root = DATA / "local-v384v"
    config = read(PLAN)
    data = {}
    counts = Counter()
    salts = set()
    for q, expected in config["cases"].items():
        records = []
        payload = read(REQUESTS / (q + ".json"))
        assert sha(payload) == expected
        state = json.loads(payload["messages"][1]["content"])
        for rep in range(config["repeats"]):
            d = root / (q + str(rep))
            done = read(d / "done.json")
            (folder,) = (d / "calls/OSA").iterdir()
            req = read(folder / "request.json")
            res = read(folder / "response.json")
            assert done["request"] == res["id"] and done["usage"] == res["usage"]
            assert all(req[k] == v for k, v in payload.items())
            salt = req.pop("cache_salt")
            assert salt and salt not in salts
            salts.add(salt)
            assert req["temperature"] == 0 and req["seed"] == config["seed"]
            u = res["usage"]
            counts.update(
                dict(
                    calls=1,
                    input=u["prompt_tokens"],
                    output=u["completion_tokens"],
                    total=u["total_tokens"],
                )
            )
            status, op = accepted(req, res)
            msg = res["choices"][0]["message"]
            for call in msg.get("tool_calls") or []:
                counts["removed_id_in_output"] += int('"R2"' in call["function"]["arguments"])
            records.append(
                dict(
                    request=sha(req),
                    status=status,
                    decision=normalize(op),
                    answer=sha(
                        [
                            msg.get("content"),
                            [v.get("function") for v in msg.get("tool_calls") or []],
                        ]
                    ),
                    cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                    tokens=u["total_tokens"],
                )
            )
        assert len({r["request"] for r in records}) == 1
        verdict = score(records)
        counts.update(verdict)
        data[q] = dict(allowed=["issue", *state["requirements"]], records=records, verdict=verdict)
        print(q, verdict["stable"], [json.loads(r["decision"]) or r["status"] for r in records][:1])
    print(counts)
    fixed(ART / "verification-results.json", dict(summary=dict(counts), cases=data))


if __name__ == "__main__":
    run()
