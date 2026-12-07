"""egr status: where a project stands and what to do next. Reads only files; asks no model."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .project import (IDEA_FILE, LOG_FILE, PROFILE_DIR, RUN_LOG, TEMPLATE_DIR, bib_files, data_files, is_placeholder,
                      latest_report, note_files)


def _mtime(path: Path) -> float | None:
    return path.stat().st_mtime if path.exists() else None


def _when(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else None


def project_status(project: Path, cfg) -> dict:
    data = data_files(project)
    inputs = data + note_files(project) + bib_files(project) + [project / IDEA_FILE, project / LOG_FILE]
    inputs += [p for p in (project / TEMPLATE_DIR).glob("*")] if (project / TEMPLATE_DIR).is_dir() else []
    inputs.append(project / "project.toml")
    newest = max((_mtime(p) or 0 for p in inputs if p.exists()), default=None)
    st = {
        "project": project.name,
        "setup": {
            "research_question": bool(cfg.study.research_question),
            "language": cfg.study.language,
            "idea_md": not is_placeholder(project / IDEA_FILE),
            "experimental_log_md": not is_placeholder(project / LOG_FILE),
            "own_template": sorted(p.name for p in (project / TEMPLATE_DIR).glob("*")) if (project / TEMPLATE_DIR).is_dir() else [],
        },
        "data_files": [p.name for p in data], "notes": [p.name for p in note_files(project)],
        "bib_files": [p.name for p in bib_files(project)], "newest_input": _when(newest),
    }
    prof = project / PROFILE_DIR / "profile.json"
    if prof.is_file():
        p = json.loads(prof.read_text(encoding="utf-8"))
        st["profile"] = {"when": _when(_mtime(prof)), "tables": len(p.get("tables", [])),
                         "unreadable": [f["file"] for f in p.get("files", []) if not f.get("readable")],
                         "older_than_data": bool(data and max(_mtime(x) or 0 for x in data) > (_mtime(prof) or 0))}
    else:
        st["profile"] = None
    r = latest_report(project)
    if r:
        rep = json.loads(r.read_text(encoding="utf-8"))
        log = json.loads((r.parent / RUN_LOG).read_text(encoding="utf-8")) if (r.parent / RUN_LOG).is_file() else {}
        nc = rep.get("number_check", {}).get("summary", {})
        fin = rep.get("final") or {}
        st["latest_run"] = {
            "name": r.parent.name, "when": _when(_mtime(r)),
            "figures": sum(1 for f in rep.get("figures", []) if f.get("ok")),
            "figures_failed": sum(1 for f in rep.get("figures", []) if not f.get("ok")),
            "score": fin.get("score"), "version": fin.get("version"),
            "compiles": (fin.get("compilation") or {}).get("ok"), "pdf": bool(fin.get("pdf")),
            "numbers_checked": nc.get("checked", 0), "numbers_not_found": nc.get("not_found", 0),
            "warnings": len(log.get("warnings") or rep.get("warnings") or []),
            "html": str(r.parent / "report.html"), "tex": str(r.parent / "paper.tex"),
            "older_than_inputs": bool(newest and newest > (_mtime(r) or 0)),
        }
    else:
        st["latest_run"] = None
    st["next_steps"] = next_steps(st)
    return st


def next_steps(st: dict) -> list[str]:
    s, p = st["setup"], st["project"]
    steps = []
    if not s["idea_md"]:
        steps.append(f"You: describe research question, design and method in {IDEA_FILE}")
    if not s["experimental_log_md"] and not st["data_files"]:
        steps.append(f"You: put the data files into data/ or the results into {LOG_FILE}")
        return steps
    if not s["experimental_log_md"]:
        steps.append(f"You (recommended): write the results of your analyses (tests, effect sizes) into {LOG_FILE}; "
                     "without them the paper can report only the descriptive statistics of the profile")
    if st["data_files"] and (st["profile"] is None or st["profile"]["older_than_data"]):
        steps.append(f"Run: uv run egr profile {p}   (no model; check the data profile)")
    if st["profile"] and st["profile"]["unreadable"]:
        steps.append("You: fix or remove the unreadable data files: " + ", ".join(st["profile"]["unreadable"]))
    if not s["idea_md"]:
        return steps
    run = st["latest_run"]
    if run is None or run["older_than_inputs"]:
        steps.append(f"Run: uv run egr build {p}")
        return steps
    if run["numbers_not_found"]:
        steps.append(f"You: check the {run['numbers_not_found']} numbers not found in the materials ({run['name']}, "
                     "HTML view, chapter Number check)")
    if run["figures_failed"]:
        steps.append(f"You: {run['figures_failed']} figures failed; see the run warnings")
    if run["compiles"] is False:
        steps.append(f"You: paper.tex of {run['name']} does not compile; see the HTML view (Run information)")
    if not steps:
        steps.append(f"Done: read {run['html']}; the paper is {run['tex']}")
    return steps


def format_status(st: dict) -> str:
    s = st["setup"]
    yes = lambda b: "yes" if b else "NO"  # noqa: E731
    lines = [f"Project {st['project']}",
             f"  Setup      idea.md {yes(s['idea_md'])}, experimental_log.md {yes(s['experimental_log_md'])}, "
             f"research question in project.toml {yes(s['research_question'])}, language {s['language']}"
             + (f", own template: {', '.join(s['own_template'])}" if s["own_template"] else ""),
             f"  Inputs     {len(st['data_files'])} data files, {len(st['notes'])} notes in data/, "
             f"{len(st['bib_files'])} BibTeX files in literature/"]
    pr = st["profile"]
    lines.append(f"  Profile    {pr['when']}: {pr['tables']} tables" + (" (older than the data)" if pr["older_than_data"] else "")
                 if pr else "  Profile    not computed yet")
    run = st["latest_run"]
    if run:
        lines.append(f"  Latest run {run['name']}: version {run['version']}, score {run['score']}, "
                     f"{run['figures']} figures ({run['figures_failed']} failed), "
                     f"{run['numbers_not_found']} of {run['numbers_checked']} numbers not found, "
                     f"compiles {run['compiles']}, {run['warnings']} warnings")
    else:
        lines.append("  Latest run none")
    lines.append("Next:")
    lines += [f"  - {x}" for x in st["next_steps"]]
    return "\n".join(lines)
