"""The text of the .in in the “.in” tab: one line per record, with its number, the keywords in color, the lines with
problems and the lines changed since it was saved marked, and the lines of the chosen section highlighted.

It is read-only except while “Edit the text” is on: then the .in is written freely (as in any text editor) and, when
it is applied, the text written becomes the .in (one undo step).
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QBrush, QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from ...penhan.inputfile import format_line
from ...penhan.keywords import SPEC
from ..complex_geo.text_view import ERROR_BG, GeoTextView

MODIFIED_BG = "#fff7d6"  # changed and not saved (as in the “.in text” panel)
SECTION_BG = "#dcebf7"  # the lines of the chosen section
CURRENT_BG = "#c6dcef"  # the line whose help is shown
WARNING_BG = "#fdf0d5"


def changed_lines(before: list[str], after: list[str]) -> set[int]:
    """The lines of ``after`` that are not in ``before`` (changed or new)."""
    import difflib

    out: set[int] = set()
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            out.update(range(j1, j2))
    return out


class InHighlighter(QSyntaxHighlighter):
    """Keywords (columns 1 to 6) in blue, comment lines and the comments in brackets in grey, and a keyword that
    penhmain does not know underlined in red."""

    def __init__(self, document):
        super().__init__(document)
        self.kw = QTextCharFormat()
        self.kw.setForeground(QBrush(QColor("#1f4e8c")))
        self.kw.setFontWeight(QFont.Weight.Bold)
        self.bad = QTextCharFormat()
        self.bad.setForeground(QBrush(QColor("#b42318")))
        self.bad.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
        self.bad.setUnderlineColor(QColor("#b42318"))
        self.comment = QTextCharFormat()
        self.comment.setForeground(QBrush(QColor("#7a808c")))
        self.note = QTextCharFormat()
        self.note.setForeground(QBrush(QColor("#8a8f99")))
        self.note.setFontItalic(True)

    def highlightBlock(self, text: str) -> None:
        if not text.strip():
            return
        kw = text[:6]
        if not kw.strip():
            self.setFormat(0, len(text), self.comment)
            return
        if kw.ljust(6) in SPEC and (len(text) <= 6 or text[6] == " "):
            self.setFormat(0, min(6, len(text)), self.kw)
        else:
            self.setFormat(0, min(6, len(text)), self.bad)
        if kw.strip() == "TITLE":
            return
        i = text.find("[", 7)
        if i > 0:
            self.setFormat(i, len(text) - i, self.note)


class InTextView(GeoTextView):
    """The .in, numbered, with its marks (see the module)."""

    cursorLineChanged = Signal(int)  # the line of the cursor (0-based), while writing too

    def __init__(self, parent=None):
        super().__init__(parent)
        self.highlighter = InHighlighter(self.document())
        self._modified: set[int] = set()
        self._section: set[int] = set()
        self._current: int | None = None
        self._last_line = -1
        self.cursorPositionChanged.connect(self._on_cursor)

    # -- text ----------------------------------------------------------------------------------------------------------
    def show_document(self, doc, saved: list[str] | None = None) -> None:
        """The lines of the .in as they would be saved (``InDocument.display_lines``), keeping what was in view.
        ``saved``: the lines as they were saved (the lines changed since then are marked); without them, the lines
        changed by the forms."""
        if doc is None:
            self.newline = "\n"
            if self.toPlainText():
                self.setPlainText("")
            self._modified, self._section, self._current = set(), set(), None
            self._errors, self._warnings = set(), set()
            self._apply()
            return
        self.newline = doc.newline or "\n"
        lines = doc.display_lines()
        if lines != self.shown_lines():
            bar, hbar = self.verticalScrollBar(), self.horizontalScrollBar()
            pos, hpos = bar.value(), hbar.value()
            self.setPlainText("\n".join(lines))
            bar.setValue(pos)
            hbar.setValue(hpos)
        if saved is None:
            self._modified = {i for i, ln in enumerate(doc.lines) if ln.modified or ln.raw is None}
        else:
            self._modified = changed_lines(saved, lines)
        self._apply()

    @staticmethod
    def raw_lines(doc) -> list[str]:
        """The lines of the .in with their line ends, as ``begin_edit`` wants them."""
        out = []
        for ln in doc.lines:
            if not ln.modified and ln.raw is not None:
                out.append(ln.raw)
            else:
                out.append(format_line(ln) + (doc.newline or "\n"))
        return out

    # -- marks -----------------------------------------------------------------------------------------------------
    def set_section_lines(self, lines, scroll: bool = True) -> None:
        self._section = set(lines or ())
        self._apply()
        if scroll and self._section:
            first, last = min(self._section), max(self._section)
            self.ensure_visible(first, min(last, first + 30))

    def set_current_line(self, line: int | None) -> None:
        self._current = line
        self._apply()

    def _apply(self) -> None:
        sels = []
        for ln in sorted(self._modified - self._errors - self._warnings):
            s = self._selection(ln, MODIFIED_BG)
            if s is not None:
                sels.append(s)
        for ln in sorted(self._section):
            s = self._selection(ln, SECTION_BG)
            if s is not None:
                sels.append(s)
        for ln in sorted(self._warnings):
            s = self._selection(ln, WARNING_BG)
            if s is not None:
                sels.append(s)
        for ln in sorted(self._errors):
            s = self._selection(ln, ERROR_BG)
            if s is not None:
                sels.append(s)
        if self._current is not None and self.isReadOnly():
            s = self._selection(self._current, CURRENT_BG)
            if s is not None:
                sels.append(s)
        self.setExtraSelections(sels)

    def _on_cursor(self) -> None:
        line = self.textCursor().blockNumber()
        if line != self._last_line:
            self._last_line = line
            self.cursorLineChanged.emit(line)

    def line_text(self, line: int) -> str:
        block = self.document().findBlockByNumber(line)
        return block.text() if block.isValid() else ""
