"""Number check: every number in the paper must come from the materials.

synthesis-grunge checks each quote against the PDF text. Here the program checks each number of the
paper against the numbers the materials supply: experimental_log.md, idea.md, the notes in data/,
the data profile (computed by the program) and the numeric cells of the data files.

A number of the paper with d decimals counts as found if some value of the materials rounds to it at
d decimals (0.4567 in the data supports 0.46 and 0.5 in the text). Percentages also match the share
(45 % matches 0.45). The sign is ignored, since a text writes "fell by 0.3" for a change of -0.3.
Numbers the program cannot find are not necessarily wrong (differences, effect sizes, tests computed
in the text): the reviewer and you check them. Nothing in this module asks a model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LATEX_DROP = [
    r"\\(?:label|ref|cref|Cref|eqref|autoref|pageref|cite[a-zA-Z]*|input|include|bibliography(?:style)?|"
    r"url|usepackage|documentclass|setlength|addtolength|setcounter|newcommand|renewcommand)\*?"
    r"(?:\[[^\]]*\])*\{[^}]*\}",
    r"\\href\{[^}]*\}",
    r"\\includegraphics(?:\[[^\]]*\])?\{[^}]*\}",
    r"\\(?:v|h)space\*?\{[^}]*\}",
    r"\\begin\{(?:tabular|tabularx|array)\*?\}(?:\{[^}]*\})?\{[^}]*\}",
    r"\\begin\{[a-zA-Z*]+\}\[[^\]]*\]",
    r"\\(?:multicolumn|multirow)\{[^}]*\}\{[^}]*\}",
    r"\\(?:cmidrule|cline)(?:\([^)]*\))?\{[^}]*\}",
    r"-?\d*\.?\d+\s*\\(?:linewidth|textwidth|columnwidth|textheight|hsize)",
    r"-?\d*\.?\d+(?:pt|em|ex|cm|mm|in|bp)\b",
    r"\\\\\[[^\]]*\]",
    r"\[(?:h|t|b|p|H|!)+\]",
    r"(?:width|height|scale|trim)\s*=\s*[^,\]}]*",
]

# numbers that name a part of the paper or a hypothesis, not a result
REFERENCE_WORDS = (r"(?:Table|Tab\.|Figure|Fig\.|Section|Sec\.|Chapter|Appendix|Eq\.|Equation|Hypothesis|Study|"
                   r"Experiment|Step|Phase|Wave|Item|Model|Tabelle|Abbildung|Abb\.|Kapitel|Abschnitt|Anhang|"
                   r"Hypothese|Studie|Schritt|Welle)")
REF_RE = re.compile(REFERENCE_WORDS + r"[~\s]*$")
CODE_RE = re.compile(r"(?:\b(?:H|RQ|FF|S|D|T|Q|K)\d+[a-z]?\b)")  # H1, RQ2, D01 ...

NUMBER_RE = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[,.\u202f\u2009 ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?|[.,]\d+)(?![\w])")
PERCENT_RE = re.compile(r"^\s*(?:\\?%|\\,\\%|~?\\%|\s*percent|\s*per cent|\s*Prozent|\s*v\.\s*H\.)")


def body_of(tex: str) -> str:
    m = re.search(r"\\begin\{document\}(.*?)(?:\\end\{document\}|$)", tex, re.S)
    body = m.group(1) if m else tex
    body = re.split(r"\\bibliography\{|\\begin\{thebibliography\}", body)[0]
    return body


def clean_latex(tex: str) -> str:
    text = re.sub(r"(?<!\\)%.*", "", tex)  # comments
    for pattern in LATEX_DROP:
        text = re.sub(pattern, " ", text)
    return text


def parse_number(token: str, decimal_comma: bool) -> tuple[float, int] | None:
    """'1,234.5' -> (1234.5, 1); '3,45' with decimal comma -> (3.45, 2). Returns value and decimals."""
    t = token.replace("\u202f", "").replace("\u2009", "").replace(" ", "")
    if "," in t and "." in t:
        dec = "," if t.rfind(",") > t.rfind(".") else "."
    elif "," in t:
        parts = t.split(",")
        thousands = len(parts) > 2 or (len(parts[-1]) == 3 and parts[0] not in ("", "0") and not decimal_comma)
        dec = None if thousands else ","
    elif "." in t:
        parts = t.split(".")
        thousands = len(parts) > 2 or (decimal_comma and len(parts[-1]) == 3 and parts[0] not in ("", "0"))
        dec = None if thousands else "."
    else:
        dec = None
    if dec is None:
        digits = re.sub(r"[.,]", "", t)
        return (float(digits), 0) if digits else None
    whole, _, frac = t.rpartition(dec)
    whole = re.sub(r"[.,]", "", whole) or "0"
    try:
        return float(f"{whole}.{frac}"), len(frac)
    except ValueError:
        return None


@dataclass
class Index:
    """Rounded values of one source, per number of decimals, for fast lookups."""
    name: str
    keys: dict[int, set[int]]

    @classmethod
    def build(cls, name: str, values, max_decimals: int = 4) -> "Index":
        keys: dict[int, set[int]] = {d: set() for d in range(max_decimals + 1)}
        for v in values:
            a = abs(float(v))
            if a != a or a == float("inf") or a > 1e15:
                continue
            for d in keys:
                keys[d].add(round(a * 10 ** d + 1e-9))
        return cls(name, keys)

    def has(self, value: float, decimals: int) -> bool:
        d = min(decimals, max(self.keys))
        return round(abs(value) * 10 ** d + 1e-9) in self.keys[d] and decimals <= max(self.keys)


def numbers_in_text(text: str) -> list[float]:
    """Numbers of a material text (log, idea, notes); every reading of a token counts."""
    out = []
    for m in NUMBER_RE.finditer(text):
        for dc in (False, True):
            p = parse_number(m.group(0), dc)
            if p:
                out.append(p[0])
                after = text[m.end():m.end() + 12]
                if PERCENT_RE.match(after):
                    out.append(p[0] / 100)
    return out


def build_indexes(materials: dict[str, str], pool: dict[str, list[float]]) -> list[Index]:
    """materials: name -> text (experimental_log.md ...); pool: name -> values (profile, data)."""
    out = [Index.build(name, numbers_in_text(text)) for name, text in materials.items() if text]
    out += [Index.build(name, values) for name, values in pool.items() if values]
    return out


def check_numbers(tex: str, indexes: list[Index], decimal_comma: bool = False, ignore_below: int = 10,
                  ignore_years: bool = True) -> dict:
    """Finds the numbers in the body of the paper and looks each up in the materials."""
    text = clean_latex(body_of(tex))
    items = []
    for m in NUMBER_RE.finditer(text):
        token = m.group(0).strip()
        before = text[max(0, m.start() - 24):m.start()]
        if REF_RE.search(before) or CODE_RE.search(text[max(0, m.start() - 3):m.end() + 1]):
            continue
        if re.search(r"\\[a-zA-Z]+$", before):  # part of a command such as \section2 or \num
            pass
        parsed = parse_number(token, decimal_comma)
        if not parsed:
            continue
        value, decimals = parsed
        if decimals == 0 and abs(value) < ignore_below:
            continue
        if ignore_years and decimals == 0 and 1900 <= value <= 2100:
            continue
        after = text[m.end():m.end() + 14]
        percent = bool(PERCENT_RE.match(after))
        source = None
        for ix in indexes:
            if ix.has(value, decimals):
                source = ix.name
                break
            if percent and (ix.has(value / 100, decimals + 2)):
                source = ix.name
                break
        ctx = " ".join(text[max(0, m.start() - 70):m.end() + 50].split())
        items.append({"number": token + ("%" if percent else ""), "value": value, "decimals": decimals,
                      "found": source is not None, "source": source, "context": ctx})
    found = sum(1 for i in items if i["found"])
    return {"numbers": items, "summary": {"checked": len(items), "found": found, "not_found": len(items) - found}}


def decimal_comma_for(language: str) -> bool:
    """Languages that write 3,5 for three and a half."""
    lang = language.lower()
    return any(x in lang for x in ("german", "deutsch", "french", "français", "spanish", "español", "italian",
                                   "dutch", "nederlands", "portuguese", "polish", "russian", "turkish"))
