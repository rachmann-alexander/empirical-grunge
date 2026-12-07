"""Project folders: every study has its own, separate data.

On top only what you edit or act on; everything the program derives is below.

    projects/<name>/
      project.toml            you: settings for this project only
      idea.md                 you: research question, design, hypotheses, method (PaperOrchestra's idea.md)
      experimental_log.md     you: results you computed, tables, observations (the ground truth for numbers)
      data/                   you: the data files (csv, tsv, xlsx, json) and further notes (.md, .txt)
      literature/             you (optional): BibTeX files; their entries are the citable references
      template/               you (optional): template.tex, guidelines.md, style_guide.md
      profile/                program: data profile of data/ (egr profile), profile.json and profile.md
      runs/<date_time>/       program: one folder per build, unchanged afterwards
      .cache/                 program: LLM answers and data_ids.json (fixed numbers D01 ... of the data files)
"""

from __future__ import annotations

import json
from datetime import datetime
from importlib import resources
from pathlib import Path

PROJECT_FILE = "project.toml"
IDEA_FILE = "idea.md"
LOG_FILE = "experimental_log.md"
DATA_DIR = "data"
LIT_DIR = "literature"
TEMPLATE_DIR = "template"
PROFILE_DIR = "profile"
RUNS_DIR = "runs"
CACHE_DIR = ".cache"
REPORT_FILE = "report.json"
RUN_LOG = "run.json"

DATA_SUFFIXES = {".csv", ".tsv", ".xlsx", ".xlsm", ".json", ".jsonl"}
NOTE_SUFFIXES = {".md", ".txt"}


class ProjectError(ValueError):
    pass


def resolve_project(arg: str, projects_dir: str | Path) -> Path:
    """'demo' -> projects/demo; a path with / or an existing folder is used as it is."""
    path = Path(arg)
    if path.is_dir() or len(path.parts) > 1:
        return path
    return Path(projects_dir) / arg


def require_project(path: Path) -> Path:
    if not (path / PROJECT_FILE).is_file():
        hint = f"egr new {path.name}" if len(path.parts) <= 2 else f"egr new {path}"
        raise ProjectError(f"No project in {path} ({PROJECT_FILE} is missing). Create one with: {hint}")
    return path


def init_project(path: Path) -> Path:
    if (path / PROJECT_FILE).exists():
        raise ProjectError(f"Project already exists: {path}")
    for folder in (DATA_DIR, LIT_DIR, RUNS_DIR):
        (path / folder).mkdir(parents=True, exist_ok=True)
    pkg = resources.files("empirical_grunge") / "data"
    (path / PROJECT_FILE).write_text((pkg / "project.example.toml").read_text(encoding="utf-8"), encoding="utf-8")
    for name, template in ((IDEA_FILE, "idea.example.md"), (LOG_FILE, "experimental_log.example.md")):
        if not (path / name).exists():
            (path / name).write_text((pkg / template).read_text(encoding="utf-8"), encoding="utf-8")
    return path


def data_files(project: Path) -> list[Path]:
    folder = project / DATA_DIR
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in DATA_SUFFIXES
                  and not p.name.startswith(("~$", ".")))


def note_files(project: Path) -> list[Path]:
    """Further text material in data/ (codebooks, questionnaires, notes)."""
    folder = project / DATA_DIR
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in NOTE_SUFFIXES
                  and not p.name.startswith("."))


def bib_files(project: Path) -> list[Path]:
    folder = project / LIT_DIR
    return sorted(folder.glob("*.bib")) if folder.is_dir() else []


def is_placeholder(path: Path) -> bool:
    """idea.md and experimental_log.md start as templates; a template still holds its marker line."""
    if not path.is_file():
        return True
    text = path.read_text(encoding="utf-8")
    return "<!-- egr:template -->" in text or not text.strip()


def new_run_dir(project: Path, name: str | None = None, now: datetime | None = None) -> Path:
    runs = project / RUNS_DIR
    runs.mkdir(parents=True, exist_ok=True)
    if name:
        run = runs / name
        run.mkdir(exist_ok=True)  # named run: gets overwritten
        return run
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
    run, n = runs / stamp, 2
    while run.exists():
        run, n = runs / f"{stamp}_{n}", n + 1
    run.mkdir()
    return run


def runs_of(project: Path) -> list[Path]:
    folder = project / RUNS_DIR
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if p.is_dir()), key=lambda p: (p / RUN_LOG).stat().st_mtime
                  if (p / RUN_LOG).exists() else p.stat().st_mtime)


def latest_report(project: Path) -> Path | None:
    for run in reversed(runs_of(project)):
        if (run / REPORT_FILE).is_file():
            return run / REPORT_FILE
    return None


def list_projects(projects_dir: str | Path) -> list[dict]:
    root = Path(projects_dir)
    if not root.is_dir():
        return []
    out = []
    for p in sorted(root.iterdir()):
        if not (p / PROJECT_FILE).is_file():
            continue
        latest = latest_report(p)
        summary = None
        if latest:
            try:
                data = json.loads(latest.read_text(encoding="utf-8"))
                summary = (f"{len(data.get('figures', []))} figures, score "
                           f"{(data.get('final') or {}).get('score', '-')}")
            except (OSError, ValueError, KeyError):
                summary = "unreadable"
        out.append({"name": p.name, "path": p, "data": len(data_files(p)), "runs": len(runs_of(p)),
                    "latest": latest.parent.name if latest else None, "summary": summary})
    return out
