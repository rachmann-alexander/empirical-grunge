"""Steps of a build, following PaperOrchestra (outline -> plots -> section writing -> refinement -> format)
with the grounding of synthesis-grunge (every number of the paper is checked against the materials):

1. Data profile: the program reads data/ and computes descriptive statistics         (profile.py)
2. Outline: plotting plan and section plan                                            (role outline)
3. Figures: planner, stylist, code, critic, caption                                   (figures.py)
4. Section writing: the paper in the LaTeX template                                   (role write)
5. Number check: every number of the paper against log, idea, profile and data        (check.py)
6. Review and refinement: AgentReview scores, the refinement agent revises; a revision
   is kept only if the score does not drop (PaperOrchestra's rule)                    (roles review, revise)
7. Format: compile, the format agent fixes errors and layout; kept only if it compiles (role format)
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from . import __version__, prompts
from .check import build_indexes, check_numbers, decimal_comma_for
from .config import STEP_ROLES, Config
from .figures import FigureContext, figures_list, make_figure
from .latex import (check_latex, check_worklog_and_latex, cited_keys, citation_text, compilation_text,
                    compile_tex, included_figures)
from .llm import LLM, FallbackLLM, LLMError, complete_checked, complete_json
from .profile import Table, number_pool, profile_markdown

log = logging.getLogger(__name__)

SCHEMA_VERSION = "1.0"
SCORE_AXES = ("Originality", "Quality", "Clarity", "Significance", "Soundness", "Presentation", "Contribution",
              "Overall", "Confidence")
PAPER_FILE = "paper.tex"
VERSIONS_DIR = "versions"


@dataclass
class Settings:
    research_question: str = ""
    language: str = "English"
    venue: str = "a peer-reviewed journal or conference in the field of the study"
    max_rows_inline: int = 60
    max_profile_chars: int = 60_000
    plots: bool = True
    max_figures: int = 6
    critic_rounds: int = 2
    critic_image: bool = True
    plot_timeout: int = 120
    dpi: int = 200
    review: bool = True
    review_rounds: int = 2
    reviewers: int = 1
    format: bool = True
    format_rounds: int = 1
    compile: bool = True
    ignore_integers_below: int = 10
    ignore_years: bool = True
    workers: int = 4

    @classmethod
    def from_config(cls, cfg: Config) -> "Settings":
        return cls(
            research_question=cfg.study.research_question, language=cfg.study.language, venue=cfg.study.venue,
            max_rows_inline=cfg.data.max_rows_inline, max_profile_chars=cfg.data.max_profile_chars,
            plots=cfg.plots.enabled, max_figures=cfg.plots.max_figures, critic_rounds=cfg.plots.critic_rounds,
            critic_image=cfg.plots.critic_image, plot_timeout=cfg.plots.timeout, dpi=cfg.plots.dpi,
            review=cfg.review.enabled, review_rounds=cfg.review.rounds, reviewers=cfg.review.reviewers,
            format=cfg.format.enabled, format_rounds=cfg.format.rounds, compile=cfg.format.compile,
            ignore_integers_below=cfg.check.ignore_integers_below, ignore_years=cfg.check.ignore_years,
            workers=cfg.run.workers,
        )


@dataclass
class Materials:
    idea: str
    experimental_log: str
    notes: dict[str, str]  # file name -> text (further material in data/)
    profile: dict
    tables: list[Table]
    template: str
    guidelines: str
    style_guide: str
    citations: list[dict]

    def idea_text(self) -> str:
        """idea.md plus the notes of data/ (codebooks, questionnaires)."""
        extra = "".join(f"\n\n--- further material: data/{k} ---\n{v}" for k, v in self.notes.items())
        return (self.idea or "(no idea.md)") + extra


def _role_map(models: Mapping[str, LLM] | LLM) -> dict[str, LLM]:
    if isinstance(models, Mapping):
        missing = [r for r in STEP_ROLES if r not in models]
        if missing:
            raise ValueError(f"Models missing for roles: {', '.join(missing)}")
        return dict(models)
    return {r: models for r in STEP_ROLES}


def _json_text(x) -> str:
    return json.dumps(x, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- step 2: outline

def make_outline(llm: LLM, mat: Materials, s: Settings, profile_md: str) -> dict:
    data = complete_json(llm, prompts.render("outline_system", venue=s.venue, language=s.language,
                                             max_figures=s.max_figures),
                         prompts.render("outline", idea=mat.idea_text(), experimental_log=mat.experimental_log,
                                        data_profile=profile_md, template=mat.template, guidelines=mat.guidelines,
                                        citation_map=citation_text(mat.citations)))
    plan = [p for p in data.get("plotting_plan") or [] if isinstance(p, dict)]
    return {"plotting_plan": plan[: s.max_figures], "section_plan": data.get("section_plan") or []}


# ---------------------------------------------------------------- step 6: review

def _score(review: dict, axis: str) -> float | None:
    try:
        return float(review.get(axis))
    except (TypeError, ValueError):
        return None


def review_paper(llm: LLM, tex: str, n: int = 1) -> dict:
    """AgentReview; with n > 1 an ensemble whose scores are averaged and whose lists are joined."""
    system, user = prompts.render("review_system"), prompts.render("review", paper=tex)
    reviews = []
    for i in range(n):
        # the ensemble members differ by a marker; otherwise the cache would return the same review n times
        reviews.append(complete_json(llm, system, user + (f"\n(Reviewer {i + 1} of {n})" if n > 1 else "")))
    review = dict(reviews[0])
    if n > 1:
        for axis in SCORE_AXES:
            vals = [v for v in (_score(r, axis) for r in reviews) if v is not None]
            if vals:
                review[axis] = round(sum(vals) / len(vals), 2)
        for key in ("Strengths", "Weaknesses", "Questions", "Limitations"):
            joined = []
            for r in reviews:
                items = r.get(key) or []
                joined += items if isinstance(items, list) else [items]
            review[key] = joined
        review["ensemble"] = reviews
    return review


def scores(review: dict) -> dict[str, float]:
    return {a: v for a in SCORE_AXES if a not in ("Overall", "Confidence") for v in [_score(review, a)] if v is not None}


def decide(old: dict, new: dict) -> str:
    """PaperOrchestra's rule: higher Overall accepts, lower rejects; equal Overall accepts unless the
    sub-scores lose more than they gain."""
    o, n = _score(old, "Overall") or 0, _score(new, "Overall") or 0
    if n > o:
        return "accepted_improvement"
    if n < o:
        return "rejected_score_drop"
    so, sn = scores(old), scores(new)
    gain = sum(max(0.0, sn[a] - so[a]) for a in sn if a in so)
    drop = sum(max(0.0, so[a] - sn[a]) for a in sn if a in so)
    return "rejected_degradation" if drop > gain else "accepted_neutral"


def number_check_text(check: dict, limit: int = 80) -> str:
    missing = [n for n in check["numbers"] if not n["found"]]
    if not missing:
        return "All numbers of the paper were found in the materials."
    lines = [f"- {n['number']}: \"...{n['context']}...\"" for n in missing[:limit]]
    more = f"\n(and {len(missing) - limit} more)" if len(missing) > limit else ""
    return f"{len(missing)} of {check['summary']['checked']} numbers were not found:\n" + "\n".join(lines) + more


# ---------------------------------------------------------------- full run

def run(models, mat: Materials, run_dir: Path, s: Settings) -> dict:
    m = _role_map(models)
    warnings: list[str] = list(mat.profile.get("warnings") or [])
    versions_dir = run_dir / VERSIONS_DIR
    versions_dir.mkdir(exist_ok=True)
    profile_md = profile_markdown(mat.profile, mat.tables, s.max_rows_inline, s.max_profile_chars)
    (run_dir / "data_profile.md").write_text(profile_md + "\n", encoding="utf-8")
    cite_text = citation_text(mat.citations)
    materials = {"experimental_log.md": mat.experimental_log, "idea.md": mat.idea_text()}
    indexes = build_indexes(materials, number_pool(mat.profile, mat.tables, limit=300_000))
    dc = decimal_comma_for(s.language)

    def check(tex: str) -> dict:
        return check_numbers(tex, indexes, dc, s.ignore_integers_below, s.ignore_years)

    log.info("Step 2/7: outline")
    outline = make_outline(m["outline"], mat, s, profile_md)
    (run_dir / "outline.json").write_text(_json_text(outline), encoding="utf-8")

    figs: list[dict] = []
    if s.plots and outline["plotting_plan"]:
        log.info("Step 3/7: %d figures", len(outline["plotting_plan"]))
        ctx = FigureContext(run_dir=run_dir, idea=mat.idea_text(), experimental_log=mat.experimental_log,
                            profile=mat.profile, tables=mat.tables, style_guide=mat.style_guide, language=s.language,
                            max_rows_inline=s.max_rows_inline, critic_rounds=s.critic_rounds,
                            critic_image=s.critic_image, timeout=s.plot_timeout, dpi=s.dpi)
        plans = outline["plotting_plan"]
        with ThreadPoolExecutor(max_workers=s.workers) as pool:
            figs = list(pool.map(lambda p: make_figure(m, p[1], p[0], ctx), enumerate(plans, start=1)))
        seen: set[str] = set()
        for f in figs:  # equal ids would overwrite each other's files
            if f["id"] in seen:
                warnings.append(f"Figure id {f['id']} planned twice; the second one overwrote the first.")
            seen.add(f["id"])
            if not f["ok"]:
                warnings.append(f"Figure {f['id']} failed: {str(f['error'])[:300]}")
            for note in f.get("notes") or []:
                warnings.append(f"Figure {f['id']}: {note}")
        (run_dir / "figures.json").write_text(_json_text(figs), encoding="utf-8")

    log.info("Step 4/7: writing the paper")
    fig_text = figures_list(figs)
    tex = complete_checked(m["write"], prompts.render("write_system", venue=s.venue, language=s.language),
                           prompts.render("write", outline=_json_text(outline), citation_map=cite_text,
                                          idea=mat.idea_text(), experimental_log=mat.experimental_log,
                                          data_profile=profile_md, figures=fig_text, guidelines=mat.guidelines,
                                          template=mat.template), check_latex)
    versions = [{"version": "v0", "step": "write", "file": f"{VERSIONS_DIR}/paper_v0.tex"}]
    (run_dir / versions[0]["file"]).write_text(tex, encoding="utf-8")

    log.info("Step 5/7: number check")
    current_check = check(tex)
    versions[0]["number_check"] = current_check["summary"]

    worklogs: list[dict] = []
    if s.review:
        log.info("Step 6/7: review and refinement (%d rounds)", s.review_rounds)
        try:
            current_review = review_paper(m["review"], tex, s.reviewers)
            versions[0]["review"] = current_review
            for i in range(1, s.review_rounds + 1):
                name = f"v{i}"
                try:
                    worklog, new_tex = complete_checked(
                        m["revise"], prompts.render("revise_system", language=s.language),
                        prompts.render("revise", iteration=i, worklog=_json_text(worklogs) if worklogs else "None",
                                       score=current_review.get("Overall", "?"), review=_json_text(current_review),
                                       guidelines=mat.guidelines, experimental_log=mat.experimental_log,
                                       data_profile=profile_md, number_check=number_check_text(current_check),
                                       citation_map=cite_text, paper=tex),
                        check_worklog_and_latex)
                except LLMError as e:
                    warnings.append(f"Refinement {name} failed: {str(e)[:300]}")
                    break
                new_check = check(new_tex)
                new_review = review_paper(m["review"], new_tex, s.reviewers)
                outcome = decide(current_review, new_review)
                entry = {"version": name, "step": "revise", "file": f"{VERSIONS_DIR}/paper_{name}.tex",
                         "worklog": worklog, "review": new_review, "number_check": new_check["summary"],
                         "score_before": _score(current_review, "Overall"),
                         "score_after": _score(new_review, "Overall"), "outcome": outcome}
                (run_dir / entry["file"]).write_text(new_tex, encoding="utf-8")
                versions.append(entry)
                worklogs.append({name: worklog, "outcome": outcome})
                if outcome.startswith("rejected"):
                    break
                tex, current_review, current_check = new_tex, new_review, new_check
        except LLMError as e:
            warnings.append(f"Review failed: {str(e)[:300]}")

    compilation = None
    if s.format:
        log.info("Step 7/7: format")
        compilation = _compile(run_dir, tex) if s.compile else None
        for i in range(1, s.format_rounds + 1):
            name = f"f{i}"
            comp_text = compilation_text(compilation) if compilation else "Not compiled (compile = false)."
            try:
                worklog, new_tex = complete_checked(
                    m["format"], prompts.render("format_system"),
                    prompts.render("format", compilation=comp_text, figures=fig_text, guidelines=mat.guidelines,
                                   experimental_log=mat.experimental_log, data_profile=profile_md,
                                   worklog=_json_text(worklogs) if worklogs else "None", citation_map=cite_text,
                                   paper=tex),
                    check_worklog_and_latex)
            except LLMError as e:
                warnings.append(f"Format {name} failed: {str(e)[:300]}")
                break
            new_comp = _compile(run_dir, new_tex) if s.compile else None
            if new_comp and new_comp["ok"] is False and (compilation or {}).get("ok"):
                outcome = "rejected_does_not_compile"
            else:
                outcome = "accepted"
            entry = {"version": name, "step": "format", "file": f"{VERSIONS_DIR}/paper_{name}.tex",
                     "worklog": worklog, "compilation": new_comp, "outcome": outcome}
            (run_dir / entry["file"]).write_text(new_tex, encoding="utf-8")
            versions.append(entry)
            worklogs.append({name: worklog, "outcome": outcome})
            if outcome.startswith("rejected"):
                break
            tex, compilation = new_tex, new_comp
            entry["number_check"] = check(tex)["summary"]

    (run_dir / PAPER_FILE).write_text(tex, encoding="utf-8")
    compilation = compile_tex(run_dir / PAPER_FILE) if s.compile else None  # paper.pdf of the final version
    final_check = check(tex)

    keys = {c["key"] for c in mat.citations}
    unknown = sorted(cited_keys(tex) - keys)
    if unknown:
        warnings.append(f"The paper cites keys that are not in literature/*.bib: {', '.join(unknown)}")
    missing_figs = [f["file"] for f in figs if f.get("ok") and Path(f["file"]).name not in included_figures(tex)]
    if missing_figs:
        warnings.append(f"Figures not used in the paper: {', '.join(missing_figs)}")
    if final_check["summary"]["not_found"]:
        warnings.append(f"{final_check['summary']['not_found']} of {final_check['summary']['checked']} numbers of "
                        "the paper were not found in the materials. Please check them (HTML view, chapter Number check).")
    if compilation and compilation.get("ok") is False:
        warnings.append(f"paper.tex does not compile: {compilation['summary']}")
    fallbacks = {id(x): x for x in m.values() if isinstance(x, FallbackLLM)}
    used = sum(x.used for x in fallbacks.values())
    if used:
        warnings.append(f"{used} call(s) went to the fallback model; details in the log.")

    final_review = next((v.get("review") for v in reversed(versions)
                         if v.get("review") and not str(v.get("outcome", "")).startswith("rejected")), None)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": {
            "tool": "empirical-grunge", "version": __version__,
            "models": {r: m[r].name for r in STEP_ROLES},
            "settings": {k: v for k, v in s.__dict__.items() if k != "research_question"},
        },
        "research_question": s.research_question or None,
        "data": {"files": mat.profile["files"], "tables": [{"id": t["id"], "file": t["file"], "sheet": t["sheet"],
                                                             "rows": t["rows"], "columns": t["columns_count"]}
                                                            for t in mat.profile["tables"]],
                 "notes": list(mat.notes)},
        "references": len(mat.citations),
        "outline": outline,
        "figures": figs,
        "versions": versions,
        "final": {"file": PAPER_FILE, "version": _final_version(versions),
                  "score": _score(final_review, "Overall") if final_review else None,
                  "decision": (final_review or {}).get("Decision"),
                  "compilation": compilation, "pdf": "paper.pdf" if (run_dir / "paper.pdf").is_file() else None,
                  "cited_keys": sorted(cited_keys(tex)), "unknown_keys": unknown},
        "number_check": final_check,
        "warnings": warnings,
    }


def _final_version(versions: list[dict]) -> str:
    kept = [v["version"] for v in versions if not str(v.get("outcome", "")).startswith("rejected")]
    return kept[-1] if kept else "v0"


def _compile(run_dir: Path, tex: str) -> dict:
    """Compiles a candidate as _candidate.tex in the run folder (figures/ and references.bib are there)."""
    path = run_dir / "_candidate.tex"
    path.write_text(tex, encoding="utf-8")
    result = compile_tex(path)
    for p in run_dir.glob("_candidate.*"):
        p.unlink(missing_ok=True)
    return result

