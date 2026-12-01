"""
E.D.I.T.H. — Research & Intelligence Module (Module 8)

Scope note: EDITH's own process has no live internet access. This module
does NOT fetch pages itself — it synthesizes report output from source
material you (or the Gemini Live tool call) already gathered, e.g. search
snippets pulled via Gemini's own web-browsing tool, or text you paste in.
That keeps this module honest about what it actually does versus what a
real production build would need (a search API key + a fetch layer).

Output formats match the spec: Briefings, Reports, Executive Summaries.
Presentations/PDFs are left to the existing pptx/pdf tooling in your
broader Claude workflow rather than reimplemented here.
"""

from dataclasses import dataclass, field
from typing import List
import time

import config

try:
    from google import genai
except ImportError:
    genai = None


@dataclass
class Source:
    title: str
    content: str
    url: str = ""


@dataclass
class ResearchRequest:
    topic: str
    sources: List[Source] = field(default_factory=list)
    format: str = "briefing"   # briefing | report | executive_summary


FORMAT_INSTRUCTIONS = {
    "briefing": (
        "Write a short, punchy briefing (150-250 words). Lead with the "
        "single most important fact. No filler, no throat-clearing."
    ),
    "report": (
        "Write a structured report with clear section headers: Overview, "
        "Key Findings, Analysis, Recommendations. 400-700 words."
    ),
    "executive_summary": (
        "Write a 3-5 bullet executive summary. Each bullet is one concrete, "
        "decision-relevant fact — no vague generalities."
    ),
}


class ResearchModule:
    def __init__(self):
        self.client = genai.Client(api_key=config.GEMINI_API_KEY) if (genai and config.GEMINI_API_KEY) else None

    def _build_prompt(self, req: ResearchRequest) -> str:
        source_block = "\n\n".join(
            f"[Source: {s.title}{' — ' + s.url if s.url else ''}]\n{s.content}"
            for s in req.sources
        ) or "(no sources provided — answer from general knowledge, and say so)"

        instruction = FORMAT_INSTRUCTIONS.get(req.format, FORMAT_INSTRUCTIONS["briefing"])
        return (
            f"Topic: {req.topic}\n\n"
            f"Sources:\n{source_block}\n\n"
            f"Task: {instruction}\n"
            "Only state facts supported by the sources above; flag anything "
            "you're inferring rather than reading directly."
        )

    def generate(self, req: ResearchRequest) -> dict:
        prompt = self._build_prompt(req)
        if not self.client:
            return {
                "status": "no_api_key",
                "prompt_preview": prompt[:500],
                "note": "Set GEMINI_API_KEY to actually generate this report.",
            }
        response = self.client.models.generate_content(
            model=config.GEMINI_TEXT_MODEL,
            contents=prompt,
        )
        return {
            "status": "ok",
            "topic": req.topic,
            "format": req.format,
            "generated_at": time.time(),
            "text": response.text,
        }


if __name__ == "__main__":
    rm = ResearchModule()
    req = ResearchRequest(
        topic="Status of N.A.L.A. fresh-build roadmap",
        sources=[Source(title="Internal notes", content="Phases 8, 2, 3 complete. Phase 9 (SQLite memory), "
                                                          "Phase 11 (HUD), and vision wiring remain.")],
        format="executive_summary",
    )
    print(rm.generate(req))
