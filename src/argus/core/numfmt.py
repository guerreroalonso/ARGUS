"""Numbers in interface texts, written the English way (0.18.0, ADR-027).

* Integers: thousands separated by commas from four digits on ("2,259", "43,200", "1,000,000"), as the penhan and
  PENELOPE manuals write them ("NBE ≤ 1,000", "8,570 showers per second").
* Reals: decimal point ("0.5 cm").
"""

from __future__ import annotations

import math
import re


def fmt_int(n: int | float) -> str:
    """259, 2,259, 43,200, -12,500."""
    return f"{int(n):,}"


def fmt_num(v: float, digits: int = 4) -> str:
    """A real with ``digits`` significant figures ("0.5", "1.234e-05")."""
    if not math.isfinite(v):
        return str(v)
    return f"{v:.{digits}g}"


def fmt_count(n: float) -> str:
    """A number of showers or primary particles: an integer with its thousands up to a thousand million ("200,000",
    "1,500"); beyond that, short scientific notation ("2e9", "1.5e10"), as it is written in the .in."""
    v = float(n)
    if not math.isfinite(v):
        return str(v)
    if abs(v) < 1e9:
        return fmt_int(round(v)) if abs(v - round(v)) < 1e-6 * max(abs(v), 1.0) else fmt_num(v, 6)
    m, e = f"{v:.3g}".split("e")
    return f"{m}e{int(e)}"


def fmt_energy(v: float, digits: int = 6) -> str:
    """An energy in eV with the unit that suits it ("1.5 MeV", "661.657 keV", "50 eV")."""
    a = abs(v)
    for factor, unit in ((1e9, "GeV"), (1e6, "MeV"), (1e3, "keV")):
        if a >= factor:
            return f"{fmt_num(v / factor, digits)} {unit}"
    return f"{fmt_num(v, digits)} eV"


def lower_first(text: str) -> str:
    """To continue a sentence: "Material" → "material"; an acronym stays ("CT (voxels)", "ENDF data")."""
    return text[:1].lower() + text[1:] if len(text) > 1 and text[1:2].islower() else text


def plural_word(n: float, one: str, many: str | None = None) -> str:
    """The word alone, singular or plural: shower/showers, body/bodies, batch/batches."""
    if abs(n) == 1:
        return one
    if many is not None:
        return many
    if one.endswith("y") and one[-2:-1] not in "aeiou":
        return one[:-1] + "ies"
    if one.endswith(("s", "x", "z", "ch", "sh")):
        return one + "es"
    return one + "s"


def plural(n: int, one: str, many: str | None = None) -> str:
    """For example 1 shower, 2 showers, 1 body, 3 bodies (``many`` when the English rule does not give it)."""
    return f"{fmt_int(n)} {plural_word(int(n), one, many)}"


# One comma followed by exactly three digits, no point: "1,000", "12,500", "-3,750" (not "0,500" nor "2,75").
_COMMA_THOUSANDS = re.compile(r"[-+]?[1-9]\d{0,2},\d{3}")


class AmbiguousNumber(ValueError):
    """A typed number that could be read two ways ("1,000": one thousand, or one with a decimal comma)."""


def comma_number(text: str) -> str:
    """A number typed by a person, with its decimal comma ("0,5", "2,75e3") turned into a point.

    Since 0.18.0 ARGUS writes thousands with commas ("1,000") and still accepts the decimal comma that people used
    before: one comma followed by exactly three digits ("1,000", "12,500") could be either, and
    :class:`AmbiguousNumber` asks for it without doubt. Text without exactly one comma, or with a point too, is
    returned as it is (stripped).
    """
    t = text.strip()
    if t.count(",") != 1 or "." in t:
        return t
    mant = re.split(r"[eEdD]", t, maxsplit=1)[0]
    if _COMMA_THOUSANDS.fullmatch(mant):
        raise AmbiguousNumber(f"“{t}” is ambiguous ({mant.replace(',', '')} or {mant.replace(',', '.')}?): write it "
                              "without the comma, or with a decimal point")
    return t.replace(",", ".")


def ambiguous_comma(text: str) -> bool:
    """Whether :func:`comma_number` would refuse ``text`` as ambiguous."""
    try:
        comma_number(text)
    except AmbiguousNumber:
        return True
    return False


__all__ = ["AmbiguousNumber", "ambiguous_comma", "comma_number", "fmt_count", "fmt_energy", "fmt_int", "fmt_num",
           "lower_first", "plural", "plural_word"]
