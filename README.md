# empirical-grunge

empirical-grunge turns the material of an empirical study into a paper draft: your description of the study
(`idea.md`), your results (`experimental_log.md`) and your data files. LLM agents plan the paper, draw the
figures from the data, write the paper in LaTeX, review it and revise it. The agents and their prompts come from
[PaperOrchestra](https://github.com/google-research/paper-orchestra) (Song et al. 2026); the architecture comes
from synthesis-grunge: projects, frozen runs, a cache, two-level configuration, roles and models, HTML view.

Like synthesis-grunge checks every quote against the PDF, empirical-grunge checks **every number of the paper**
against the materials: your log, your idea, the data profile and the data cells.

## Workflow

![Workflow](docs/workflow.svg)

| Command | 1 Profile | 2 Outline | 3 Figures | 4 Writing | 5 Number check | 6 Review | 7 Format | Output |
|---|---|---|---|---|---|---|---|---|
| `egr status` | where a project stands and what to do next; reads files only ||||||||
| `egr ping` | tests every model with a short question (`--images`: with an image); changes nothing ||||||||
| `egr profile` | yes | – | – | – | – | – | – | `profile/profile.md`, `profile.json` |
| `egr build` | yes | yes | yes (`--no-plots`: no) | yes | yes | yes (`--no-review`: no) | yes (`--no-format`: no) | new run folder `runs/<run>/` |
| `egr show` | – | – | – | – | – | – | – | `report.html` of a run again, without any LLM |

Every LLM answer is cached in `.cache/`: a second run asks the models only what changed. Each data file keeps its
number (D01, D02 …) for good (`.cache/data_ids.json`). Do not edit or delete that file.

A build runs these stages:

1. **Data profile (program).** pandas reads every data file in `data/` (CSV with any delimiter, TSV, Excel with all
   sheets, JSON, JSON Lines). Per table the program computes size, column types, missing values, M, SD, quartiles,
   frequencies of categorical columns and group statistics (every numeric column by every categorical column with
   2 to 10 levels). Small tables (≤ 60 rows) go to the models in full. `.md` and `.txt` files in `data/` (codebook,
   questionnaire) go to the models as further material. `egr profile` writes this profile without any model:
   `profile/profile.md` is what the models will see.
2. **Outline** (role `outline`). PaperOrchestra's outline agent reads idea, log, profile, template, guidelines and
   the references and writes a plotting plan and a section plan (`outline.json`).
3. **Figures** (roles `plot_plan`, `plot_style`, `plot_code`, `plot_critic`, `caption`). Per planned figure:
   the planner describes the plot, the stylist adds the style guide, the visualizer writes matplotlib code, the
   program runs it, the critic looks at the image and asks for changes (up to `critic_rounds`), then a caption.
   The code loads the data files itself (`figures/<figure>.py`), so the figure shows the real data.
4. **Section writing** (role `write`). PaperOrchestra's section writing agent fills the empty sections of the
   LaTeX template from outline, materials, figures and references (`versions/paper_v0.tex`).
5. **Number check (program).** Every number of the paper is looked up in `experimental_log.md`, `idea.md` (with the
   notes of `data/`), the data profile and the numeric data cells. A number with d decimals counts as found if some
   value rounds to it (0.4567 supports 0.46); percentages also match shares (45 % matches 0.45); German decimal
   commas are read when the language is German. Integers below 10, years and numbers after "Table", "Figure",
   "Section" … are skipped. A number not found is not necessarily wrong (a difference, a test computed in the text),
   but it needs your check.
6. **Review and refinement** (roles `review`, `revise`). AgentReview scores the paper (Overall 1–10, Soundness,
   Presentation …) and lists weaknesses and questions. The content refinement agent revises the paper with the
   review **and the numbers not found**. The new version is reviewed again; PaperOrchestra's rule decides: a
   higher Overall score keeps it, a lower one rejects it and stops, an equal one keeps it unless the sub-scores
   lose more than they gain. `rounds` times at most.
7. **Format** (role `format`). The program compiles the paper (latexmk, pdflatex or lualatex, if installed); the
   format agent gets errors, warnings and page count and fixes them. A version that no longer compiles is rejected.

The run folder holds `paper.tex` (final version), `paper.pdf` (if compiled), `figures/`, `references.bib`,
`versions/` (every version), `report.json`, `report.html` and `run.json`.

## Installation

```bash
git clone <repo> empirical-grunge && cd empirical-grunge
uv sync --extra dev                  # creates .venv with all dependencies
cp .env.example .env                 # then put your API keys into .env (never into the TOML files)
uv run egr init                      # writes empirical-grunge.toml if it is missing
uv run egr ping --images             # do all models answer? does the critic accept images?
```

Every command runs as `uv run egr …` (`egr` is the short form of `empirical-grunge`). Git ignores `.env`,
`empirical-grunge.toml` (your local configuration) and `projects/` (your data). For `paper.pdf` install a TeX
distribution with `latexmk`; without one the run still writes `paper.tex`.

## Quick start

```bash
uv run egr new my-study            # creates projects/my-study/ with templates of idea.md and experimental_log.md
# fill in idea.md and experimental_log.md (delete the marker line at the top of each)
# put the data files into projects/my-study/data/, BibTeX files into projects/my-study/literature/
uv run egr status my-study         # where does it stand, what next?
uv run egr profile my-study        # data profile, no model: check profile/profile.md
uv run egr build my-study          # new run in projects/my-study/runs/<date_time>/
uv run egr show my-study --open    # HTML view of the latest run
```

## Example project

`examples/temperatur-anwesenheit/` is a technical test project in German with random data: 121 lecture days with
daily maximum temperature and number of students entering the faculty, the analyses in `experimental_log.md`, three
invented interviews and a codebook in `data/`, fictitious BibTeX entries. Copy it into `projects/` and build it:

```bash
cp -r examples/temperatur-anwesenheit projects/
uv run egr build temperatur-anwesenheit
```

## Projects

On top of a project lies only what you edit or act on; what the program writes lies below.

```
projects/my-study/
  project.toml            you: research question, language, venue, models for this project only
  idea.md                 you: research question, background, design, sample, measures, planned analyses
  experimental_log.md     you: results of your analyses with exact numbers (tests, effect sizes, tables)
  data/                   you: data files (csv, tsv, xlsx, json, jsonl) and notes (codebook.md, questionnaire.txt)
  literature/             you: BibTeX files; only their keys may be cited (abstracts help the writing agent)
  template/               you, optional: template.tex (your own sections may already be written),
                          guidelines.md (venue rules, page limit), style_guide.md (plot style)
  profile/                program: profile.json, profile.md (egr profile)
  runs/2026-12-07_1630/   program: one folder per build; it does not change afterwards
    data/, idea.md, experimental_log.md   copies of the materials of this run
    profile.json, data_profile.md         the data profile the models saw
    outline.json                          plotting plan and section plan
    figures/                              fig_*.png and the code fig_*.py; figures.json
    template.tex, references.bib          template and references of this run
    versions/                             paper_v0.tex (write), paper_v1.tex … (revise), paper_f1.tex (format)
    paper.tex, paper.pdf                  the final version
    report.json, report.html, run.json    result, view, log
  .cache/                 program: LLM answers and data_ids.json; do not touch
```

Your `idea.md` and `experimental_log.md` decide the quality of the paper. The models take every statistic from
the log or the profile and are told not to compute new tests; write the results of your own analyses (R, SPSS,
Python) into the log with the exact numbers you want in the paper.

A sentence already written in your own `template/template.tex` stays as it is: the writing agent fills only empty
sections (PaperOrchestra's rule). Write the introduction yourself and let the agents write results and discussion.

## Viewing the result

`report.html` has the book layout of synthesis-grunge (sidebar, numbered table of contents, light/dark):

1. **Study and data**: warnings, data files, the data profile with group statistics
2. **Outline**: plotting plan and section plan
3. **Figures**: image, caption, objective, critic rounds, code, final description
4. **Paper**: links to `paper.tex` and `paper.pdf`, compilation, the LaTeX source with the numbers not found marked
5. **Review and refinement**: scores per version, outcome, worklog, strengths, weaknesses, questions
6. **Number check**: the numbers not found with their context, then the found ones with their source
7. **Run information**: models, settings, configuration files, LaTeX errors
8. **Workflow**: the diagram above

## Configuration

Two levels, like synthesis-grunge:

- **`empirical-grunge.toml`** in the working directory applies to all projects: providers, default models,
  projects folder, parallelism, prompts. `--config` picks another file.
- **`project.toml`** in the project folder applies to this project only. Allowed there: `[project]`, `[study]`,
  `[data]`, `[plots]`, `[review]`, `[format]`, `[check]`, `[models]`, `[llm]` and `[prompts]`.

Values apply in this order; later ones win: built-in defaults, `empirical-grunge.toml`, `project.toml`,
environment variables `EG_MODEL_<ROLE>` (e.g. `EG_MODEL_WRITE=openai:gpt-5.6-sol`), command line
(`-m write=ide3:ultrabrain`, `--language German`, `--rounds 3` …).

| Section | Keys (default) |
|---|---|
| `[study]` | `research_question`, `language` ("English"), `venue` (the target venue; PaperOrchestra writes for "a top-tier conference") |
| `[data]` | `max_rows_inline` (60), `max_levels` (10), `max_profile_chars` (60000), `sheets` (true) |
| `[plots]` | `enabled`, `max_figures` (6), `critic_rounds` (2), `critic_image` (true), `timeout` (120 s), `dpi` (200) |
| `[review]` | `enabled`, `rounds` (2), `reviewers` (1; more: an ensemble whose scores are averaged) |
| `[format]` | `enabled`, `rounds` (1), `compile` (true) |
| `[check]` | `ignore_integers_below` (10), `ignore_years` (true) |
| `[run]` | `projects_dir` ("projects"), `workers` (4), `cache` (true) |
| `[llm]` | `temperature` (0), `max_tokens` (32000: the whole paper comes back in one answer), `timeout` (900 s) |
| `[models]` | model per role, `provider:model` |
| `[providers.<name>]` | `type`, `base_url`, `api_key_env`, `extra_body`, `max_concurrent`, `model_extra_body`, `model_prompt_suffix` (as in synthesis-grunge) |

| Role | Agent (PaperOrchestra) | Template default |
|---|---|---|
| `outline` | outline agent | `ide3:ultrabrain` |
| `plot_plan` | plot planner | `default` |
| `plot_style` | plot stylist | `default` |
| `plot_code` | plot visualizer (writes matplotlib code) | `default` |
| `plot_critic` | plot critic; sees the image | `default` |
| `caption` | figure caption | `ide3:smallbrain` |
| `write` | section writing agent | `ide3:ultrabrain` |
| `review` | AgentReview (best-case reviewer) | `kiconnect:ChatGPT` |
| `revise` | content refinement agent | `default` |
| `format` | format agent | `default` |
| `fallback` | replacement when a model fails | `ide3:zai-org/GLM-5.3` |

`default` is `ide3:Qwen/Qwen3.8-27B` in the template; without any configuration file it is
`anthropic:claude-opus-5-5`. Give the reviewer another model than the writer, so that the paper is not judged by
its own author. The critic and the caption model get the figure as an image; `egr ping --images` tests whether
they accept images. If a model refuses the image, the critic answers from description and data alone and the run
warnings say so; `[plots] critic_image = false` switches the images off.

`max_tokens` must hold a whole LaTeX paper (writing, refinement and format return the full document, as in
PaperOrchestra). A cut-off answer is detected (no `\end{document}`) and asked again once.

## Prompts

The prompts of all agents live in `[prompts]` of `empirical-grunge.toml`; `egr init` writes them there. A project
can override single prompts in its `project.toml`. Placeholders are written `{{name}}`; a typo stops the start with
a message. Changed prompts bypass the cache automatically.

| Prompt | Source in PaperOrchestra | Placeholders |
|---|---|---|
| `no_leakage` | `utils/prompt_utils.py` UNIVERSAL_NO_LEAKAGE_PROMPT; appended to the four `*_system` prompts below | – |
| `outline_system`, `outline` | `methods/prompts/outline_agent.py`, `methods/agents/outline_agent.py` | `venue`, `language`, `max_figures`; `idea`, `experimental_log`, `data_profile`, `template`, `guidelines`, `citation_map` |
| `plot_plan_system`, `plot_plan` | `utils/paper_banana_utils.py` PLOT_PLANNER | `raw_data`, `visual_intent` |
| `plot_style_system`, `plot_style` | PLOT_STYLIST | `style_guidelines`; `description`, `raw_data`, `visual_intent` |
| `plot_code_system`, `plot_code` | PLOT_VISUALIZER, `generate_figure_visuals` | `description`, `data_files`, `output_file` |
| `plot_critic_system`, `plot_critic` | PLOT_CRITIC, `critique_and_revise_figure` | `notice`, `description`, `raw_data`, `visual_intent` |
| `caption` | `generate_figure_caption` | `raw_data`, `visual_intent`, `description`, `language` |
| `write_system`, `write` | `methods/prompts/section_writing_agent.py`, `methods/agents/section_writing_agent.py` | `venue`, `language`; `outline`, `citation_map`, `idea`, `experimental_log`, `data_profile`, `figures`, `guidelines`, `template` |
| `review_system`, `review` | `autoraters/agent_review.py` (knowledgeable, responsible, benign) | `paper` |
| `revise_system`, `revise` | `methods/prompts/content_refinement_agent.py`, `methods/agents/content_refinement_agent.py` | `language`; `iteration`, `worklog`, `score`, `review`, `guidelines`, `experimental_log`, `data_profile`, `number_check`, `citation_map`, `paper` |
| `format_system`, `format` | `methods/prompts/format_agent.py` | `compilation`, `figures`, `guidelines`, `experimental_log`, `data_profile`, `worklog`, `citation_map`, `paper` |

Changes to the PaperOrchestra prompts (marked `[egr]` where they add a sentence):

- **Inputs.** `data_profile.md` is a new input of outline, writing, refinement and format, and counts as ground
  truth like `experimental_log.md`. Files are passed as placeholders instead of separate message parts.
- **Venue and language.** "top-tier conference (e.g., NeurIPS, ICML, CVPR, ICLR)", "Senior AI Researcher" and
  "NeurIPS 2025 Style Guidelines" became the setting `venue`, "Senior Researcher" and the project's style guide.
  The writing, refinement and caption prompts name the language of the paper.
- **Outline.** Directive 2 of PaperOrchestra (search strategy for the literature review agent) is left out:
  empirical-grunge does not search literature. Citations come from your BibTeX files; `citation_hints` name their
  keys. Plots only (`plot_type` "plot"); `data_source` may name table ids. The examples are about empirical studies.
- **Writing.** The writing agent must not compute statistics that the materials do not contain, because the
  program checks every number. It does not fill in author names (anonymity).
- **Plots.** No retrieval of few-shot examples (PaperOrchestra's reference pool is not public). The visualizer
  loads the data files with the given pandas expressions and saves to the given file. A failed code run gives the
  critic its error message along with PaperOrchestra's system notice. Diagrams (image generation) are left out.
- **Refinement.** Gets the number check as an additional input and fixes contradicting numbers. PaperOrchestra's
  sentence "Never explicitly state a limitation." is removed: an interpretation of data names its limits.
- **Format.** Gets the compilation result (errors, warnings, page count) instead of the PDF image.

## Command reference

`<project>` is the name of a folder in `projects/` or a path to a project folder. Commands that use models take
`-c FILE` (another global TOML file) and `-m ROLE=PROVIDER:MODEL` (repeatable).

| Command | What it does | Writes |
|---|---|---|
| `egr init [--force]` | creates the global configuration | `empirical-grunge.toml`, `.env.example` |
| `egr new <project>` | creates a project folder | `project.toml`, `idea.md`, `experimental_log.md`, `data/`, `literature/` |
| `egr status <project> [--json]` | where the project stands and the next steps; reads files only | – |
| `egr list` | projects with data files, runs and latest result | – |
| `egr models [<project>]` | which role uses which model and where the setting comes from | – |
| `egr available <provider>` | the model ids a provider offers | – |
| `egr ping [<project>] [--images]` | sends a tiny request to every configured model | – |
| `egr profile <project>` | reads `data/` and computes the data profile; no model | `profile/` |
| `egr build <project>` | stages 1 to 7 | a new folder `runs/<date_time>/` |
| `egr show <project> [--run NAME] [--open]` | writes `report.html` of a run again | `report.html` |
| `egr validate <file>` | checks a `report.json` against the schema | – |
| `egr schema [-o FILE]` | prints the JSON schema | – |

Options of `build`: `--run NAME` (fixed name; an existing run is overwritten), `-q "..."` (research question),
`--language LANG`, `--workers N`, `--no-cache`, `--no-plots`, `--no-review`, `--no-format`, `--rounds N`.

## Safety

The plotting code comes from a model and runs on your computer, as in PaperOrchestra: in a separate Python process
(`python -I`), with the run folder as working directory, without the API keys in its environment and with a time
limit. It is not a sandbox. Read `runs/<run>/figures/*.py` if in doubt; `[plots] enabled = false` or `--no-plots`
switches the step off.

## Limits

- The agents interpret; they do not analyse. Inferential statistics come from your `experimental_log.md`; the
  program computes only descriptive and group statistics.
- The number check finds numbers that come from nowhere, not numbers in the wrong place (a correct mean attributed
  to the wrong group passes). The reviewer and you check the content.
- No literature search: the paper cites only the BibTeX entries you supply.
- The paper comes from LLMs. Check it before use, especially the numbers not found and the interpretation.

## Using it with Claude

The repository contains a Claude skill: `.claude/skills/empirical-grunge/`. Claude Code loads it by itself when it
works in this repository; `CLAUDE.md` points to it. Ask Claude, for example, "Where does my study stand?" or
"Build the paper again with three refinement rounds".

## Tests

```bash
uv run pytest
```

The tests use a fake LLM and generated data; they need no API key.

## Credits

Prompts adapted from PaperOrchestra (Song, Song, Pfister & Yoon 2026, arXiv:2604.05018), Apache License 2.0; see
`NOTICE`. Architecture from synthesis-grunge.
