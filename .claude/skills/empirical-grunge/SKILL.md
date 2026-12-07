---
name: empirical-grunge
description: Turn the material of an empirical study (idea.md, experimental_log.md, data files) into a paper draft with empirical-grunge (egr) - data profile, PaperOrchestra agents for outline, figures, writing, review and format, and a check of every number against the materials. Use when the user wants to set up, profile, build, check or improve a study project in empirical-grunge, or asks where a study project stands.
---

# empirical-grunge

empirical-grunge (`egr`) is a command-line tool in this repository. A study is a **project** in `projects/<name>/`.
The tool profiles the data, lets LLM agents (after PaperOrchestra) write a LaTeX paper with figures, reviews and
revises it, and checks every number of the paper against the materials.

The researcher owns the content: research question, design, analyses and their results. Never invent results for
`experimental_log.md`; you may help to structure what the researcher computed.

## First step, every time

Work from the repository root (the folder with `empirical-grunge.toml` and `pyproject.toml`), then:

```bash
uv run egr list                       # projects
uv run egr status <project>           # where it stands and the next step; reads files only
```

`egr status` ends with a list "Next:". Follow it.

## The workflow

| Step | Who | Command or file |
|---|---|---|
| 1 Create project | you | `uv run egr new <project>` |
| 2 Describe the study | researcher, you help | `projects/<project>/idea.md` (delete the template marker line) |
| 3 Results of the analyses | researcher | `projects/<project>/experimental_log.md` (exact numbers) |
| 4 Data and references | researcher | `data/` (csv, tsv, xlsx, json; codebook.md), `literature/*.bib` |
| 5 Check the data profile | you | `uv run egr profile <project>` -> `profile/profile.md` |
| 6 Check the models | you | `uv run egr ping <project> --images` |
| 7 Build | you | `uv run egr build <project>` -> `runs/<date_time>/` |
| 8 Check | researcher, you help | `report.html`: numbers not found, figures, review; `paper.tex` |

A build takes minutes to an hour (many LLM calls, whole papers per answer). Run it in the foreground with a long
timeout or tell the user to start it in their terminal; never start two builds of the same project at once.

## Rules

- **Never read, print or edit `.env`.**
- **Never use `--no-cache` unless the user asks.**
- `runs/<run>/` is frozen; change inputs in the project folder and build again.
- Do not edit or delete `.cache/` (LLM answers, `data_ids.json`).
- The plotting code is generated and runs locally; if the user worries, show `runs/<run>/figures/*.py` or use `--no-plots`.

## Reading the results

- `runs/<run>/report.html`: data profile, outline, figures with critic rounds, paper source with the numbers not
  found marked, review scores per version, number check, run information.
- `runs/<run>/paper.tex` (and `paper.pdf` if a TeX distribution is installed); all versions in `versions/`.
- Numbers not found are not necessarily wrong, but each needs a check against the researcher's analyses.

## More

`README.md` (all commands, configuration, prompt changes) and `docs/workflow.dot`.
