"""JSON schema of report.json."""

from __future__ import annotations

from jsonschema import Draft202012Validator

from .pipeline import SCHEMA_VERSION

_str_or_null = {"type": ["string", "null"]}
_num_or_null = {"type": ["number", "null"]}

SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "empirical-grunge report",
    "type": "object",
    "required": ["schema_version", "generated_at", "generator", "data", "outline", "figures", "versions", "final",
                 "number_check", "warnings"],
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "generated_at": {"type": "string"},
        "generator": {
            "type": "object", "required": ["tool", "version", "models"],
            "properties": {"tool": {"const": "empirical-grunge"}, "version": {"type": "string"},
                           "models": {"type": "object", "additionalProperties": {"type": "string"}},
                           "settings": {"type": "object"}, "config_files": {"type": "array"}},
        },
        "research_question": _str_or_null,
        "project": {"type": "object"},
        "data": {
            "type": "object", "required": ["files", "tables"],
            "properties": {
                "files": {"type": "array", "items": {"type": "object", "required": ["id", "file", "readable"]}},
                "tables": {"type": "array", "items": {"type": "object", "required": ["id", "file", "rows"]}},
                "notes": {"type": "array", "items": {"type": "string"}},
            },
        },
        "references": {"type": "integer"},
        "outline": {"type": "object", "required": ["plotting_plan", "section_plan"],
                    "properties": {"plotting_plan": {"type": "array"}, "section_plan": {"type": "array"}}},
        "figures": {"type": "array", "items": {
            "type": "object", "required": ["id", "title", "ok", "file", "caption", "critic_history"],
            "properties": {"id": {"type": "string", "pattern": "^fig"}, "title": {"type": "string"},
                           "ok": {"type": "boolean"}, "file": _str_or_null, "caption": _str_or_null,
                           "critic_history": {"type": "array"}, "error": _str_or_null}}},
        "versions": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["version", "step", "file"],
            "properties": {"version": {"type": "string"}, "step": {"enum": ["write", "revise", "format"]},
                           "file": {"type": "string"}, "outcome": {"type": "string"},
                           "review": {"type": "object"}, "worklog": {"type": ["object", "array"]},
                           "number_check": {"type": "object"}}}},
        "final": {"type": "object", "required": ["file", "version"],
                  "properties": {"file": {"type": "string"}, "version": {"type": "string"}, "score": _num_or_null,
                                 "pdf": _str_or_null}},
        "number_check": {
            "type": "object", "required": ["numbers", "summary"],
            "properties": {"numbers": {"type": "array", "items": {
                "type": "object", "required": ["number", "value", "found", "context"],
                "properties": {"number": {"type": "string"}, "value": {"type": "number"},
                               "found": {"type": "boolean"}, "source": _str_or_null, "context": {"type": "string"}}}},
                "summary": {"type": "object", "required": ["checked", "found", "not_found"]}},
        },
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
}


def validate(data: dict) -> list[str]:
    v = Draft202012Validator(SCHEMA)
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '(root)'}: {e.message}"
            for e in sorted(v.iter_errors(data), key=lambda e: list(e.absolute_path))]
