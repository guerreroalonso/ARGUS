"""0.18.0 (ADR-027): numbers with a decimal point and thousands with commas. A decimal comma typed by a person is still
accepted ("0,5", "2,75"), but "1,000" could be one thousand or one: the fields refuse it and say why, instead of
reading 1.0 where an English reader meant 1000 (or the other way round)."""

from __future__ import annotations

import pytest

from argus.core.numfmt import AmbiguousNumber, ambiguous_comma, comma_number, fmt_count, fmt_int, plural


@pytest.mark.parametrize("text,expected", [
    ("0,5", "0.5"), ("2,75", "2.75"), ("0,500", "0.500"), ("1,0005", "1.0005"), ("-0,25", "-0.25"), ("1,5e3", "1.5e3"),
    (" 7,25 ", "7.25"), ("2.5", "2.5"), ("1000", "1000"), ("1,000.5", "1,000.5"), ("1,000,000", "1,000,000"),
])
def test_comma_number_turns_a_decimal_comma_into_a_point(text, expected):
    assert comma_number(text) == expected and not ambiguous_comma(text)


@pytest.mark.parametrize("text", ["1,000", "12,500", "-3,750", "+999,999", "1,000e3", "2,000D2"])
def test_one_comma_and_three_digits_is_ambiguous(text):
    with pytest.raises(AmbiguousNumber, match="ambiguous"):
        comma_number(text)
    assert ambiguous_comma(text)
    assert issubclass(AmbiguousNumber, ValueError)  # the fields already show a ValueError as the reason


def test_how_numbers_are_written():
    assert (fmt_int(259), fmt_int(2259), fmt_int(-12500)) == ("259", "2,259", "-12,500")
    assert fmt_int(1_000_000) == "1,000,000"
    assert fmt_count(43200) == "43,200"
    assert (plural(1, "body"), plural(2, "body"), plural(2259, "voxel")) == ("1 body", "2 bodies", "2,259 voxels")


def test_number_and_energy_fields():
    from argus.ui.source_panel import parse_energy, parse_number

    assert parse_number("0,5") == 0.5 and parse_number("1.5d3") == 1500.0 and parse_number("1000") == 1000.0
    with pytest.raises(ValueError, match="ambiguous"):
        parse_number("1,000")
    assert parse_energy("2,5 MeV") == 2.5e6 and parse_energy("661.657 keV") == pytest.approx(661657.0)
    with pytest.raises(ValueError, match="ambiguous"):
        parse_energy("1,000 keV")


def test_complex_geometry_tabs():
    from argus.pengeom.blocks import BlockError, parse_number

    assert parse_number("2,5") == 2.5 and parse_number("1.000,5") == 1000.5 and parse_number("1,000.5") == 1000.5
    with pytest.raises(BlockError, match="ambiguous"):
        parse_number("1,000", "X-SHIFT")


def test_values_of_a_campaign():
    from argus.penhan.batch import parse_values

    assert parse_values("0,5 1,5") == [0.5, 1.5] and parse_values("50,100,150") == [50.0, 100.0, 150.0]
    assert parse_values("1000 2000") == [1000.0, 2000.0]
    with pytest.raises(ValueError, match="ambiguous"):
        parse_values("1,000 2,000")


def test_energy_windows_of_the_spectrum_panel():
    from argus.ui.results.spectro_panel import parse_windows

    assert parse_windows("650-680; 30 40") == [(650.0, 680.0), (30.0, 40.0)]
    assert parse_windows("0,5-1,5") == [(0.5, 1.5)]
    assert parse_windows("1,000-1,200") == []  # ambiguous: not taken as 1.0-1.2


@pytest.mark.gui
def test_decimal_spin_box(qtbot):
    from PySide6.QtGui import QValidator

    from argus.ui.spinbox import DecimalSpinBox

    box = DecimalSpinBox()
    qtbot.addWidget(box)
    box.setDecimals(4)
    box.setRange(0, 1e6)
    box.setValue(3.0)
    assert box.validate("1,5", 0)[0] == QValidator.State.Acceptable and box.valueFromText("1,5") == 1.5
    assert box.validate("1,000", 0)[0] == QValidator.State.Intermediate  # one thousand or one?
    assert box.valueFromText("1,000") == 3.0  # not taken: it keeps its value
    assert box.validate("1000", 0)[0] == QValidator.State.Acceptable and box.valueFromText("1000") == 1000.0
