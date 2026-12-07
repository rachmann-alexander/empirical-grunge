"""Configuration following the pattern of synthesis-grunge (and paper-grunge).

Precedence (later wins):

1. Built-in defaults (``DEFAULT_MODELS`` and dataclass defaults)
2. ``empirical-grunge.toml`` in the working directory or ``--config FILE`` (global)
3. ``project.toml`` of the project
4. Environment variables ``EG_MODEL_<ROLE>`` (e.g. ``EG_MODEL_WRITE``)
5. Command line ``--model role=provider:model`` and further options

A model reference has the form ``provider:model``. ``provider`` is a built-in provider or one
defined under ``[providers.<name>]``; this also allows several keys for the same vendor.
API keys come from ``.env`` or the environment.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields
from importlib import resources
from pathlib import Path

from dotenv import load_dotenv

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

CONFIG_FILENAME = "empirical-grunge.toml"
ENV_PREFIX = "EG_MODEL_"

# The roles follow the agents of PaperOrchestra.
ROLES: dict[str, str] = {
    "default": "Fallback for every role without its own entry",
    "outline": "Outline agent: plotting plan and section plan from idea, log and data profile",
    "plot_plan": "Plot planner: detailed description of each figure from the data and its visual intent",
    "plot_style": "Plot stylist: refines the description with the style guidelines",
    "plot_code": "Plot visualizer: writes the Python code that draws the figure",
    "plot_critic": "Plot critic: checks the rendered figure against data and intent (sees the image)",
    "caption": "Writes the caption of each figure",
    "write": "Section writing agent: writes the paper into the LaTeX template",
    "review": "Reviewer (AgentReview): scores the paper and lists weaknesses and questions",
    "revise": "Content refinement agent: works the review and the number check into the paper",
    "format": "Format agent: fixes LaTeX errors, layout, page limit and data consistency",
    "fallback": "Replacement model when a model fails (error or no valid answer); empty: none",
}

STEP_ROLES = ("outline", "plot_plan", "plot_style", "plot_code", "plot_critic", "caption", "write", "review",
              "revise", "format")

DEFAULT_MODELS: dict[str, str] = {
    "default": "anthropic:claude-opus-5-5",
    "caption": "anthropic:claude-sonnet-5-5",
}

PROVIDER_TYPES = {"anthropic", "openai", "xai", "gemini", "openai_compatible"}

TYPE_BASE_URLS: dict[str, str] = {
    "anthropic": "https://api.anthropic.com/v1",
    "openai": "https://api.openai.com/v1",
    "xai": "https://api.x.ai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}

BUILTIN_PROVIDERS: dict[str, dict] = {
    "anthropic": {"type": "anthropic", "api_key_env": "ANTHROPIC_API_KEY"},
    "claude": {"type": "anthropic", "api_key_env": "ANTHROPIC_API_KEY"},
    "openai": {"type": "openai", "api_key_env": "OPENAI_API_KEY"},
    "xai": {"type": "xai", "api_key_env": "XAI_API_KEY"},
    "grok": {"type": "xai", "api_key_env": "XAI_API_KEY"},
    "gemini": {"type": "gemini", "api_key_env": "GEMINI_API_KEY"},
    "google": {"type": "gemini", "api_key_env": "GEMINI_API_KEY"},
    "ollama": {"type": "openai_compatible", "base_url": "http://localhost:11434/v1"},
    "local": {"type": "openai_compatible", "base_url": "http://localhost:11434/v1"},
}


class ConfigError(ValueError):
    pass


def _deep_merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@dataclass
class ProviderSpec:
    name: str
    type: str
    api_key_env: str | None = None
    base_url: str | None = None
    extra_body: dict | None = None  # merged into every request body
    max_concurrent: int | None = None  # at most this many requests at the same time (rate limits)
    model_extra_body: dict | None = None  # model name -> extra fields for this model only
    # model name -> text appended to every user prompt, e.g. " /nothink" (not part of the cache key)
    model_prompt_suffix: dict | None = None

    def extra_body_for(self, model: str) -> dict | None:
        """Provider-wide extra_body, merged (nested) with the fields for this model."""
        return _deep_merge(self.extra_body or {}, (self.model_extra_body or {}).get(model) or {}) or None

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) if self.api_key_env else None

    @property
    def url(self) -> str:
        url = self.base_url or TYPE_BASE_URLS.get(self.type)
        if not url:
            raise ConfigError(f"Provider '{self.name}': base_url is missing")
        return url

    def has_credentials(self) -> bool:
        if not self.api_key_env:
            return self.type == "openai_compatible"
        return bool(self.api_key)


@dataclass
class ProjectOptions:
    description: str = ""


@dataclass
class StudyOptions:
    research_question: str = ""
    language: str = "English"  # language of the paper
    # PaperOrchestra writes for "a top-tier conference"; here the target venue is a setting
    venue: str = "a peer-reviewed journal or conference in the field of the study"


@dataclass
class DataOptions:
    max_rows_inline: int = 60  # data files with at most this many rows go to the LLMs in full
    max_levels: int = 10  # categorical columns with 2..max_levels levels get group statistics
    max_profile_chars: int = 60_000  # the profile is cut beyond this length in prompts
    sheets: bool = True  # read every sheet of an Excel file (False: only the first)


@dataclass
class PlotOptions:
    enabled: bool = True
    max_figures: int = 6
    critic_rounds: int = 2  # rounds of critic and revision per figure (PaperOrchestra: max_critic_rounds)
    critic_image: bool = True  # the critic sees the rendered figure (model must accept images)
    timeout: int = 120  # seconds for the generated plotting code
    dpi: int = 200


@dataclass
class ReviewOptions:
    enabled: bool = True
    rounds: int = 2  # refinement iterations (PaperOrchestra: max_reflections)
    reviewers: int = 1  # ensemble of reviews per version; the scores are averaged


@dataclass
class FormatOptions:
    enabled: bool = True
    rounds: int = 1
    compile: bool = True  # compile with latexmk/lualatex if installed; errors go to the format agent


@dataclass
class CheckOptions:
    # numbers without decimals and below this value (e.g. "two groups", "Section 3") are not checked
    ignore_integers_below: int = 10
    ignore_years: bool = True  # integers 1900..2100 without decimals are not checked


@dataclass
class RunOptions:
    projects_dir: str = "projects"
    workers: int = 4
    cache: bool = True


@dataclass
class LLMOptions:
    temperature: float = 0.0
    max_tokens: int = 32000  # whole LaTeX papers come back in one answer
    timeout: float = 900.0


@dataclass
class Config:
    project: ProjectOptions = field(default_factory=ProjectOptions)
    study: StudyOptions = field(default_factory=StudyOptions)
    data: DataOptions = field(default_factory=DataOptions)
    plots: PlotOptions = field(default_factory=PlotOptions)
    review: ReviewOptions = field(default_factory=ReviewOptions)
    format: FormatOptions = field(default_factory=FormatOptions)
    check: CheckOptions = field(default_factory=CheckOptions)
    run: RunOptions = field(default_factory=RunOptions)
    llm: LLMOptions = field(default_factory=LLMOptions)
    prompts: dict[str, str] = field(default_factory=dict)  # overrides; the rest comes from data/prompts.toml
    models: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    providers: dict[str, ProviderSpec] = field(default_factory=dict)
    source: Path | None = None  # global TOML file
    project_dir: Path | None = None
    project_source: Path | None = None  # project.toml
    model_origin: dict[str, str] = field(default_factory=dict)  # role -> where the value comes from

    @property
    def sources(self) -> list[str]:
        return [str(p) for p in (self.source, self.project_source) if p]

    def model_ref(self, role: str) -> str | None:
        if role not in ROLES:
            raise ConfigError(f"Unknown role '{role}'. Allowed: {', '.join(ROLES)}")
        if role == "fallback":
            return self.models.get("fallback") or None
        ref = self.models.get(role) or self.models.get("default")
        if not ref:
            raise ConfigError(f"No model for role '{role}' and no default")
        return ref

    def provider(self, name: str) -> ProviderSpec:
        if name in self.providers:
            return self.providers[name]
        if name in BUILTIN_PROVIDERS:
            return ProviderSpec(name=name, **BUILTIN_PROVIDERS[name])
        known = sorted(set(BUILTIN_PROVIDERS) | set(self.providers))
        raise ConfigError(f"Unknown provider '{name}'. Known: {', '.join(known)}")

    def resolve(self, role: str) -> tuple[ProviderSpec, str]:
        provider, model = parse_ref(self.model_ref(role))
        return self.provider(provider), model


def parse_ref(ref: str) -> tuple[str, str]:
    """'provider:model' -> (provider, model). The model may contain colons (qwen3:32b)."""
    provider, sep, model = ref.strip().partition(":")
    if not sep or not provider or not model:
        raise ConfigError(f"Model reference '{ref}' is not of the form provider:model")
    return provider.strip(), model.strip()


def _apply_section(target, data: dict, section: str) -> None:
    if not isinstance(data, dict):
        raise ConfigError(f"{section} must be a table")
    allowed = {f.name: f for f in fields(target)}
    for key, value in data.items():
        if key not in allowed:
            raise ConfigError(f"{section}: unknown key '{key}'. Allowed: {', '.join(allowed)}")
        default = getattr(target, key)
        if isinstance(default, bool) and not isinstance(value, bool):
            raise ConfigError(f"{section}: {key} must be true or false")
        if isinstance(default, int) and not isinstance(default, bool) and (
                not isinstance(value, int) or isinstance(value, bool)) and not isinstance(default, float):
            raise ConfigError(f"{section}: {key} must be a whole number")
        if isinstance(default, str) and not isinstance(value, str):
            raise ConfigError(f"{section}: {key} must be a text")
        if isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        setattr(target, key, value)


def find_config(explicit: str | Path | None, cwd: Path | None = None) -> Path | None:
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise ConfigError(f"Configuration file not found: {path}")
        return path
    candidate = (cwd or Path.cwd()) / CONFIG_FILENAME
    return candidate if candidate.is_file() else None


OPTION_SECTIONS = ("project", "study", "data", "plots", "review", "format", "check", "run", "llm")
GLOBAL_SECTIONS = {"study", "data", "plots", "review", "format", "check", "run", "llm", "models", "providers",
                   "prompts"}
PROJECT_SECTIONS = {"project", "study", "data", "plots", "review", "format", "check", "llm", "models", "prompts"}


def _apply_file(cfg: Config, path: Path, allowed: set[str], origin: str | None = None) -> None:
    origin = origin or path.name
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e
    for key in data:
        if key not in allowed:
            raise ConfigError(f"{origin}: section [{key}] is not allowed here. Allowed: {', '.join(sorted(allowed))}")
    for section in OPTION_SECTIONS:
        if section in data:
            _apply_section(getattr(cfg, section), data[section], f"{origin} [{section}]")
    for section, key, low in (("plots", "critic_rounds", 0), ("plots", "max_figures", 0), ("review", "rounds", 0),
                              ("review", "reviewers", 1), ("format", "rounds", 0), ("run", "workers", 1)):
        if getattr(getattr(cfg, section), key) < low:
            raise ConfigError(f"{origin} [{section}]: {key} must be >= {low}")
    if "prompts" in data:
        from .prompts import check_templates

        if not isinstance(data["prompts"], dict):
            raise ConfigError(f"{origin}: [prompts] must be a table")
        errors = check_templates(data["prompts"], origin)
        if errors:
            raise ConfigError("\n".join(errors))
        cfg.prompts.update(data["prompts"])
    for role, ref in data.get("models", {}).items():
        _set_model(cfg, role, ref, origin)
    for name, spec in data.get("providers", {}).items():
        cfg.providers[name] = _provider(name, spec)


def _provider(name: str, spec) -> ProviderSpec:
    if not isinstance(spec, dict):
        raise ConfigError(f"[providers.{name}] must be a table")
    extra = set(spec) - {"type", "api_key_env", "base_url", "extra_body", "max_concurrent", "model_extra_body",
                         "model_prompt_suffix"}
    if extra:
        raise ConfigError(f"[providers.{name}] unknown keys: {', '.join(sorted(extra))}")
    ptype = spec.get("type", "openai_compatible")
    if ptype not in PROVIDER_TYPES:
        raise ConfigError(f"[providers.{name}] type '{ptype}' is unknown. Allowed: {', '.join(sorted(PROVIDER_TYPES))}")
    api_key_env = spec.get("api_key_env")
    if api_key_env is None and name in BUILTIN_PROVIDERS:
        api_key_env = BUILTIN_PROVIDERS[name].get("api_key_env")
    extra_body = spec.get("extra_body")
    if extra_body is not None and not isinstance(extra_body, dict):
        raise ConfigError(f"[providers.{name}] extra_body must be a table")
    mc = spec.get("max_concurrent")
    if mc is not None and (not isinstance(mc, int) or isinstance(mc, bool) or mc < 1):
        raise ConfigError(f"[providers.{name}] max_concurrent must be a whole number >= 1")
    meb = spec.get("model_extra_body")
    if meb is not None and (not isinstance(meb, dict) or not all(isinstance(v, dict) for v in meb.values())):
        raise ConfigError(f"[providers.{name}] model_extra_body must be a table of tables, "
                          f'e.g. [providers.{name}.model_extra_body."model-name"]')
    suffix = spec.get("model_prompt_suffix")
    if suffix is not None and (not isinstance(suffix, dict) or not all(isinstance(v, str) for v in suffix.values())):
        raise ConfigError(f'[providers.{name}] model_prompt_suffix must map model names to text, '
                          f'e.g. model_prompt_suffix = {{ "model-name" = " /nothink" }}')
    return ProviderSpec(name=name, type=ptype, api_key_env=api_key_env, base_url=spec.get("base_url"),
                        extra_body=extra_body, max_concurrent=mc, model_extra_body=meb, model_prompt_suffix=suffix)


def load_config(explicit: str | Path | None = None, model_overrides: list[str] | None = None,
                cwd: Path | None = None, env: dict[str, str] | None = None,
                dotenv: bool = True, project: Path | None = None) -> Config:
    cwd = cwd or Path.cwd()
    if dotenv:
        load_dotenv(cwd / ".env", override=False)
    env = os.environ if env is None else env
    cfg = Config()
    cfg.model_origin = {role: "built-in" for role in DEFAULT_MODELS}

    path = find_config(explicit, cwd)
    if path:
        cfg.source = path
        _apply_file(cfg, path, GLOBAL_SECTIONS)
    if project is not None:
        from .project import PROJECT_FILE

        cfg.project_dir = Path(project)
        ppath = cfg.project_dir / PROJECT_FILE
        if ppath.is_file():
            cfg.project_source = ppath
            _apply_file(cfg, ppath, PROJECT_SECTIONS, origin=f"{cfg.project_dir.name}/{PROJECT_FILE}")

    for role in ROLES:
        value = env.get(ENV_PREFIX + role.upper())
        if value:
            _set_model(cfg, role, value, ENV_PREFIX + role.upper())

    for item in model_overrides or []:
        role, sep, ref = item.partition("=")
        if not sep:
            raise ConfigError(f"--model expects role=provider:model, not '{item}'")
        _set_model(cfg, role.strip(), ref.strip(), "--model")

    for role in ROLES:  # check early, not in the middle of a run
        ref = cfg.model_ref(role)
        if ref:
            cfg.provider(parse_ref(ref)[0])
    from . import prompts

    prompts.configure(cfg.prompts)
    return cfg


def _set_model(cfg: Config, role: str, ref: str, origin: str) -> None:
    if role not in ROLES:
        raise ConfigError(f"{origin}: unknown role '{role}'. Allowed: {', '.join(ROLES)}")
    if not isinstance(ref, str):
        raise ConfigError(f"{origin}: model for '{role}' must be a string")
    if ref == "":
        cfg.models.pop(role, None)
        cfg.model_origin.pop(role, None)
        return
    parse_ref(ref)
    cfg.models[role] = ref
    cfg.model_origin[role] = origin


def example_files() -> dict[str, str]:
    from .prompts import default_toml_section

    pkg = resources.files("empirical_grunge") / "data"
    return {
        CONFIG_FILENAME: (pkg / "empirical-grunge.example.toml").read_text(encoding="utf-8").rstrip("\n")
        + "\n\n" + default_toml_section(),
        ".env.example": (pkg / "env.example").read_text(encoding="utf-8"),
    }
