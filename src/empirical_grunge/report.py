"""HTML view of a run: one page in book layout (see book.py), everything visible, numbered headings
and a table of contents that links to every section.

Chapters:
  1. Study and data: research question, data files, data profile
  2. Outline: plotting plan and section plan
  3. Figures: image, caption, critic rounds, code
  4. Paper: final version, links to paper.tex and paper.pdf, the LaTeX source
  5. Review and refinement: scores, weaknesses, questions, worklog and outcome per version
  6. Number check: numbers of the paper not found in the materials, then the found ones
  7. Run information: models, settings, compilation, warnings
  8. Workflow
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from .book import Book, esc
from .pipeline import SCORE_AXES

HTML_FILE = "report.html"

CSS = """
  table.t { border-collapse: collapse; margin: 8px 0 16px; font-size: .9em; }
  table.t th, table.t td { border: 1px solid var(--line); padding: 4px 8px; text-align: left; vertical-align: top; }
  table.t th { background: var(--head); font-weight: 600; }
  table.t td.n { text-align: right; font-variant-numeric: tabular-nums; }
  figure.fig { margin: 10px 0 24px; max-width: 720px; }
  figure.fig img { max-width: 100%; border: 1px solid var(--line); background: #fff; }
  figure.fig figcaption { color: var(--muted); font-size: .92em; margin-top: 6px; }
  pre.src { background: var(--paper); border: 1px solid var(--line); padding: 12px; overflow: auto; max-height: 640px;
            font-size: .8em; white-space: pre-wrap; }
  .miss { background: var(--warn-bg); color: var(--warn); font-weight: 600; }
  .badge { display: inline-block; padding: 0 7px; border-radius: 9px; font-size: .82em; border: 1px solid var(--line); }
  .badge.good { color: var(--accent); border-color: var(--accent); }
  .badge.bad { color: var(--warn); border-color: var(--warn); }
  details { margin: 6px 0 12px; } summary { cursor: pointer; color: var(--accent); }
  ul.compact { margin: 4px 0 10px; padding-left: 20px; }
"""


def write_report(report_file: Path, out: Path | None = None) -> Path:
    data = json.loads(report_file.read_text(encoding="utf-8"))
    out = out or report_file.with_name(HTML_FILE)
    run_dir = report_file.parent
    profile_file = run_dir / "profile.json"
    profile = json.loads(profile_file.read_text(encoding="utf-8")) if profile_file.is_file() else None
    tex_file = run_dir / (data.get("final") or {}).get("file", "paper.tex")
    tex = tex_file.read_text(encoding="utf-8") if tex_file.is_file() else ""
    out.write_text(render_html(data, profile, tex), encoding="utf-8")
    return out


def _list(items) -> str:
    if not items:
        return '<p class="note">none</p>'
    if not isinstance(items, list):
        items = [items]
    return '<ul class="compact">' + "".join(f"<li>{esc(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))}</li>"
                                            for x in items) + "</ul>"


def _badge(outcome: str | None) -> str:
    if not outcome:
        return ""
    cls = "bad" if outcome.startswith("rejected") else "good"
    return f' <span class="badge {cls}">{esc(outcome.replace("_", " "))}</span>'


def render_html(data: dict, profile: dict | None = None, tex: str = "") -> str:
    b = Book()
    project = data.get("project") or {}
    title = "empirical-grunge" + (f" – {project.get('name', '')} / {project.get('run', '')}" if project else "")
    fin = data.get("final") or {}
    nc = (data.get("number_check") or {}).get("summary") or {}
    figs = data.get("figures") or []
    sub = []
    if data.get("research_question"):
        sub.append("Research question: <b>" + esc(data["research_question"]) + "</b>")
    sub.append(f"{len(data['data']['tables'])} tables · {sum(1 for f in figs if f.get('ok'))} figures · "
               f"final version {esc(fin.get('version'))}, reviewer score {esc(fin.get('score'))} / 10 · "
               f"{nc.get('not_found', 0)} of {nc.get('checked', 0)} numbers not found")

    # 1 study and data
    b.add(b.heading(1, "data", "Study and data"))
    if data.get("warnings"):
        b.add('<div class="alert"><b>Warnings</b><ul>' + "".join(f"<li>{esc(w)}</li>" for w in data["warnings"])
              + "</ul></div>")
    b.add(b.heading(2, "data-files", "Data files"))
    b.add('<table class="t"><tr><th>Id</th><th>File</th><th>Tables</th><th>SHA-256</th></tr>')
    for f in data["data"]["files"]:
        b.add(f"<tr><td>{esc(f['id'])}</td><td><a href=\"data/{esc(f['file'])}\">{esc(f['file'])}</a></td>"
              f"<td>{esc(', '.join(f.get('tables') or []) or ('unreadable: ' + str(f.get('error'))))}</td>"
              f"<td><code>{esc((f.get('sha256') or '')[:12])}</code></td></tr>")
    b.add("</table>")
    if data["data"].get("notes"):
        b.add("<p>Further material in data/: " + esc(", ".join(data["data"]["notes"])) + "</p>")
    b.add(f"<p>References available for citation: {esc(data.get('references', 0))}.</p>")
    if profile:
        b.add(b.heading(2, "profile", "Data profile (computed by the program)"))
        for t in profile.get("tables", []):
            b.add(b.heading(3, f"tab-{t['id']}", f"{t['id']}: {t['file']}" + (f" / {t['sheet']}" if t.get("sheet") else "")))
            b.add(f"<p>{t['rows']} rows × {t['columns_count']} columns. Loaded with <code>{esc(t['load'])}</code></p>")
            b.add('<table class="t"><tr><th>Column</th><th>Kind</th><th>n</th><th>missing</th><th>M</th><th>SD</th>'
                  '<th>Min</th><th>Mdn</th><th>Max</th><th>Levels</th></tr>')
            for c in t["columns"]:
                s = c.get("stats") or {}
                lv = "; ".join(f"{x['value']}: {x['n']}" for x in (c.get("levels") or [])[:8])
                b.add(f"<tr><td>{esc(c['name'])}</td><td>{esc(c['kind'])}</td><td class=n>{c['n']}</td>"
                      f"<td class=n>{c['missing']}</td>" + "".join(f"<td class=n>{esc(_f(s.get(k)))}</td>"
                                                                  for k in ("mean", "sd", "min", "median", "max"))
                      + f"<td>{esc(lv)}</td></tr>")
            b.add("</table>")
            if t.get("group_statistics"):
                b.add(f"<details><summary>{len(t['group_statistics'])} group statistics</summary>")
                for g in t["group_statistics"]:
                    b.add(f"<p><b>{esc(g['variable'])}</b> by <b>{esc(g['by'])}</b></p><table class=t>"
                          "<tr><th>Level</th><th>n</th><th>M</th><th>SD</th><th>Mdn</th></tr>"
                          + "".join(f"<tr><td>{esc(x['value'])}</td><td class=n>{x['n']}</td><td class=n>{_f(x['mean'])}</td>"
                                    f"<td class=n>{_f(x['sd'])}</td><td class=n>{_f(x['median'])}</td></tr>"
                                    for x in g["levels"]) + "</table>")
                b.add("</details>")

    # 2 outline
    out = data.get("outline") or {}
    b.add(b.heading(1, "outline", "Outline"))
    b.add(b.heading(2, "plotting-plan", "Plotting plan"))
    b.add('<table class="t"><tr><th>Figure</th><th>Title</th><th>Data source</th><th>Objective</th></tr>')
    for p in out.get("plotting_plan") or []:
        b.add(f"<tr><td>{esc(p.get('figure_id'))}</td><td>{esc(p.get('title'))}</td>"
              f"<td>{esc(json.dumps(p.get('data_source'), ensure_ascii=False))}</td><td>{esc(p.get('objective'))}</td></tr>")
    b.add("</table>")
    b.add(b.heading(2, "section-plan", "Section plan"))
    for sec in out.get("section_plan") or []:
        b.add(f"<p><b>{esc(sec.get('section_title'))}</b></p><ul class=compact>")
        for ss in sec.get("subsections") or []:
            cites = ", ".join(ss.get("citation_hints") or [])
            b.add(f"<li>{esc(ss.get('subsection_title'))}" + _list(ss.get("content_bullets"))
                  + (f"<span class=note>Citations: {esc(cites)}</span>" if cites else "") + "</li>")
        b.add("</ul>")

    # 3 figures
    b.add(b.heading(1, "figures", "Figures"))
    if not figs:
        b.add('<p class="note">No figures in this run.</p>')
    for f in figs:
        b.add(b.heading(2, f["id"], f"{f['title']}"))
        if f.get("ok"):
            b.add(f'<figure class="fig"><img src="{esc(f["file"])}" alt="{esc(f["title"])}">'
                  f"<figcaption>{esc(f.get('caption'))}</figcaption></figure>")
        else:
            b.add(f'<div class="alert"><b>Failed</b>: {esc(f.get("error"))}</div>')
        b.add(f"<p><b>Objective:</b> {esc(f.get('objective'))}<br><b>Code:</b> "
              f"<a href=\"{esc(f.get('code_file'))}\">{esc(f.get('code_file'))}</a></p>")
        for c in f.get("critic_history") or []:
            b.add(f"<p class=note>Critic round {c['round']}" + ("" if c.get("had_image") else " (without image)")
                  + f": {esc(c.get('suggestions'))}" + (f"<br>Code error: {esc(c['code_error'])}" if c.get("code_error") else "")
                  + "</p>")
        if f.get("description"):
            b.add(f"<details><summary>Final description</summary><pre class=src>{esc(f['description'])}</pre></details>")

    # 4 paper
    b.add(b.heading(1, "paper", "Paper"))
    links = [f'<a href="{esc(fin.get("file", "paper.tex"))}">{esc(fin.get("file", "paper.tex"))}</a>']
    if fin.get("pdf"):
        links.append(f'<a href="{esc(fin["pdf"])}">{esc(fin["pdf"])}</a>')
    comp = fin.get("compilation") or {}
    b.add(f"<p>Final version {esc(fin.get('version'))}: {' · '.join(links)}. {esc(comp.get('summary') or '')}</p>")
    if fin.get("unknown_keys"):
        b.add(f'<div class="alert"><b>Unknown citation keys</b>: {esc(", ".join(fin["unknown_keys"]))}</div>')
    if tex:
        b.add(f"<pre class=src>{_mark_numbers(tex, data)}</pre>")

    # 5 review
    b.add(b.heading(1, "review", "Review and refinement"))
    versions = data.get("versions") or []
    axes = [a for a in SCORE_AXES if any((v.get("review") or {}).get(a) is not None for v in versions)]
    if axes:
        b.add('<table class="t"><tr><th>Version</th><th>Step</th>' + "".join(f"<th>{a}</th>" for a in axes)
              + "<th>Numbers not found</th><th>Outcome</th></tr>")
        for v in versions:
            r = v.get("review") or {}
            ncv = v.get("number_check") or {}
            b.add(f"<tr><td><a href=\"{esc(v['file'])}\">{esc(v['version'])}</a></td><td>{esc(v['step'])}</td>"
                  + "".join(f"<td class=n>{esc(r.get(a, ''))}</td>" for a in axes)
                  + f"<td class=n>{esc(ncv.get('not_found', ''))}</td><td>{_badge(v.get('outcome'))}</td></tr>")
        b.add("</table>")
    for v in versions:
        b.add(b.heading(2, f"ver-{v['version']}", f"Version {v['version']} ({v['step']})"))
        b.add(f"<p>{_badge(v.get('outcome'))}</p>" if v.get("outcome") else "")
        if v.get("worklog"):
            b.add("<p><b>Worklog</b></p>" + "".join(f"<p class=note>{esc(k.replace('_', ' '))}</p>{_list(val)}"
                                                    for k, val in v["worklog"].items()) if isinstance(v["worklog"], dict)
                  else _list(v["worklog"]))
        r = v.get("review")
        if r:
            b.add(f"<p><b>Review</b> (Overall {esc(r.get('Overall'))}, decision {esc(r.get('Decision'))}): "
                  f"{esc(r.get('Summary'))}</p>")
            for key in ("Strengths", "Weaknesses", "Questions", "Limitations"):
                b.add(f"<p class=note>{key}</p>{_list(r.get(key))}")
        if v.get("compilation"):
            b.add(f"<p class=note>{esc(v['compilation'].get('summary'))}</p>")

    # 6 number check
    b.add(b.heading(1, "numbers", "Number check"))
    nums = (data.get("number_check") or {}).get("numbers") or []
    miss = [n for n in nums if not n["found"]]
    b.add(f"<p>The program found {nc.get('found', 0)} of {nc.get('checked', 0)} numbers of the final paper in "
          "experimental_log.md, idea.md, the data profile or the data. A number not found is not necessarily wrong "
          "(a difference, a test computed in the text, another rounding); check it.</p>")
    if miss:
        b.add('<table class="t"><tr><th>Number</th><th>Context</th></tr>' + "".join(
            f"<tr><td class='n miss'>{esc(n['number'])}</td><td>{esc(n['context'])}</td></tr>" for n in miss) + "</table>")
    found = [n for n in nums if n["found"]]
    if found:
        b.add(f"<details><summary>{len(found)} numbers found</summary><table class=t><tr><th>Number</th><th>Source</th>"
              "<th>Context</th></tr>" + "".join(f"<tr><td class=n>{esc(n['number'])}</td><td>{esc(n['source'])}</td>"
                                               f"<td>{esc(n['context'])}</td></tr>" for n in found) + "</table></details>")

    # 7 run information
    g = data.get("generator") or {}
    b.add(b.heading(1, "run", "Run information"))
    b.add('<table class="t"><tr><th>Role</th><th>Model</th></tr>' + "".join(
        f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in (g.get("models") or {}).items()) + "</table>")
    b.add('<table class="t"><tr><th>Setting</th><th>Value</th></tr>' + "".join(
        f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in (g.get("settings") or {}).items()) + "</table>")
    b.add(f"<p class=note>{esc(g.get('tool'))} {esc(g.get('version'))}, {esc(data.get('generated_at'))}; "
          f"configuration: {esc(', '.join(g.get('config_files') or []) or 'built-in defaults')}</p>")
    if comp.get("errors"):
        b.add("<p><b>LaTeX errors</b></p>" + _list(comp["errors"]))

    # 8 workflow
    b.add(b.heading(1, "workflow", "Workflow"))
    try:
        svg = (resources.files("empirical_grunge") / "data" / "workflow.svg").read_text(encoding="utf-8")
        b.add('<div style="overflow:auto">' + svg[svg.find("<svg"):] + "</div>")
    except (FileNotFoundError, OSError):
        b.add('<p class="note">docs/workflow.dot describes the workflow.</p>')
    return b.render(title, " · ".join(sub), CSS)


def _f(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v)


def _mark_numbers(tex: str, data: dict) -> str:
    """The LaTeX source with the numbers not found marked."""
    miss = {n["number"].rstrip("%") for n in (data.get("number_check") or {}).get("numbers", []) if not n["found"]}
    text = esc(tex)
    if not miss:
        return text
    import re

    pattern = re.compile(r"(?<![\w.,])(" + "|".join(re.escape(esc(m)) for m in sorted(miss, key=len, reverse=True))
                         + r")(?![\w])")
    return pattern.sub(lambda m: f'<span class="miss">{m.group(1)}</span>', text)
