# empirical-grunge – notes for Claude

- Using the tool for a study: follow the skill in `.claude/skills/empirical-grunge/SKILL.md`
  (start with `uv run egr status <project>`).
- Never read, print or edit `.env`; it holds the API keys.
- `projects/` holds the researcher's data and is not part of the repository; leave the researcher's own files
  there alone.

## Developing

- Python 3.10, src layout, `uv`. Tests: `uv run pytest` (fake LLM, generated data, no keys).
- Architecture and conventions follow synthesis-grunge (config, llm, project, book, status, cli); the prompts follow
  PaperOrchestra (`src/empirical_grunge/data/prompts.toml`). Mark every change to a PaperOrchestra prompt with
  `[egr]` and list it in README.md (section "Prompts").
- Every change to a step, a command or an output file also goes into `docs/workflow.dot` and into `README.md`
  (command reference, project layout). Render the diagram:
  `dot -Tsvg docs/workflow.dot -o docs/workflow.svg && cp docs/workflow.svg src/empirical_grunge/data/workflow.svg`.
- Keep the skill (`.claude/skills/empirical-grunge/`) in step with commands and layout.
- Prompts are part of the cache key: a changed prompt means new LLM answers. Data ids D01... are fixed in
  `.cache/data_ids.json` for that reason.
