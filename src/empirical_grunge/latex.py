"""LaTeX: template, citation map from BibTeX, answers of the writing agents, compilation."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from importlib import resources
from pathlib import Path

import bibtexparser

from .llm import extract_block, parse_json, strip_thinking
from .project import TEMPLATE_DIR

BABEL = {"english": "english", "german": "ngerman", "deutsch": "ngerman", "french": "french",
         "spanish": "spanish", "dutch": "dutch", "italian": "italian", "portuguese": "portuguese"}
BIB_NAME = "references"


def babel_for(language: str) -> str:
    lang = language.strip().lower()
    for k, v in BABEL.items():
        if k in lang:
            return v
    return "english"


def _builtin(name: str) -> str:
    return (resources.files("empirical_grunge") / "data" / "template" / name).read_text(encoding="utf-8")


def load_template(project: Path | None, language: str, has_bib: bool) -> dict[str, str]:
    """template.tex, guidelines.md and style_guide.md: the project's own (template/) or the built-in ones.
    Returns the texts and where each came from."""
    out, origin = {}, {}
    for name in ("template.tex", "guidelines.md", "style_guide.md"):
        own = project / TEMPLATE_DIR / name if project else None
        if own and own.is_file():
            out[name], origin[name] = own.read_text(encoding="utf-8"), f"{TEMPLATE_DIR}/{name}"
        else:
            out[name], origin[name] = _builtin(name), "built-in"
    bib = (f"\\bibliographystyle{{plainnat}}\n\\bibliography{{{BIB_NAME}}}" if has_bib else "")
    out["template.tex"] = out["template.tex"].replace("__BABEL__", babel_for(language)).replace("__BIBLIOGRAPHY__", bib)
    out["origin"] = origin  # type: ignore[assignment]
    return out


# ---------------------------------------------------------------- citation map

def citation_map(bib_paths: list[Path]) -> tuple[list[dict], str]:
    """Entries of all .bib files (duplicates by key dropped) and the merged BibTeX text."""
    entries, seen = [], set()
    db_all = bibtexparser.bibdatabase.BibDatabase()
    for path in bib_paths:
        parser = bibtexparser.bparser.BibTexParser(common_strings=True)
        parser.ignore_nonstandard_types = False
        db = bibtexparser.loads(path.read_text(encoding="utf-8", errors="replace"), parser=parser)
        for e in db.entries:
            key = e.get("ID")
            if not key or key in seen:
                continue
            seen.add(key)
            db_all.entries.append(e)
            entries.append({"key": key, "title": _clean(e.get("title")), "authors": _clean(e.get("author")),
                            "year": _clean(e.get("year")), "abstract": _clean(e.get("abstract"))})
    writer = bibtexparser.bwriter.BibTexWriter()
    return entries, bibtexparser.dumps(db_all, writer) if entries else ""


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").replace("{", "").replace("}", "")).strip()


def citation_text(entries: list[dict]) -> str:
    """PaperOrchestra's format of the reference library."""
    if not entries:
        return "(empty: no references are available; do not cite)"
    out = []
    for e in entries:
        out.append(f"--- Key: {e['key']} ---\nTitle: {e['title']}\nAuthors: {e['authors']} ({e['year']})\n"
                   f"Abstract: {e['abstract'] or 'No abstract available.'}\n")
    return "\n".join(out)


# ---------------------------------------------------------------- answers

def check_latex(raw: str) -> str:
    """The LaTeX document of an answer; ValueError if it is missing or cut off."""
    tex = extract_block(raw, "latex") or extract_block(raw, "tex")
    if tex is None:
        body = strip_thinking(raw).strip()
        tex = body if body.lstrip().startswith(("\\documentclass", "%")) else None
    if not tex:
        raise ValueError("no ```latex block in the answer")
    if "\\begin{document}" not in tex:
        raise ValueError("the LaTeX code has no \\begin{document}")
    if "\\end{document}" not in tex:
        raise ValueError("the LaTeX code ends before \\end{document} (answer cut off? raise [llm] max_tokens)")
    return tex.strip() + "\n"


def check_worklog_and_latex(raw: str) -> tuple[dict, str]:
    """PaperOrchestra's two blocks: the JSON worklog, then the full LaTeX."""
    tex = check_latex(raw)
    try:
        worklog = parse_json(raw.split("```latex", 1)[0]) if "```latex" in raw else {}
    except (ValueError, json.JSONDecodeError):
        worklog = {}
    return worklog, tex


def cited_keys(tex: str) -> set[str]:
    keys = set()
    for m in re.finditer(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}", tex):
        keys |= {k.strip() for k in m.group(1).split(",") if k.strip()}
    return keys


def included_figures(tex: str) -> set[str]:
    return {Path(m.group(1)).name for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", tex)}


# ---------------------------------------------------------------- compilation

def compiler() -> str | None:
    for tool in ("latexmk", "pdflatex", "lualatex"):
        if shutil.which(tool):
            return tool
    return None


def compile_tex(tex_file: Path, timeout: int = 240) -> dict:
    """Compiles tex_file in its folder. Returns ok, pages, errors (LaTeX '!' lines) and warnings."""
    tool = compiler()
    if not tool:
        return {"compiler": None, "ok": None, "pages": None, "errors": [], "warnings": [],
                "summary": "No LaTeX compiler installed (latexmk, pdflatex or lualatex); not compiled."}
    folder, stem = tex_file.parent, tex_file.stem
    if tool == "latexmk":
        cmd = [["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-f", tex_file.name]]
    else:
        cmd = [[tool, "-interaction=nonstopmode", tex_file.name]]
        if (folder / f"{BIB_NAME}.bib").is_file() and shutil.which("bibtex"):
            cmd += [["bibtex", stem]]
        cmd += [[tool, "-interaction=nonstopmode", tex_file.name]] * 2
    timed_out = False
    for c in cmd:
        try:
            subprocess.run(c, cwd=folder, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            timed_out = True
            break
    log_file = folder / f"{stem}.log"
    log = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
    errors = _log_errors(log)
    warnings = [ln.strip() for ln in log.splitlines()
                if re.match(r"(LaTeX|Package \w+|Overfull|Underfull) ?\\?\w* ?Warning|Overfull \\hbox", ln.strip())]
    pdf = folder / f"{stem}.pdf"
    pages = _pages(pdf) if pdf.is_file() else None
    ok = pdf.is_file() and not errors and not timed_out
    summary = (f"Compiled with {tool}: " + ("ok" if ok else "FAILED") + (f", {pages} pages" if pages else "")
               + (f", {len(errors)} errors" if errors else "") + (f", {len(warnings)} warnings" if warnings else "")
               + (", timed out" if timed_out else ""))
    return {"compiler": tool, "ok": ok, "pages": pages, "errors": errors[:30], "warnings": warnings[:40],
            "summary": summary}


def _log_errors(log: str) -> list[str]:
    lines = log.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.startswith("!"):
            out.append(" ".join(x.strip() for x in lines[i:i + 3]))
    return out


def _pages(pdf: Path) -> int | None:
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf)).pages)
    except Exception:
        return None


def compilation_text(result: dict) -> str:
    out = [result["summary"]]
    if result["errors"]:
        out.append("Errors:\n" + "\n".join(f"- {e}" for e in result["errors"]))
    if result["warnings"]:
        out.append("Warnings:\n" + "\n".join(f"- {w}" for w in result["warnings"]))
    return "\n".join(out)
