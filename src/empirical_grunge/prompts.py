"""Prompts of the agents. The texts live in [prompts] of the configuration (empirical-grunge.toml,
optionally project.toml); missing entries come from data/prompts.toml (taken from PaperOrchestra).
Placeholders: {{name}}."""

from __future__ import annotations

import re
import sys
from importlib import resources

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

# Allowed placeholders per prompt
VARIABLES: dict[str, set[str]] = {
    "no_leakage": set(),
    "outline_system": {"venue", "language", "max_figures"},
    "outline": {"idea", "experimental_log", "data_profile", "template", "guidelines", "citation_map"},
    "plot_plan_system": set(),
    "plot_plan": {"raw_data", "visual_intent"},
    "plot_style_system": {"style_guidelines"},
    "plot_style": {"description", "raw_data", "visual_intent"},
    "plot_code_system": set(),
    "plot_code": {"description", "data_files", "output_file"},
    "plot_critic_system": set(),
    "plot_critic": {"notice", "description", "raw_data", "visual_intent"},
    "caption": {"raw_data", "visual_intent", "description", "language"},
    "write_system": {"venue", "language"},
    "write": {"outline", "citation_map", "idea", "experimental_log", "data_profile", "figures", "guidelines",
              "template"},
    "review_system": set(),
    "review": {"paper"},
    "revise_system": {"language"},
    "revise": {"iteration", "worklog", "score", "review", "guidelines", "experimental_log", "data_profile",
               "number_check", "citation_map", "paper"},
    "format_system": set(),
    "format": {"compilation", "figures", "guidelines", "experimental_log", "data_profile", "worklog",
               "citation_map", "paper"},
}

# PaperOrchestra appends UNIVERSAL_NO_LEAKAGE_PROMPT to these system prompts
WITH_NO_LEAKAGE = {"outline_system", "write_system", "revise_system", "format_system"}

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def default_templates() -> dict[str, str]:
    text = (resources.files("empirical_grunge") / "data" / "prompts.toml").read_text(encoding="utf-8")
    return dict(tomllib.loads(text)["prompts"])


def default_toml_section() -> str:
    """The [prompts] section with comments, for empirical-grunge.toml."""
    return (resources.files("empirical_grunge") / "data" / "prompts.toml").read_text(encoding="utf-8")


def check_templates(templates: dict, origin: str) -> list[str]:
    """List of errors: unknown prompts, non-text values, unknown placeholders."""
    errors = []
    for name, text in templates.items():
        if name not in VARIABLES:
            errors.append(f"{origin} [prompts]: unknown prompt '{name}'. Allowed: {', '.join(VARIABLES)}")
            continue
        if not isinstance(text, str):
            errors.append(f"{origin} [prompts] {name}: must be a text")
            continue
        unknown = set(PLACEHOLDER.findall(text)) - VARIABLES[name]
        if unknown:
            allowed = ", ".join(sorted(VARIABLES[name])) or "none"
            errors.append(f"{origin} [prompts] {name}: unknown placeholders {', '.join(sorted(unknown))}. "
                          f"Allowed: {allowed}")
    return errors


_templates: dict[str, str] = default_templates()


def configure(overrides: dict[str, str] | None) -> None:
    """Sets the active prompts: defaults plus overrides from the configuration."""
    global _templates
    _templates = {**default_templates(), **(overrides or {})}


def render(name: str, **values) -> str:
    template = _templates[name]

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"Prompt {name}: placeholder {{{{{key}}}}} has no value")
        return str(values[key])

    text = PLACEHOLDER.sub(sub, template)
    if name in WITH_NO_LEAKAGE:
        text = text + "\n" + _templates["no_leakage"]
    return text
