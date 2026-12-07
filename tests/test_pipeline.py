from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import FakeLLM
from empirical_grunge import cli, prompts
from empirical_grunge.check import build_indexes, check_numbers, parse_number
from empirical_grunge.config import STEP_ROLES, ConfigError, load_config
from empirical_grunge.latex import check_latex, check_worklog_and_latex
from empirical_grunge.llm import CachedLLM, extract_block, parse_json
from empirical_grunge.pipeline import decide
from empirical_grunge.profile import build_profile, data_ids
from empirical_grunge.schema import validate


# ---------------------------------------------------------------- configuration and prompts

def test_default_prompts_have_only_known_placeholders():
    assert prompts.check_templates(prompts.default_templates(), "default") == []
    assert set(prompts.default_templates()) == set(prompts.VARIABLES)


def test_no_leakage_is_appended_to_the_writing_agents():
    assert "no prior knowledge" in prompts.render("write_system", venue="X", language="German")
    assert "no prior knowledge" not in prompts.render("plot_code_system")


def test_project_prompt_with_unknown_placeholder_is_rejected(tmp_path):
    (tmp_path / "empirical-grunge.toml").write_text("[prompts]\nwrite = 'x {{nope}}'\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="nope"):
        load_config(cwd=tmp_path, dotenv=False, env={})


def test_model_precedence(tmp_path):
    (tmp_path / "empirical-grunge.toml").write_text('[models]\ndefault = "openai:a"\nwrite = "openai:b"\n',
                                                     encoding="utf-8")
    cfg = load_config(cwd=tmp_path, dotenv=False, env={"EG_MODEL_WRITE": "openai:c"}, model_overrides=["review=xai:d"])
    assert cfg.model_ref("write") == "openai:c"
    assert cfg.model_ref("review") == "xai:d"
    assert cfg.model_ref("outline") == "openai:a"


def test_example_config_loads(tmp_path):
    from empirical_grunge.config import example_files

    for name, text in example_files().items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    cfg = load_config(cwd=tmp_path, dotenv=False, env={})
    assert cfg.model_ref("outline") == "ide3:ultrabrain"
    assert cfg.providers["kiconnect"].max_concurrent == 2


# ---------------------------------------------------------------- profile

def test_data_ids_stay_fixed(project):
    a = project / "data" / "scores.csv"
    b = project / "data" / "a_new.csv"
    assert data_ids(project, [a]) == {"scores.csv": "D01"}
    b.write_text("x\n1\n", encoding="utf-8")
    assert data_ids(project, [b, a]) == {"a_new.csv": "D02", "scores.csv": "D01"}


def test_profile_has_group_statistics(project):
    profile, tables = build_profile(project, [project / "data" / "scores.csv"])
    t = profile["tables"][0]
    score = next(c for c in t["columns"] if c["name"] == "score")
    assert score["stats"]["mean"] == pytest.approx(67.875)
    g = next(g for g in t["group_statistics"] if g["by"] == "group" and g["variable"] == "score")
    assert {lv["value"]: lv["mean"] for lv in g["levels"]} == {"A": 71.5, "B": 64.25}


def test_excel_sheets_become_tables(tmp_path):
    import pandas as pd

    path = tmp_path / "x.xlsx"
    with pd.ExcelWriter(path) as w:
        pd.DataFrame({"a": [1, 2]}).to_excel(w, sheet_name="one", index=False)
        pd.DataFrame({"b": [3, 4]}).to_excel(w, sheet_name="two", index=False)
    profile, tables = build_profile(None, [path])
    assert [t.id for t in tables] == ["D01-1", "D01-2"]
    assert "sheet_name='two'" in tables[1].load_code()


def test_unreadable_file_is_a_warning(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('"just a string"', encoding="utf-8")
    profile, tables = build_profile(None, [bad])
    assert not tables and profile["warnings"] and not profile["files"][0]["readable"]


# ---------------------------------------------------------------- number check

@pytest.mark.parametrize("token,dc,expected", [
    ("3,45", True, (3.45, 2)), ("1,234.5", False, (1234.5, 1)), ("1.234", True, (1234.0, 0)),
    (".018", False, (0.018, 3)), ("0,5", False, (0.5, 1)), ("12", False, (12.0, 0)),
])
def test_parse_number(token, dc, expected):
    assert parse_number(token, dc) == expected


def test_check_numbers_rounding_percent_and_references():
    idx = build_indexes({"log": "M = 3.456, share 0.25"}, {"data": [71.5]})
    tex = (r"\begin{document}M was 3.46 and 3.5; 25\% agreed; 71.5 points; 4.2 invented; "
           r"see Table 12 and \cref{fig:x}; \includegraphics[width=0.5\linewidth]{a12.png} in 2023.\end{document}")
    res = check_numbers(tex, idx)
    by = {n["number"]: n["found"] for n in res["numbers"]}
    assert by == {"3.46": True, "3.5": True, "25%": True, "71.5": True, "4.2": False}


def test_check_numbers_german():
    idx = build_indexes({"log": "M = 3.45"}, {})
    res = check_numbers(r"\begin{document}Der Mittelwert lag bei 3,45 und 2,10.\end{document}", idx, decimal_comma=True)
    assert [(n["number"], n["found"]) for n in res["numbers"]] == [("3,45", True), ("2,10", False)]


# ---------------------------------------------------------------- answers of the agents

def test_extract_latex_and_worklog():
    raw = 'x\n```json\n{"actions_taken": ["a"]}\n```\n```latex\n\\begin{document}\nhi\n\\end{document}\n```'
    worklog, tex = check_worklog_and_latex(raw)
    assert worklog == {"actions_taken": ["a"]} and tex.startswith("\\begin{document}")


def test_cut_off_latex_is_rejected():
    with pytest.raises(ValueError, match="cut off"):
        check_latex("```latex\n\\begin{document}\nhalf")


def test_review_json_after_thought():
    raw = 'THOUGHT:\nhmm {not json}\n\nREVIEW JSON:\n```json\n{"Overall": 6}\n```'
    assert parse_json(raw) == {"Overall": 6}
    assert extract_block("```python\nprint(1)\n```", "python") == "print(1)"


def test_decide_follows_paperorchestra():
    old = {"Overall": 5, "Soundness": 2, "Clarity": 3}
    assert decide(old, {"Overall": 6}) == "accepted_improvement"
    assert decide(old, {"Overall": 4}) == "rejected_score_drop"
    assert decide(old, {"Overall": 5, "Soundness": 1, "Clarity": 3}) == "rejected_degradation"
    assert decide(old, {"Overall": 5, "Soundness": 3, "Clarity": 3}) == "accepted_neutral"


def test_cache_key_includes_images(tmp_path):
    inner = FakeLLM()
    c = CachedLLM(inner, tmp_path)
    sys_ = "sanity check"
    c.complete(sys_, "u", [b"\x89PNG\r\n\x1a\nA"])
    c.complete(sys_, "u", [b"\x89PNG\r\n\x1a\nA"])
    c.complete(sys_, "u", [b"\x89PNG\r\n\x1a\nB"])
    assert len(inner.calls) == 2


# ---------------------------------------------------------------- full build

def _fake_models(monkeypatch, fake: FakeLLM):
    monkeypatch.setattr(cli, "build_models", lambda cfg: {r: fake for r in STEP_ROLES})


def test_build_end_to_end(project, monkeypatch):
    fake = FakeLLM()
    _fake_models(monkeypatch, fake)
    assert cli.main(["profile", "demo"]) == 0
    assert (project / "profile" / "profile.md").read_text(encoding="utf-8").count("71.5") >= 1
    assert cli.main(["build", "demo", "--run", "r1"]) == 0
    run = project / "runs" / "r1"
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    assert validate(report) == []
    fig = report["figures"][0]
    assert fig["ok"] and (run / fig["file"]).is_file() and fig["caption"] == "Exam score by group."
    assert [v["version"] for v in report["versions"]] == ["v0", "v1", "v2", "f1"]
    assert report["versions"][1]["outcome"] == "accepted_improvement"
    assert report["versions"][2]["outcome"] == "accepted_neutral"
    paper = (run / "paper.tex").read_text(encoding="utf-8")
    assert "99.9" not in paper and "12.5" in paper
    nums = {n["number"]: n["found"] for n in report["number_check"]["numbers"]}
    assert nums["71.5"] and nums["64.25"] and nums["50%"] and not nums["12.5"]
    assert "2024" not in nums and "4" not in nums
    assert report["final"]["cited_keys"] == ["smith2020"] and not report["final"]["unknown_keys"]
    assert (run / "references.bib").is_file() and (run / "data" / "scores.csv").is_file()
    assert "codebook" in "".join(c["user"] for c in fake.calls if "venue-compliant" in c["system"])
    html = (run / "report.html").read_text(encoding="utf-8")
    assert "fig_score_by_group.png" in html and 'class="miss"' in html


def test_critic_falls_back_to_text_when_images_fail(project, monkeypatch):
    fake = FakeLLM(fail_images=True)
    _fake_models(monkeypatch, fake)
    assert cli.main(["build", "demo", "--run", "r1", "--no-review", "--no-format"]) == 0
    report = json.loads((project / "runs" / "r1" / "report.json").read_text(encoding="utf-8"))
    assert report["figures"][0]["ok"]
    assert any("critic without image" in w for w in report["warnings"])


def test_status_points_to_next_step(project, monkeypatch, capsys):
    assert cli.main(["status", "demo"]) == 0
    out = capsys.readouterr().out
    assert "egr profile demo" in out
    _fake_models(monkeypatch, FakeLLM())
    cli.main(["profile", "demo"])
    capsys.readouterr()
    cli.main(["status", "demo"])
    assert "egr build demo" in capsys.readouterr().out


def test_build_refuses_template_idea(tmp_path, monkeypatch):
    from empirical_grunge.project import init_project

    monkeypatch.chdir(tmp_path)
    init_project(tmp_path / "projects" / "empty")
    assert cli.main(["build", "empty"]) == 2
