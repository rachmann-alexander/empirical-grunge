"""Step 1: read the data files and describe them with numbers the program computes itself.

Every data file keeps its number (D01, D02 ...) for good (.cache/data_ids.json). A file with several
tables (Excel sheets) gives one table per sheet: D01-1, D01-2 ... The profile holds per table the size,
per column type, missing values and descriptive statistics, frequencies of categorical columns and
group statistics (numeric columns by categorical columns with few levels).

The profile serves three purposes: the LLMs read it instead of the raw data (PaperOrchestra's
experimental_log.md plays the same part), the number check (check.py) compares the numbers of the
paper with it, and the plotting code learns from it how to load each table.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .project import CACHE_DIR

IDS_FILE = "data_ids.json"


@dataclass
class Table:
    id: str
    file: str  # file name in data/
    sheet: str | None
    df: pd.DataFrame

    def load_code(self, folder: str = "data") -> str:
        """Python that loads this table in the plotting code (run folder is the working directory)."""
        path = f"{folder}/{self.file}"
        suffix = Path(self.file).suffix.lower()
        if suffix in (".xlsx", ".xlsm"):
            return f"pd.read_excel({path!r}, sheet_name={self.sheet!r})"
        if suffix == ".tsv":
            return f"pd.read_csv({path!r}, sep='\\t')"
        if suffix == ".jsonl":
            return f"pd.read_json({path!r}, lines=True)"
        if suffix == ".json":
            return f"pd.json_normalize(json.load(open({path!r}, encoding='utf-8')))"
        return f"pd.read_csv({path!r}, sep=None, engine='python')"


class DataError(ValueError):
    pass


def data_ids(project: Path | None, files: list[Path]) -> dict[str, str]:
    """File name -> D01 ...; new files get the next free number, known files keep theirs."""
    path = project / CACHE_DIR / IDS_FILE if project else None
    ids: dict[str, str] = {}
    if path and path.is_file():
        try:
            ids = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            ids = {}
    used = {int(v[1:]) for v in ids.values() if v[1:].isdigit()}
    for f in files:
        if f.name not in ids:
            n = max(used, default=0) + 1
            used.add(n)
            ids[f.name] = f"D{n:02d}"
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ids, ensure_ascii=False, indent=1), encoding="utf-8")
    return {f.name: ids[f.name] for f in files}


def read_tables(path: Path, file_id: str, all_sheets: bool = True) -> list[Table]:
    suffix = path.suffix.lower()
    try:
        if suffix in (".xlsx", ".xlsm"):
            sheets = pd.read_excel(path, sheet_name=None if all_sheets else 0)
            if isinstance(sheets, pd.DataFrame):
                sheets = {pd.ExcelFile(path).sheet_names[0]: sheets}
            sheets = {k: v for k, v in sheets.items() if not v.empty}
            if len(sheets) == 1:
                (name, df), = sheets.items()
                return [Table(file_id, path.name, name, df)]
            return [Table(f"{file_id}-{i}", path.name, name, df) for i, (name, df) in enumerate(sheets.items(), 1)]
        if suffix == ".tsv":
            df = pd.read_csv(path, sep="\t")
        elif suffix == ".jsonl":
            df = pd.read_json(path, lines=True)
        elif suffix == ".json":
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):  # {"rows": [...]} or a single record
                lists = [v for v in raw.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
                raw = lists[0] if len(lists) == 1 else [raw]
            if not isinstance(raw, list):
                raise DataError("JSON is neither a list of records nor an object with one such list")
            df = pd.json_normalize(raw)
        else:
            df = pd.read_csv(path, sep=None, engine="python")
    except DataError:
        raise
    except Exception as e:  # pandas raises many kinds
        raise DataError(f"{path.name}: cannot be read as a table ({type(e).__name__}: {e})") from e
    return [Table(file_id, path.name, None, df)]


def _num(x) -> float | int | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    if v.is_integer() and abs(v) < 1e15:
        return int(v)
    return round(v, 6)


def _is_numeric(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def profile_table(t: Table, max_levels: int = 10) -> dict:
    df = t.df
    columns = []
    for name in df.columns:
        s = df[name]
        col = {"name": str(name), "dtype": str(s.dtype), "n": int(s.notna().sum()), "missing": int(s.isna().sum()),
               "unique": int(s.nunique(dropna=True))}
        if _is_numeric(s) and s.notna().any():
            d = s.describe()
            col["kind"] = "numeric"
            col["stats"] = {"mean": _num(d["mean"]), "sd": _num(d.get("std")), "min": _num(d["min"]),
                            "q1": _num(d["25%"]), "median": _num(d["50%"]), "q3": _num(d["75%"]),
                            "max": _num(d["max"]), "sum": _num(s.sum())}
        else:
            col["kind"] = "categorical" if col["unique"] <= max(max_levels, 20) else "text"
            if col["kind"] == "categorical":
                counts = s.value_counts(dropna=True)
                total = int(counts.sum()) or 1
                col["levels"] = [{"value": str(k), "n": int(v), "percent": _num(round(100 * v / total, 2))}
                                 for k, v in counts.items()]
        columns.append(col)

    groups = []
    numeric = [c["name"] for c in columns if c["kind"] == "numeric"]
    group_cols = [c["name"] for c in columns if c.get("levels") and 2 <= c["unique"] <= max_levels]
    for g in group_cols:
        for v in numeric:
            if v == g:
                continue
            key = df[g].astype(str).where(df[g].notna())
            agg = df.groupby(key)[_col(df, v)].agg(["count", "mean", "std", "median", "min", "max"])
            groups.append({"by": g, "variable": v, "levels": [
                {"value": str(level), "n": int(row["count"]), "mean": _num(row["mean"]), "sd": _num(row["std"]),
                 "median": _num(row["median"]), "min": _num(row["min"]), "max": _num(row["max"])}
                for level, row in agg.iterrows()]})
    return {"id": t.id, "file": t.file, "sheet": t.sheet, "rows": int(len(df)), "columns_count": int(df.shape[1]),
            "columns": columns, "group_statistics": groups, "load": t.load_code()}


def _col(df: pd.DataFrame, name: str):
    for c in df.columns:
        if str(c) == name:
            return c
    return name


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_profile(project: Path | None, files: list[Path], notes: list[Path] | None = None,
                  max_levels: int = 10, all_sheets: bool = True) -> tuple[dict, list[Table]]:
    """profile.json and the tables. Files that cannot be read become warnings."""
    ids = data_ids(project, files)
    tables: list[Table] = []
    out_files, warnings = [], []
    for f in files:
        try:
            ts = read_tables(f, ids[f.name], all_sheets)
        except DataError as e:
            warnings.append(f"{ids[f.name]} {e}")
            out_files.append({"id": ids[f.name], "file": f.name, "sha256": sha256(f), "readable": False,
                              "error": str(e), "tables": []})
            continue
        tables += ts
        out_files.append({"id": ids[f.name], "file": f.name, "sha256": sha256(f), "readable": True,
                          "tables": [t.id for t in ts]})
    profile = {
        "files": out_files,
        "tables": [profile_table(t, max_levels) for t in tables],
        "notes": [{"file": n.name, "chars": len(n.read_text(encoding="utf-8", errors="replace"))}
                  for n in (notes or [])],
        "warnings": warnings,
    }
    return profile, tables


# ---------------------------------------------------------------- text for the prompts

def _fmt(v) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.4g}" if abs(v) >= 1e-3 or v == 0 else f"{v:.3e}"
    return str(v)


def profile_markdown(profile: dict, tables: list[Table] | None = None, max_rows_inline: int = 0,
                     max_chars: int = 0) -> str:
    """The data profile as Markdown for the prompts; small tables in full as CSV."""
    by_id = {t.id: t for t in tables or []}
    out = []
    for p in profile["tables"]:
        where = f"{p['file']}" + (f", sheet {p['sheet']!r}" if p["sheet"] else "")
        out.append(f"## Table {p['id']} ({where}): {p['rows']} rows x {p['columns_count']} columns")
        out.append(f"Load in Python: `{p['load']}`")
        out.append("| column | type | n | missing | statistics |")
        out.append("|---|---|---|---|---|")
        for c in p["columns"]:
            if c["kind"] == "numeric":
                s = c["stats"]
                stat = (f"mean {_fmt(s['mean'])}, sd {_fmt(s['sd'])}, min {_fmt(s['min'])}, q1 {_fmt(s['q1'])}, "
                        f"median {_fmt(s['median'])}, q3 {_fmt(s['q3'])}, max {_fmt(s['max'])}")
            elif c.get("levels"):
                stat = "; ".join(f"{lv['value']}: {lv['n']} ({_fmt(lv['percent'])} %)" for lv in c["levels"][:20])
            else:
                stat = f"{c['unique']} different values (free text or identifier)"
            out.append(f"| {c['name']} | {c['kind']} | {c['n']} | {c['missing']} | {stat} |")
        for g in p["group_statistics"]:
            out.append(f"\n{g['variable']} by {g['by']}:")
            for lv in g["levels"]:
                out.append(f"- {lv['value']}: n {lv['n']}, mean {_fmt(lv['mean'])}, sd {_fmt(lv['sd'])}, "
                           f"median {_fmt(lv['median'])}, min {_fmt(lv['min'])}, max {_fmt(lv['max'])}")
        t = by_id.get(p["id"])
        if t is not None and 0 < len(t.df) <= max_rows_inline:
            out.append(f"\nAll rows of {p['id']} (CSV):\n```csv\n{t.df.to_csv(index=False).strip()}\n```")
        out.append("")
    for f in profile["files"]:
        if not f["readable"]:
            out.append(f"(File {f['id']} {f['file']} could not be read: {f['error']})")
    text = "\n".join(out).strip() or "(no data files)"
    if max_chars and len(text) > max_chars:
        text = text[:max_chars] + "\n[... profile cut off; see the data files ...]"
    return text


def number_pool(profile: dict, tables: list[Table], limit: int = 2_000_000) -> dict[str, list[float]]:
    """All numbers the data supply: profile values and numeric cells. Source name -> values."""
    prof: list[float] = []

    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            prof.append(float(x))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            try:
                prof.append(float(x))
            except ValueError:
                pass

    walk(profile["tables"])
    cells: list[float] = []
    for t in tables:
        num = t.df.select_dtypes(include="number")
        vals = num.to_numpy().ravel()
        for v in vals[: max(0, limit - len(cells))]:
            if v == v:  # not NaN
                cells.append(float(v))
    return {"profile": prof, "data": cells}
