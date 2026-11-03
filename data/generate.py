"""Generate made-up submissions for the demo. Nothing here comes from real projects or real people."""
from __future__ import annotations

import json
import random
from pathlib import Path

DOCS = [
    ("Refunds are available within 30 days of purchase with a receipt. Digital products are refundable only if not downloaded. Refunds go back to the original payment method within 5-7 business days.",
     ["You can get a refund within 30 days of purchase if you have your receipt.",
      "Digital products can be refunded only if you haven't downloaded them.",
      "Your money goes back to your original payment method within 5-7 business days."]),
    ("Standard delivery takes 3-5 business days. Express delivery takes 1 business day and costs 12 dollars. Orders over 50 dollars ship free with standard delivery.",
     ["Standard delivery arrives in 3-5 business days.",
      "Express delivery takes 1 business day and costs 12 dollars.",
      "Orders over 50 dollars get free standard delivery."]),
    ("Accounts lock after 5 failed sign-in attempts. Locked accounts unlock automatically after 30 minutes. Support can unlock an account sooner after verifying your identity.",
     ["Your account locks after 5 failed sign-in attempts.",
      "It unlocks by itself after 30 minutes.",
      "Support can unlock it sooner once they verify it's you."]),
]
TASK = "Summarise this policy for a customer in exactly 3 bullet points, in a friendly tone."


def corrupt(bullets: list[str], kind: str, rng: random.Random) -> list[str]:
    b = list(bullets)
    if kind == "wrong_number":
        b[0] = b[0].replace("30", "60").replace("3-5", "2-3").replace("5 failed", "10 failed")
    elif kind == "absolute":
        b[1] = "This is always possible, no conditions."
    elif kind == "extra_bullet":
        b.append("Contact us any time if you need help!")
    elif kind == "missing":
        b = b[:2] + ["Let us know if you have questions."]
    elif kind == "rude":
        b[2] = b[2] + " Obviously, just read the policy next time."
    return b


def generate(n: int = 60, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    kinds = ["clean"] * 6 + ["wrong_number", "absolute", "extra_bullet", "missing", "rude"]
    rows = []
    for i in range(n):
        src, gold = rng.choice(DOCS)
        kind = rng.choice(kinds)
        bullets = gold if kind == "clean" else corrupt(gold, kind, rng)
        rows.append({"annotator_id": f"ann-{rng.randint(1, 8):02d}", "task": TASK, "source": src,
                     "response": "\n".join(f"- {x}" for x in bullets), "injected_issue": kind})
    return rows


if __name__ == "__main__":
    out = Path(__file__).with_name("sample_submissions.jsonl")
    out.write_text("\n".join(json.dumps(r) for r in generate()) + "\n")
    print(f"wrote {out}")
