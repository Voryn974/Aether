"""Read explicit English nutrition label values into an editable local draft.

Rows and reference columns must agree. No nutrition database, model, file I/O
or unit inference from neighbouring rows is involved.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from fractions import Fraction

_NAMES = {"kcal": "calories", "protein": "protein", "carbs": "carbohydrate", "fat": "fat"}
_SIZE = re.compile(r"\b(?:serving|portion)\s*size\b\s*[:.-]?\s*", re.I)
_COUNT = r"(?:[0-9]{1,4} )?[0-9]{1,4}/[0-9]{1,4}|[0-9]{1,4}(?:[.,][0-9]{1,2})?"
_PACKAGE = r"(?:container|package|pack|box|bottle|bag|carton|can)"
_SERVINGS = re.compile(
    rf"\b(?:about\s+|approx\.?\s+)?(?P<before>{_COUNT})\s+(?:servings?|portions?)\s+per\s+{_PACKAGE}\b"
    rf"|\b(?:servings|portions)\s+per\s+{_PACKAGE}\s*[:.-]?\s*(?:about\s+|approx\.?\s+)?(?P<after>{_COUNT})\b"
    rf"|\b(?:contains|makes)\s+(?:about\s+)?(?P<contains>{_COUNT})\s+(?:servings|portions)\b",
    re.I,
)
_REFERENCE = re.compile(
    rf"\b(?:per|each)\s*(?P<label>serving|portion|{_PACKAGE}|[0-9]{{1,4}}(?:[.,][0-9]+)?\s*(?:ml|g))\b"
    r"(?:\s*\(\s*(?P<portion>[0-9]{1,4}(?:[.,][0-9]+)?\s*(?:ml|g))\s*\))?",
    re.I,
)
# Match sub-items as complete labels before looking for shorter terms like fat.
# Their amounts and daily percentages cannot supply a total.
_LABEL = re.compile(
    r"(?<![a-z])(?:"
    r"(?P<other>calories?\s+from\s+(?:saturated\s+)?fat|fat\s+calories?"
    r"|(?:saturates?|(?:poly|mono)?[ -]?unsaturates?)\b"
    r"|(?:sat\.?|saturated|(?:poly|mono)?[ -]?unsaturated|trans|added|reduced|low|from)\s*(?:fats?|fatty acids?)?"
    r"|(?:net|available)\s*carb(?:ohydrate)?s?|fat[- ]free|fatty\s+acids?"
    r"|of\s+which|(?:total\s+|added\s+)?sugars?|fi(?:ber|bre)s?|cholesterol|sodium|salt"
    r"|vitamin|calcium|iron|potassium|starch|polyols?|daily\s+value|reference\s+intake)"
    r"|(?P<kcal>calories?|energy)"
    r"|(?P<protein>proteins?)"
    r"|(?P<carbs>(?:total\s*)?carb(?:ohydrate)?s?)"
    r"|(?P<fat>(?:total\s*)?fat(?:s)?(?:\s*,\s*total)?)"
    r")(?![a-z])",
    re.I,
)
_FOOTER = re.compile(
    r"(?:\b(?:ingredients|allergens)\s*[:(]|\bbased on\b|\b(?:2,?000|8,?400)\s*"
    r"(?:calories?\s+a\s+day|calorie\s+diet|kj\s*/\s*2,?000\s*kcal)|\breference intake of\b)",
    re.I,
)
_SPELLING = re.compile(
    r"(?<![a-z])(?:t[o0]ta[il1]|ca[l1i][o0]r[il1]es|pr[o0]te[il1]n|carb[o0]hydrates?)(?![a-z])",
    re.I,
)
# Mixed OCR glyphs in a numeric field can be repaired with an explicit warning.
# A lone letter, e.g. "O g", has no definite numeric reading.
_NUMBER = re.compile(
    r"(?<![a-z0-9.,])(?P<bound>less than\s*|under\s*|[<>≤≥~±+-]\s*)?"
    r"(?P<amount>(?:[0-9oil]{1,3},[0-9]{3}|[0-9oil]+)(?:[.,][0-9oil]+)?|[.,][0-9]+)"
    r"\s*(?P<unit>k\s*ca[li1]s?|kj|calories?|cal|m?g|grams?|gms?|%|ml)?(?![a-z0-9])",
    re.I,
)
_KCAL = re.compile(r"\bk\s*ca[li1]s?\b", re.I)
_PAIR = re.compile(r"\b(kj|kcal)\s*/\s*(kj|kcal)\b", re.I)
_GRAMS = re.compile(r"^\s*[:(\[]?\s*(?:g|grams?)\b", re.I)
_CONTINUED = re.compile(r"^\s*[:|(*]?\s*(?:[<≤>~]?\s*[0-9.,]|[oOiIlL][0-9]|kcal\b)", re.I)
_STANDALONE = re.compile(r"^\s*[<(]?\s*[0-9oil.,]+\s*k\s*ca[li1]s?\b", re.I)
_CORRECTED = "Check the OCR corrections against the printed label."
_AMBIGUOUS = "Some rows have missing or conflicting columns. Check those values manually."
_LIMITED = "A limit such as <1 g needs manual review."
_KJ_ONLY = "Energy in kilojoules alone cannot fill the printed calorie value."


@dataclass
class _Row:
    key: str
    label: str
    value: str = ""


def _normalise(text: str, warn) -> list[str]:
    def repair(match):
        word = match[0].lower()
        if word.startswith("t"):
            fixed = "total"
        elif word.startswith("ca") and not word.startswith("carb"):
            fixed = "calories"
        elif word.startswith("p"):
            fixed = "protein"
        else:
            fixed = word.replace("0", "o")
        if fixed != word:
            warn(_CORRECTED)
            return fixed
        return match[0]

    # Separate the whole number from an adjacent vulgar fraction before NFKC.
    text = re.sub(r"(?<=[0-9])(?=[¼½¾⅓⅔⅛⅜⅝⅞])", " ", text)
    text = unicodedata.normalize("NFKC", text).replace("⁄", "/")
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    lines = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        line = re.sub(r"(?<=[0-9oOilIL])([gG])(?=[0-9]{1,3}\s*%)", r"\1 ", line)
        if lines and (
            (
                re.match(r"fat\b", line, re.I)
                and re.search(r"(?:saturated|trans|sat\.?)$", lines[-1], re.I)
            )
            or (
                re.match(r"(?:servings|portions)\s+per\b", line, re.I)
                and re.fullmatch(rf"(?:about )?(?:{_COUNT})", lines[-1], re.I)
            )
            or (
                re.fullmatch(rf"(?:about )?(?:{_COUNT})", line, re.I)
                and re.search(rf"(?:servings|portions)\s+per\s+{_PACKAGE}:?$", lines[-1], re.I)
            )
        ):
            line = lines.pop() + " " + line
        if _FOOTER.search(line):
            line = _FOOTER.split(line, maxsplit=1)[0]
        if line:
            lines.append(_SPELLING.sub(repair, line))
    return lines


def _metadata(lines: list[str], warn) -> tuple[str, float | None]:
    servings, portions = set(), set()

    def count(match):
        raw = next(part for part in match.groups() if part)
        try:
            n = sum(Fraction(part.replace(",", ".")) for part in raw.split())
        except (ValueError, ZeroDivisionError):
            n = 0
        if 0 < n <= 10000:
            servings.add(float(n))
        return " "

    for i, line in enumerate(lines):
        line = _SERVINGS.sub(count, line)
        line = re.sub(rf"(?:servings|portions)\s+per\s+{_PACKAGE}\b", " ", line, flags=re.I)
        lines[i] = line
        size = _SIZE.search(line)
        if not size:
            continue
        tail = line[size.end() :]
        if not tail and i + 1 < len(lines) and _CONTINUED.search(lines[i + 1]):
            tail = lines[i + 1]
        tail = re.split(
            r"\b(?:amount|per serving|calories|energy|total|protein|%|nutrition)\b", tail, 1, re.I
        )[0]
        portion = tail.strip(" :|*.,")
        if 0 < len(portion) <= 120 and not re.search(r"[<>{}=\x00-\x1f]", portion):
            portions.add(portion)
    if len(servings) > 1 or len(portions) > 1:
        warn("Conflicting serving information needs manual review.")
    return (
        next(iter(portions)) if len(portions) == 1 else "",
        next(iter(servings)) if len(servings) == 1 else None,
    )


def _references(lines: list[str], serving: str, warn):
    columns = []
    seen_data = False
    conflict = False
    for i, line in enumerate(lines):
        # Common UK headers omit "per" after "Typical values".
        line = re.sub(
            r"^(?:typical values|nutrition(?:al)? information)\s+(?=100\s*(?:g|ml)\b)",
            "per ",
            line,
            flags=re.I,
        )
        if not seen_data:
            line = re.sub(r"^100\s*(g|ml)\b", r"per 100 \1", line, flags=re.I)
        found = []
        for match in _REFERENCE.finditer(line):
            raw = match["label"].lower().replace(" ", "").replace(",", ".")
            if raw in {"100g", "100ml"}:
                ref = raw
            elif raw in {"portion", "serving"} or raw[0].isdigit():
                ref = "serving"
                if not serving and (match["portion"] or raw[0].isdigit()):
                    serving = match["portion"] or match["label"]
            else:
                ref = "container"
            found.append(ref)
        if found:
            if seen_data and any(c not in columns for c in found):
                conflict = True
            if len(found) > 1:
                if len(set(found)) != len(found):
                    conflict = True
                if not seen_data:
                    columns = found
            elif found[0] not in columns:
                columns.append(found[0])
        lines[i] = _REFERENCE.sub(" ", line)
        if any(m.lastgroup != "other" for m in _LABEL.finditer(lines[i])):
            seen_data = True

    if not columns:
        columns = ["serving"]
    basis = next((c for c in ("serving", "100g", "100ml") if c in columns), "serving")
    if conflict or basis not in columns or {"100g", "100ml"}.issubset(columns):
        warn("The reference portions are unclear. Scan or paste one column at a time.")
        return basis, "", 0, 0
    if len(columns) > 1:
        warn(
            "Multiple columns detected. Check the selected "
            + {"serving": "serving", "100g": "100 g", "100ml": "100 ml"}[basis]
            + " column."
        )
    if basis != "serving":
        serving = "100 " + basis[3:]
    return basis, serving, len(columns), columns.index(basis)


def _rows(lines: list[str]) -> list[_Row]:
    result = []
    pending = None
    for line in lines:
        labels = list(_LABEL.finditer(line))
        if not labels:
            if pending and _CONTINUED.search(line):
                pending.value += " " + line
            elif _STANDALONE.match(line) or _KCAL.match(line):
                pending = _Row("kcal", "energy", line)
                result.append(pending)
            else:
                pending = None
            continue
        for i, label in enumerate(labels):
            pending = None
            key = label.lastgroup
            if key == "other":
                continue
            end = labels[i + 1].start() if i + 1 < len(labels) else len(line)
            value = line[label.end() : end]
            # "200 Calories" is common on a single-serve pack.
            if (
                key == "kcal"
                and not value.strip()
                and not i
                and re.fullmatch(r"[\s0-9.,]+", line[: label.start()])
            ):
                value = line[: label.start()]
            pending = _Row(key, label[0].lower(), value)
            result.append(pending)
    return result


def _number(match, warn):
    if match["bound"]:
        warn(_LIMITED)
        return None
    raw = match["amount"].lower()
    if len(raw) > 12 or not re.search(r"[0-9]", raw):
        return None
    if re.search("[oil]", raw):
        raw = raw.translate(str.maketrans({"o": "0", "i": "1", "l": "1"}))
        warn(_CORRECTED)
    if re.fullmatch(r"[0-9]{1,3},[0-9]{3}(?:\.[0-9]+)?", raw):
        raw = raw.replace(",", "")
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


def _candidates(row: _Row, warn) -> list[float | None]:
    value = row.value.strip()
    if re.search(r"[0-9]\s*(?:-|to)\s*[0-9]|\b(?:up to|at least|at most|more than)\b", value, re.I):
        warn(_LIMITED)
        return [None]
    if row.key != "kcal" and re.search(r"[0-9]\s*/\s*[0-9]", value):
        return [None]
    pairs = _PAIR.search(value)
    if pairs:
        value = _PAIR.sub(" ", value)
    measured = []
    bare = []
    has_kj = False
    for m in _NUMBER.finditer(value):
        unit = (m["unit"] or "").lower().replace(" ", "")
        if unit == "%":
            continue
        if not unit:
            bare.append(m)
        elif row.key == "kcal" and unit == "kj":
            has_kj = True
        elif row.key == "kcal" and (unit.startswith("kca") or unit.startswith("cal")):
            measured.append(m)
            if unit in ("kca1", "kcai"):
                warn(_CORRECTED)
        elif row.key != "kcal" and unit in ("g", "gram", "grams", "gm", "gms"):
            measured.append(m)
    if not measured:
        if row.key == "kcal":
            if pairs and pairs[1].lower() != pairs[2].lower() and len(bare) % 2 == 0:
                measured = bare[int(pairs[1].lower() == "kj") :: 2]
            elif has_kj or re.search(r"\bkj\b", value, re.I):
                warn(_KJ_ONLY)
            elif row.label.startswith("cal") or _KCAL.search(value):
                measured = bare
        elif _GRAMS.match(value):
            measured = bare
    return [_number(m, warn) for m in measured]


def parse_label(text: str) -> dict:
    """Extract one basis for review. Missing, limited or ambiguous values are None."""
    if not isinstance(text, str) or len(text) > 16000:
        raise ValueError("Enter up to 16,000 characters of nutrition label text.")
    warnings = []

    def warn(message):
        if message not in warnings:
            warnings.append(message)

    lines = _normalise(text, warn)
    serving, servings = _metadata(lines, warn)
    basis, serving, width, position = _references(lines, serving, warn)
    result = dict.fromkeys(_NAMES)
    if width:
        rows = _rows(lines)
        for key in _NAMES:
            matches = [row for row in rows if row.key == key]
            explicit = [row for row in matches if "total" in row.label]
            readings = set()
            for row in explicit or matches:
                values = _candidates(row, warn)
                if not values:
                    continue
                if len(values) != width:
                    warn(_AMBIGUOUS)
                    readings.add(None)
                else:
                    readings.add(values[position])
            if len(readings) > 1:
                warn(_AMBIGUOUS)
            elif readings and None not in readings:
                number = readings.pop()
                max_value = 100000 if key == "kcal" else 10000
                if basis == "100g":
                    max_value = 1000 if key == "kcal" else 100
                if number > max_value:
                    warn("An unusually large reading needs manual review.")
                elif key == "kcal":
                    result[key] = int(number + 0.5)
                    if not number.is_integer():
                        warn("Calories were rounded to a whole number.")
                else:
                    result[key] = number
    missing = [_NAMES[key] for key in _NAMES if result[key] is None]
    if missing:
        warn("Missing or unclear values for " + ", ".join(missing) + ".")
    if not serving and width:
        warn("Confirm the serving size on the package.")
    result.update(serving=serving, servings=servings, basis=basis, warnings=warnings)
    return result
