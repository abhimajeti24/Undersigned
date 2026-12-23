"""Run the whole product on this computer with no AI key.

Everything is real except the model: the pages, quotes, database, review steps and dates. The answers
come from the sample lease, so upload web/public/sample/lease-v1.pdf (and lease-v2.pdf to compare).
"""

import json
import os
import re
import time

os.environ.setdefault("DEV_LOGIN", "1")

import build_sample as sample

from contracts import ask, compare, dates, model, review, web


def quote(contract: str, words: str | None) -> dict | None:
    """Name the passage that holds the words, as the model is asked to."""
    if words is None:
        return None
    squashed = " ".join(words.split())
    for passage in contract.split("\n\n["):
        if squashed in " ".join(passage.split()):
            return {"passage": int(re.search(r"\d+", passage)[0]), "words": words}
    return {"passage": 1, "words": words}


def complete(contract: str, task: str, schema: type, effort: str = "medium"):
    time.sleep(float(os.environ.get("STAND_IN_SECONDS", "1.5")))
    if schema is review.Guess:
        return schema(kind="lease")
    if schema is review.Results:
        checks = json.loads(re.search(r"<checks>\n(.*?)\n</checks>", task, re.DOTALL)[1])
        rows = []
        for check in checks:
            found = sample.FINDINGS.get(
                check["id"], ("not_covered", "low", "Not in the sample.", "", None)
            )
            names = ("outcome", "severity", "explanation", "suggestion")
            rows.append(
                {
                    "check_id": check["id"],
                    **dict(zip(names, found)),
                    "quote": quote(contract, found[4]),
                }
            )
        return schema.model_validate({"results": rows})
    if schema is ask.Draft:
        words = set(re.findall(r"\w{4,}", task.lower()))
        question, status, answer, proof = max(
            sample.ANSWERS, key=lambda a: len(words & set(re.findall(r"\w{4,}", a[0].lower())))
        )
        return schema(
            status=status,
            answer=f"(Prepared answer to “{question}”) {answer}",
            quotes=[quote(contract, q) for q in proof],
        )
    if schema is dates.Extracted:
        names = ("label", "anchor", "direction", "amount", "unit")
        return schema.model_validate(
            {
                "anchors": [
                    {"id": i, "label": label, "day": day, "quote": quote(contract, words)}
                    for i, label, day, words in sample.ANCHORS
                ],
                "rules": [
                    {**dict(zip(names, r)), "quote": quote(contract, r[5])} for r in sample.RULES
                ],
            }
        )
    assert schema is compare.Explanations
    wording = {k: v.split(" ", 1)[1] for k, v in sample.EDITS.items() if v}
    wording |= {"4.3": sample.ADDED_AFTER["4.2"].split(" ", 1)[1], "9.1": "may work from the Home"}
    items = []
    for number, passage in enumerate(contract.split("\n\n["), 1):
        squashed = " ".join(passage.split())
        clause = next((k for k, words in wording.items() if words in squashed), None)
        effect, summary = sample.CHANGED.get(clause, ("neutral", "Not one of the sample changes."))
        items.append({"number": number, "effect": effect, "summary": summary})
    return schema.model_validate({"items": items})


if __name__ == "__main__":
    model.complete = complete
    print("Prepared answers, no AI. Open http://127.0.0.1:8000/app")
    web.main()
