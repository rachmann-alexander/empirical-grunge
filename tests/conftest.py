"""Fake LLM and a small project; the tests need no API key and no network."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PAPER = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\section{Results}
The mean exam score was %(mean_a)s in group A and %(mean_b)s in group B (Table~2, Section 4).
In 2024, %(n)s students took part; 50\%% of them were in group A.
An invented effect of %(invented)s appears here.
\begin{figure}\includegraphics[width=0.9\linewidth]{figures/fig_score_by_group.png}\caption{x}\end{figure}
\cite{smith2020}
\end{document}
"""


class FakeLLM:
    """Answers each agent by the text of its system prompt; records the calls."""

    def __init__(self, name: str = "fake:model", fail_images: bool = False):
        self.name = name
        self.calls: list[dict] = []
        self.fail_images = fail_images

    def complete(self, system: str, user: str, images=None) -> str:
        from empirical_grunge.llm import LLMError

        self.calls.append({"system": system, "user": user, "images": len(images or [])})
        if images and self.fail_images:
            raise LLMError("HTTP 400: images not supported")
        if "venue-compliant paper outline" in system:
            return "```json\n" + json.dumps({
                "plotting_plan": [{"figure_id": "fig_score_by_group", "title": "Score by group", "plot_type": "plot",
                                   "data_source": ["D01"], "objective": "Box plot of score by group",
                                   "aspect_ratio": "4:3"}],
                "section_plan": [{"section_title": "Results", "subsections": [
                    {"subsection_title": "Scores", "content_bullets": ["means"], "citation_hints": ["smith2020"]}]}],
            }) + "\n```"
        if "given the raw data" in system:
            return "A box plot of score (y) by group (x)."
        if "refine and enrich" in system:
            return "A box plot of score by group, colours #0072B2 and #E69F00."
        if "statistical plot illustrator" in system:
            load = re.search(r"(pd\.read_csv\([^\n]*\))", user).group(1)
            out = re.search(r"plt\.savefig\(('[^']+')", user).group(1)
            return ("```python\ndf = " + load + "\nfig, ax = plt.subplots()\n"
                    "df.boxplot(column='score', by='group', ax=ax)\n"
                    f"plt.savefig({out}, dpi=DPI, bbox_inches='tight')\n```")
        if "sanity check" in system:
            return json.dumps({"critic_suggestions": "No changes needed.", "revised_description": "No changes needed."})
        if "figure captions" in system:
            return "Figure 1: Exam score by group."
        if "Complete a research paper" in system:
            return "Here it is:\n```latex\n" + PAPER % {"mean_a": "71.5", "mean_b": "64.25", "n": "8",
                                                       "invented": "99.9"} + "```"
        if "You are a reviewer" in system:
            overall = 6 if "invented effect of 12.5" in user else 5
            return ("THOUGHT:\nfine\n\nREVIEW JSON:\n```json\n" + json.dumps({
                "Summary": "A study.", "Strengths": ["clear"], "Weaknesses": ["invented effect"],
                "Originality": 2, "Quality": 2, "Clarity": 3, "Significance": 2, "Questions": ["Which test?"],
                "Limitations": ["small n"], "Ethical Concerns": False, "Soundness": 2, "Presentation": 3,
                "Contribution": 2, "Overall": overall, "Confidence": 3, "Decision": "Reject"}) + "\n```")
        if "Rebuttal via Revision" in system:
            assert "were not found" in user  # the number check reaches the refinement agent
            return ("```json\n{\"addressed_weaknesses\": [\"removed the invented effect\"], \"integrated_answers\": [], "
                    "\"actions_taken\": [\"fixed 99.9\"]}\n```\n```latex\n"
                    + PAPER % {"mean_a": "71.5", "mean_b": "64.25", "n": "8", "invented": "12.5"} + "```")
        if "final gatekeeper" in system:
            m = re.search(r"--- CURRENT LATEX SOURCE \(paper.tex\) ---\n(.*)", user, re.S)
            return "```json\n{\"critical_errors\": [], \"minor_issues\": [], \"actions_taken\": []}\n```\n```latex\n" \
                + m.group(1).strip() + "\n```"
        raise AssertionError("unexpected prompt: " + system[:80])


CSV = "id,group,score\n1,A,70\n2,A,73\n3,A,71\n4,A,72\n5,B,60\n6,B,66\n7,B,65\n8,B,66\n"
BIB = "@article{smith2020,\n  title={A study},\n  author={Smith, Jo},\n  year={2020},\n  abstract={About scores.}\n}\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    from empirical_grunge.project import init_project

    monkeypatch.chdir(tmp_path)
    p = init_project(tmp_path / "projects" / "demo")
    (p / "idea.md").write_text("# Idea\nRQ: Does teaching method A raise exam scores?\n", encoding="utf-8")
    (p / "experimental_log.md").write_text("# Log\nt(6) = 3.21, p = .018\n", encoding="utf-8")
    (p / "data" / "scores.csv").write_text(CSV, encoding="utf-8")
    (p / "data" / "codebook.md").write_text("score: exam points 0-100\n", encoding="utf-8")
    (p / "literature" / "refs.bib").write_text(BIB, encoding="utf-8")
    (p / "project.toml").write_text('[study]\nresearch_question = "Does A help?"\n[format]\ncompile = false\n',
                                    encoding="utf-8")
    return p
