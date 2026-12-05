"""Score interpretable first-draft ideas regardless of compiler acceptance."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_response_retrieval_v284 as final
from study_response_retrieval_v284 import OUT, RUN, read, save, identity, paid, RUBRIC


def collect():
    m = read(RUN / "quality-mapping.json")
    cards = list(read(OUT / "catalogue.json"))
    scores = {}

    def one(item):
        k, meta = item
        packet = read(OUT / "quality-inputs" / (k + ".json"))
        options = {}
        source = {}
        for l, a in meta["labels"].items():
            files = list(
                (RUN / "generation" / a / meta["site"] / "draft/api").glob("*/response.json")
            )
            if len(files) != 1:
                options[l] = None
                continue
            body = read(files[0])
            msg = body["choices"][0]["message"]
            cs = msg.get("tool_calls") or []
            source[l] = dict(response=identity(body), finish=body["choices"][0]["finish_reason"])
            # An incomplete object or readable natural-language response may still convey semantic intent.
            text = cs[0]["function"]["arguments"] if len(cs) == 1 else msg.get("content") or ""
            try:
                original = json.loads(text)
            except ValueError:
                original = {"original_text": text[:6500], "truncated_for_review": len(text) > 6500}
            options[l] = final.anonymize(original, cards)
        masked = dict(public_state=packet["public_state"], options=options)
        save(OUT / "raw-quality-inputs" / (k + ".json"), masked)
        prompt = (
            RUBRIC
            + " You are rating the FIRST model proposal. Executability status, later repairs and outcomes are hidden. Judge the meaning even if the formatting or compiler would reject it. If no meaningful proposal is present use -1."
        )
        schema = final.quality_schema()
        v = paid("raw-semantic", k, prompt, masked, schema, 2600)
        ballots = v.get("answer") or final.decode("raw-semantic", k, schema)
        for l in set(options) - ballots.keys():
            alt = paid(
                "raw-semantic-single",
                k + "-" + l,
                prompt + " Rate the only original proposal.",
                dict(public_state=packet["public_state"], proposal=options[l]),
                schema["properties"][l],
                800,
            )
            if alt.get("answer"):
                ballots[l] = alt["answer"]
        return k, dict(source=source, votes=ballots)

    with ThreadPoolExecutor(10) as pool:
        scores = dict(pool.map(one, m.items()))
    save(OUT / "raw-semantics.json", scores)


if __name__ == "__main__":
    collect()
