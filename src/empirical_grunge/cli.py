"""Command line: empirical-grunge (short: egr)

init | new | list | status | models | available | ping | profile | build | show | validate | schema
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from .config import CONFIG_FILENAME, ROLES, Config, ConfigError, example_files, load_config
from .latex import BIB_NAME, citation_map, load_template
from .llm import LLMError, build_llm, build_models, cache_dir
from .pipeline import Materials, Settings, run
from .profile import build_profile, profile_markdown
from .project import (DATA_DIR, DATA_SUFFIXES, NOTE_SUFFIXES, IDEA_FILE, LOG_FILE, PROFILE_DIR, REPORT_FILE, RUN_LOG, RUNS_DIR, ProjectError,
                      bib_files, data_files, init_project, is_placeholder, latest_report, list_projects, new_run_dir,
                      note_files, require_project, resolve_project)
from .report import write_report
from .schema import SCHEMA, validate

# 8 x 8 white PNG for egr ping --images
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP8//8/A27AhEduBEsAAQ0AGGKLjQAAAABJRU5ErkJggg==")


def _project_path(args, cfg: Config | None = None) -> Path:
    cfg = cfg or load_config(args.config, dotenv=False)
    return resolve_project(args.project, cfg.run.projects_dir)


def _load(args, project: Path | None = None) -> Config:
    return load_config(args.config, getattr(args, "model", None) or [], project=project)


def _load_for_project(args) -> tuple[Config, Path | None]:
    if not getattr(args, "project", None):
        return _load(args), None
    project = require_project(_project_path(args))
    return _load(args, project), project


def apply_cli_overrides(cfg: Config, args) -> None:
    """The command line wins over all configuration files."""
    if getattr(args, "research_question", None) is not None:
        cfg.study.research_question = args.research_question
    if getattr(args, "language", None):
        cfg.study.language = args.language
    if getattr(args, "workers", None) is not None:
        cfg.run.workers = args.workers
    if getattr(args, "no_cache", False):
        cfg.run.cache = False
    if getattr(args, "no_plots", False):
        cfg.plots.enabled = False
    if getattr(args, "no_review", False):
        cfg.review.enabled = False
    if getattr(args, "no_format", False):
        cfg.format.enabled = False
    if getattr(args, "rounds", None) is not None:
        cfg.review.rounds = args.rounds


# ---------------------------------------------------------------- commands

def cmd_init(args) -> int:
    written = []
    for name, content in example_files().items():
        target = Path(name)
        if target.exists() and not args.force:
            print(f"{name} already exists (--force overwrites it)", file=sys.stderr)
            continue
        target.write_text(content, encoding="utf-8")
        written.append(name)
    for name in written:
        print(f"written: {name}")
    if ".env.example" in written:
        print("Add your keys:  cp .env.example .env")
    return 0


def cmd_new(args) -> int:
    project = init_project(_project_path(args))
    print(f"Project created: {project}")
    print(f"  1. Describe research question, design and method in {project / IDEA_FILE}")
    print(f"  2. Write your results (tests, effect sizes, tables) into {project / LOG_FILE}")
    print(f"  3. Put the data files (csv, tsv, xlsx, json) into {project / DATA_DIR}/, BibTeX into literature/")
    print(f"  4. egr profile {args.project}, then egr build {args.project}")
    return 0


def cmd_list(args) -> int:
    cfg = load_config(args.config, dotenv=False)
    projects = list_projects(cfg.run.projects_dir)
    if not projects:
        print(f"No projects in {cfg.run.projects_dir}/. Create one with: egr new <name>")
        return 0
    print(f"{'Project':<28} {'Data':>4} {'Runs':>5}  latest run")
    for p in projects:
        latest = f"{p['latest']} ({p['summary']})" if p["latest"] else "-"
        print(f"{p['name']:<28} {p['data']:>4} {p['runs']:>5}  {latest}")
    return 0


def cmd_status(args) -> int:
    from .status import format_status, project_status

    project = require_project(_project_path(args))
    cfg = _load(args, project)
    st = project_status(project, cfg)
    print(json.dumps(st, ensure_ascii=False, indent=2) if args.json else format_status(st))
    return 0


def cmd_models(args) -> int:
    cfg, _ = _load_for_project(args)
    print(f"Configuration: {', '.join(cfg.sources) or 'no file, built-in defaults'}")
    for role, desc in ROLES.items():
        if role == "default" and "default" not in cfg.models:
            continue
        ref = cfg.model_ref(role)
        if ref is None:
            print(f"  {role:<12} {'-':<40} {'':<26} no fallback model")
            continue
        spec = cfg.provider(ref.partition(":")[0])
        origin = cfg.model_origin.get(role, "default")
        key = "key ok" if spec.has_credentials() else f"key missing ({spec.api_key_env})"
        print(f"  {role:<12} {ref:<40} {origin:<26} {key}")
        print(f"  {'':<12} {desc}")
    return 0


def cmd_available(args) -> int:
    """Lists the models a provider offers (GET <base_url>/models), e.g. to find the model id."""
    import httpx

    cfg, _ = _load_for_project(args)
    try:
        spec = cfg.provider(args.provider)
        url = spec.url.rstrip("/") + "/models"
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if spec.type == "anthropic":
        headers = {"x-api-key": spec.api_key or "", "anthropic-version": "2023-06-01"}
    else:
        headers = {"Authorization": f"Bearer {spec.api_key}"} if spec.api_key else {}
    if spec.api_key_env and not spec.api_key:
        print(f"error: {spec.api_key_env} is not set (check .env)", file=sys.stderr)
        return 2
    try:
        r = httpx.get(url, headers=headers, timeout=args.timeout)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        print(f"error: {url}: {e}", file=sys.stderr)
        return 1
    items = data.get("data", []) if isinstance(data, dict) else data
    print(f"{len(items)} models at {url}; use as {args.provider}:<id> in [models]")
    for m in sorted(items, key=lambda x: str(x.get("id", ""))):
        name = m.get("name") or m.get("display_name") or ""
        print(f"  {m.get('id')}" + (f"   ({name})" if name and name != m.get("id") else ""))
    return 0


def cmd_ping(args) -> int:
    cfg, _ = _load_for_project(args)
    cfg.llm.timeout = args.timeout
    failed = 0
    seen = set()
    image_roles = {"plot_critic", "caption"} if cfg.plots.critic_image else set()
    for role in ROLES:
        if role == "default":
            continue
        ref = cfg.model_ref(role)
        if ref is None or (ref, args.images and role in image_roles) in seen:
            continue
        with_image = args.images and role in image_roles
        seen.add((ref, with_image))
        provider, _, model = ref.partition(":")
        try:
            spec = cfg.provider(provider)
            client = build_llm(spec, model, cfg.llm)
            client.retries = 0
            client.max_tokens = 256  # reasoning models also count their thinking
            print(f"testing {ref}" + (" with an image" if with_image else "") + f"  ({spec.url}) …", flush=True)
            t0 = time.monotonic()
            if with_image:
                answer = client.complete("Answer with one word.", "What colour is this image?", [TINY_PNG])
            else:
                answer = client.complete("Answer with one word.", "Say OK.")
            print(f"ok      {ref}: {answer.strip()[:40]!r} in {time.monotonic() - t0:.1f} s", flush=True)
        except (LLMError, ConfigError) as e:
            failed += 1
            print(f"error   {ref}: {e}", flush=True)
            if with_image and "HTTP 4" in str(e):
                print("        this model may not accept images: set [plots] critic_image = false or give "
                      "plot_critic and caption a vision model", flush=True)
    return 1 if failed else 0


def _profile(cfg: Config, project: Path, data_dir: Path) -> tuple[dict, list]:
    entries = sorted(p for p in data_dir.iterdir() if p.is_file() and not p.name.startswith(("~$", "."))) \
        if data_dir.is_dir() else []
    files = [p for p in entries if p.suffix.lower() in DATA_SUFFIXES]
    notes = [p for p in entries if p.suffix.lower() in NOTE_SUFFIXES]
    return build_profile(project, files, notes, cfg.data.max_levels, cfg.data.sheets)


def write_project_profile(cfg: Config, project: Path) -> tuple[dict, list]:
    profile, tables = _profile(cfg, project, project / DATA_DIR)
    folder = project / PROFILE_DIR
    folder.mkdir(exist_ok=True)
    (folder / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "profile.md").write_text(profile_markdown(profile, tables, cfg.data.max_rows_inline) + "\n",
                                       encoding="utf-8")
    return profile, tables


def cmd_profile(args) -> int:
    project = require_project(_project_path(args))
    cfg = _load(args, project)
    if not data_files(project):
        print(f"No data files in {project / DATA_DIR}/ (csv, tsv, xlsx, json).", file=sys.stderr)
        return 2
    profile, tables = write_project_profile(cfg, project)
    for f in profile["files"]:
        print(f"{f['id']}  {f['file']}: " + (", ".join(f"{t.id} {len(t.df)} rows x {t.df.shape[1]} columns"
                                                    for t in tables if t.file == f["file"])
                                          if f["readable"] else f"UNREADABLE ({f['error']})"))
    print(f"Profile: {project / PROFILE_DIR / 'profile.md'} (what the models will see)")
    return 1 if profile["warnings"] else 0


def cmd_build(args) -> int:
    project = require_project(_project_path(args))
    cfg = _load(args, project)
    apply_cli_overrides(cfg, args)
    if is_placeholder(project / IDEA_FILE):
        print(f"{project / IDEA_FILE} is missing or still the template. Describe research question, design and "
              "method there.", file=sys.stderr)
        return 2
    if not data_files(project) and is_placeholder(project / LOG_FILE):
        print(f"Neither data files in {project / DATA_DIR}/ nor results in {project / LOG_FILE}.", file=sys.stderr)
        return 2
    models = build_models(cfg)
    started = datetime.now().astimezone()
    t0 = time.monotonic()

    run_dir = new_run_dir(project, args.run)
    # a run folder is complete on its own: copies of data, notes, materials and references
    (run_dir / DATA_DIR).mkdir(exist_ok=True)
    for f in data_files(project) + note_files(project):
        shutil.copy2(f, run_dir / DATA_DIR / f.name)
    idea = "" if is_placeholder(project / IDEA_FILE) else (project / IDEA_FILE).read_text(encoding="utf-8")
    exp_log = "" if is_placeholder(project / LOG_FILE) else (project / LOG_FILE).read_text(encoding="utf-8")
    for name, text in ((IDEA_FILE, idea), (LOG_FILE, exp_log)):
        if text:
            (run_dir / name).write_text(text, encoding="utf-8")
    profile, tables = _profile(cfg, project, run_dir / DATA_DIR)
    (run_dir / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    citations, bib_text = citation_map(bib_files(project))
    if bib_text:
        (run_dir / f"{BIB_NAME}.bib").write_text(bib_text, encoding="utf-8")
    tpl = load_template(project, cfg.study.language, bool(citations))
    (run_dir / "template.tex").write_text(tpl["template.tex"], encoding="utf-8")
    notes = {n.name: n.read_text(encoding="utf-8", errors="replace") for n in note_files(project)}
    mat = Materials(idea=idea, experimental_log=exp_log or "(no experimental_log.md: only the data profile)",
                    notes=notes, profile=profile, tables=tables, template=tpl["template.tex"],
                    guidelines=tpl["guidelines.md"], style_guide=tpl["style_guide.md"], citations=citations)
    print(f"Run {run_dir.name}: {len(tables)} tables from {len(profile['files'])} data files, "
          f"{len(citations)} references; template: {tpl['origin']['template.tex']}")

    result = run(models, mat, run_dir, Settings.from_config(cfg))
    result["project"] = {"name": project.name, "description": cfg.project.description, "run": run_dir.name}
    result["generator"]["config_files"] = cfg.sources
    result["generator"]["template"] = tpl["origin"]
    errors = validate(result)
    out = run_dir / REPORT_FILE
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    log = {
        "project": project.name, "run": run_dir.name, "started": started.isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - t0, 1), "config_files": cfg.sources,
        "models": result["generator"]["models"], "settings": result["generator"]["settings"],
        "data_files": [f["file"] for f in profile["files"]], "references": len(citations),
        "final": {k: v for k, v in result["final"].items() if k != "compilation"},
        "cache": str(cache_dir(cfg)) if cfg.run.cache else None,
        "warnings": result["warnings"], "schema_errors": errors,
    }
    (run_dir / RUN_LOG).write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    fin = result["final"]
    nc = result["number_check"]["summary"]
    print(f"Paper written: {run_dir / fin['file']} (version {fin['version']}, score {fin['score']}, "
          f"{nc['not_found']} of {nc['checked']} numbers not found, {log['duration_s']} s)")
    if fin.get("pdf"):
        print(f"PDF: {run_dir / fin['pdf']}")
    try:
        html = write_report(out)
        print(f"View: {html}  (open with: egr show {args.project} --open)")
    except Exception as e:  # the view must not break the run
        print(f"Note: HTML view not written: {e}", file=sys.stderr)
    for w in result["warnings"]:
        print(f"Note: {w}", file=sys.stderr)
    if errors:
        print("Schema errors:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    return 0


def cmd_show(args) -> int:
    project = require_project(_project_path(args))
    if args.run:
        report = project / RUNS_DIR / args.run / REPORT_FILE
        if not report.is_file():
            raise ProjectError(f"No result in {report.parent}")
    else:
        report = latest_report(project)
        if report is None:
            raise ProjectError(f"{project.name} has no run yet. Start one with: egr build {args.project}")
    html = write_report(report)
    print(f"View: {html}")
    if args.open:
        import webbrowser

        webbrowser.open(html.resolve().as_uri())
    return 0


def cmd_validate(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    errors = validate(data)
    if errors:
        print("\n".join(errors))
        return 1
    print("valid")
    return 0


def cmd_schema(args) -> int:
    text = json.dumps(SCHEMA, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


# ---------------------------------------------------------------- parser

def _add_config_args(p: argparse.ArgumentParser, models: bool = True) -> None:
    p.add_argument("-c", "--config", help=f"global TOML file (default: ./{CONFIG_FILENAME})")
    if models:
        p.add_argument("-m", "--model", action="append", metavar="ROLE=PROVIDER:MODEL",
                       help=f"override the model of a role; roles: {', '.join(ROLES)}")


PROJECT_HELP = "project name (in projects/) or path to the project folder"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="empirical-grunge",
                                description="Interpretation of empirical data with LLM agents (after PaperOrchestra): "
                                            "outline, figures, paper, review, number check.")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    i = sub.add_parser("init", help=f"create {CONFIG_FILENAME} and .env.example")
    i.add_argument("--force", action="store_true")
    i.set_defaults(func=cmd_init)

    n = sub.add_parser("new", help="create a project folder")
    _add_config_args(n, models=False)
    n.add_argument("project", help=PROJECT_HELP)
    n.set_defaults(func=cmd_new)

    ls = sub.add_parser("list", help="projects with data files, runs and latest result")
    _add_config_args(ls, models=False)
    ls.set_defaults(func=cmd_list)

    st = sub.add_parser("status", help="where a project stands and what to do next (reads files only)")
    _add_config_args(st, models=False)
    st.add_argument("project", help=PROJECT_HELP)
    st.add_argument("--json", action="store_true", help="machine-readable output")
    st.set_defaults(func=cmd_status)

    m = sub.add_parser("models", help="show which role uses which model")
    _add_config_args(m)
    m.add_argument("project", nargs="?", help=PROJECT_HELP + " (uses its project.toml)")
    m.set_defaults(func=cmd_models)

    pa = sub.add_parser("available", help="list the models a provider offers (to find the model id)")
    _add_config_args(pa)
    pa.add_argument("provider", help="name of the provider, e.g. ide3")
    pa.add_argument("--timeout", type=float, default=30)
    pa.set_defaults(func=cmd_available, project=None)

    pg = sub.add_parser("ping", help="send a tiny request to every configured model")
    _add_config_args(pg)
    pg.add_argument("project", nargs="?", help=PROJECT_HELP)
    pg.add_argument("--timeout", type=float, default=60, help="seconds per model (default 60)")
    pg.add_argument("--images", action="store_true", help="send the critic and caption models an image as well")
    pg.set_defaults(func=cmd_ping)

    pr = sub.add_parser("profile", help="read data/ and write the data profile (no model)")
    _add_config_args(pr, models=False)
    pr.add_argument("project", help=PROJECT_HELP)
    pr.set_defaults(func=cmd_profile)

    b = sub.add_parser("build", help="start a new run: outline, figures, paper, review, format")
    _add_config_args(b)
    b.add_argument("project", help=PROJECT_HELP)
    b.add_argument("--run", help="name of the run folder instead of date_time (an existing run is overwritten)")
    b.add_argument("-q", "--research-question")
    b.add_argument("--language", help="language of the paper")
    b.add_argument("--workers", type=int)
    b.add_argument("--no-cache", action="store_true")
    b.add_argument("--no-plots", action="store_true", help="no figures")
    b.add_argument("--no-review", action="store_true", help="no review and no refinement")
    b.add_argument("--no-format", action="store_true", help="no format agent")
    b.add_argument("--rounds", type=int, help="refinement rounds (default [review] rounds)")
    b.set_defaults(func=cmd_build)

    sh = sub.add_parser("show", help="write the HTML view of a run again (no model)")
    _add_config_args(sh, models=False)
    sh.add_argument("project", help=PROJECT_HELP)
    sh.add_argument("--run", help="run folder (default: latest run with a result)")
    sh.add_argument("--open", action="store_true", help="open in the browser")
    sh.set_defaults(func=cmd_show)

    v = sub.add_parser("validate", help="validate a report.json against the schema")
    v.add_argument("file")
    v.set_defaults(func=cmd_validate)

    s = sub.add_parser("schema", help="print the JSON schema")
    s.add_argument("-o", "--output")
    s.set_defaults(func=cmd_schema)
    return p


def _go_to_base_dir(args) -> None:
    """Started inside a project or run folder? Then work from the nearest parent folder with
    empirical-grunge.toml, so that configuration, .env and projects/ are found."""
    if getattr(args, "config", None) or getattr(args, "func", None) is cmd_init:
        return
    cwd = Path.cwd()
    if (cwd / CONFIG_FILENAME).is_file():
        return
    for parent in cwd.parents:
        if (parent / CONFIG_FILENAME).is_file():
            os.chdir(parent)
            print(f"Working in {parent} (found {CONFIG_FILENAME} there)", file=sys.stderr)
            return


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("empirical_grunge").setLevel(logging.INFO)  # progress of a build
    logging.getLogger("matplotlib").setLevel(logging.WARNING)
    _go_to_base_dir(args)
    try:
        return args.func(args)
    except (ConfigError, LLMError, ProjectError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
