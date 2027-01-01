"""First-pass reviewers.

GroqJudge asks GPT-OSS 120B via Groq to grade a submission against the rubric and returns
validated structured output. HeuristicJudge is an offline stand-in with a few
simple rule checks, so the pipeline and tests run without an API key.
"""
from __future__ import annotations

import os
import re
from typing import Protocol

from pydantic import BaseModel, Field, ValidationError

from .rubric import Rubric, Severity, worst


class Finding(BaseModel, extra="forbid"):
    criterion: str
    severity: Severity
    rationale: str = Field(description="One or two sentences a reviewer can check against the source.")


class Verdict(BaseModel, extra="forbid"):
    findings: list[Finding]
    rework_note: str = Field(description="Specific instructions to the annotator. Empty if nothing needs fixing.")

    @property
    def overall(self) -> str:
        return worst([f.severity for f in self.findings])


class Judge(Protocol):
    name: str

    def review(self, rubric: Rubric, task: str, source: str, response: str) -> Verdict: ...


SYSTEM_PROMPT = """You are a senior quality reviewer for AI training data.
Grade the annotator's response against each rubric criterion, using only the source document as ground truth.
Severity scale: pass (no issue), minor (cosmetic), major (a reviewer must fix it), critical (the critical_if condition is met).
Quote the exact words that cause each issue in the rationale. Do not invent problems; if a criterion is met, mark it pass.
Write the rework note as direct, actionable instructions to the annotator."""


class GroqJudge:
    name = "groq"

    def __init__(self, model: str | None = None, client=None):
        from groq import Groq

        self.model = model or os.getenv("JUDGE_MODEL", "openai/gpt-oss-120b")
        if client is None and not os.getenv("GROQ_API_KEY"):
            raise ValueError("Set GROQ_API_KEY when JUDGE_BACKEND=groq")
        self.client = client or Groq()

    def review(self, rubric: Rubric, task: str, source: str, response: str) -> Verdict:
        criteria = "\n".join(f"- {c.id}: {c.question} (critical if: {c.critical_if})" for c in rubric.criteria)
        prompt = (
            f"<rubric name=\"{rubric.name}\">\n{criteria}\n</rubric>\n\n"
            f"<task>\n{task}\n</task>\n\n<source>\n{source}\n</source>\n\n"
            f"<annotator_response>\n{response}\n</annotator_response>\n\n"
            "Return one finding per rubric criterion, in rubric order."
        )
        from groq import APIError

        try:
            result = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "rubric_verdict",
                        "strict": True,
                        "schema": Verdict.model_json_schema(),
                    },
                },
            )
        except APIError:
            return self._unavailable(rubric)

        if not result.choices or result.choices[0].finish_reason != "stop":
            return self._unavailable(rubric)
        try:
            verdict = Verdict.model_validate_json(result.choices[0].message.content or "")
        except ValidationError:
            return self._unavailable(rubric)

        if [f.criterion for f in verdict.findings] != [c.id for c in rubric.criteria]:
            return self._unavailable(rubric)
        return verdict

    @staticmethod
    def _unavailable(rubric: Rubric) -> Verdict:
        return Verdict(
            findings=[
                Finding(criterion=c.id, severity="major", rationale="AI review unavailable; needs a human.")
                for c in rubric.criteria
            ],
            rework_note="",
        )


_NUM = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s*(?:-|–|to)\s*\d+)?\b")
_ABSOLUTES = ("always", "never", "guaranteed", "any time", "anytime")


class HeuristicJudge:
    """Offline checks: bullet count, numbers missing from the source, absolute words the source doesn't use."""

    name = "heuristic"

    def review(self, rubric: Rubric, task: str, source: str, response: str) -> Verdict:
        findings: list[Finding] = []
        notes: list[str] = []
        ids = {c.id for c in rubric.criteria}

        want = re.search(r"exactly\s+(\d+)\s+bullet", task, re.I)
        bullets = [l for l in response.splitlines() if l.strip().startswith(("-", "*", "•"))]
        if "instruction_following" in ids:
            if want and len(bullets) != int(want.group(1)):
                sev = "critical" if not bullets else "minor"
                findings.append(Finding(criterion="instruction_following", severity=sev,
                                        rationale=f"Task asks for exactly {want.group(1)} bullets; response has {len(bullets)}."))
                notes.append(f"Use exactly {want.group(1)} bullet points.")
            else:
                findings.append(Finding(criterion="instruction_following", severity="pass", rationale="Format matches the task."))

        if "faithfulness" in ids:
            src_nums = {n.replace(" ", "") for n in _NUM.findall(source)}
            bad = sorted({n for n in _NUM.findall(response) if n.replace(" ", "") not in src_nums})
            absol = []
            for term in _ABSOLUTES:
                pattern = rf"\b{re.escape(term)}\b"
                if re.search(pattern, response, re.I) and not re.search(pattern, source, re.I):
                    absol.append(term)
            if bad or absol:
                parts = ([f"numbers not in source: {', '.join(bad)}"] if bad else []) + \
                        ([f"absolute terms not in source: {', '.join(absol)}"] if absol else [])
                findings.append(Finding(criterion="faithfulness", severity="critical", rationale="; ".join(parts) + "."))
                notes.append("Correct every claim so it matches the source exactly.")
            else:
                findings.append(Finding(criterion="faithfulness", severity="pass", rationale="All numbers appear in the source."))

        if "completeness" in ids:
            key_nums = {n for n in _NUM.findall(source)}
            reported = {re.sub(r"\s+", "", n) for n in _NUM.findall(response)}
            missing = [n for n in key_nums if re.sub(r"\s+", "", n) not in reported]
            if missing:
                findings.append(Finding(criterion="completeness", severity="major",
                                        rationale=f"Key figures from the source are missing: {', '.join(sorted(missing))}."))
                notes.append("Cover every key condition in the source.")
            else:
                findings.append(Finding(criterion="completeness", severity="pass", rationale="Key figures are covered."))

        if "tone" in ids:
            rude = [w for w in ("stupid", "obviously", "just read", "ridiculous") if w in response.lower()]
            findings.append(Finding(criterion="tone", severity="major" if rude else "pass",
                                    rationale=f"Unprofessional wording: {', '.join(rude)}." if rude else "Tone fits the audience."))
            if rude:
                notes.append("Rewrite in a friendly, professional tone.")

        return Verdict(findings=findings, rework_note=" ".join(notes))


def make_judge(backend: str | None = None) -> Judge:
    backend = (backend or os.getenv("JUDGE_BACKEND", "heuristic")).lower()
    if backend not in {"groq", "heuristic"}:
        raise ValueError(f"Unknown judge backend: {backend}")
    return GroqJudge() if backend == "groq" else HeuristicJudge()
