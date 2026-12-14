"""The Terminal of the simulation window (0.19.0, ADR-028): the screen output of penhmain as it runs, how long it has
been running and what is left (a countdown in real time), and «Stop penhmain».

It shows the run launched from ARGUS in the folder (``penhan.execution``) or, for one launched by hand, its output
(``penhmain.out``) with what the results say. A folder with parallel runs shows each one (a list above).
"""

from __future__ import annotations

import html
import os
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ...core.numfmt import fmt_count, fmt_int, fmt_num
from ...penhan import execution as ex
from .style import INK_2, MUTED

TERMINAL_KEY = "terminal"
TERMINAL_TITLE = "Terminal"
TERMINAL_TIP = ("The screen output of penhmain as it runs, the time left and “Stop penhmain” (the runs launched "
                "from ARGUS)")
REFRESH_MS = 1000
FOLDER_STATE_EVERY = 3.0  # s: a run that was not launched from ARGUS: what its results say (reading the folder)

GOOD = "#1a7f37"
WARN = "#9a6700"
BAD = "#b42318"
RUNNING = "#2a78d6"

PHASES = {  # phase: (text, color)
    "waiting": ("Starting penhmain…", MUTED),
    "initializing": ("penhmain is initializing", RUNNING),
    "simulating": ("Simulating", RUNNING),
    "finished": ("Finished", GOOD),
    "stopped": ("penhmain stopped", WARN),
    "error": ("penhmain stopped with an error", BAD),
    "killed": ("Stopped from ARGUS", WARN),
    "queued": ("Waiting for a free processor", MUTED),
    "skipped": ("Not started (the runs were stopped)", MUTED),
}


def has_terminal(folder: str | os.PathLike) -> bool:
    """Is there something to show in the Terminal of this folder (a run launched from ARGUS or the screen output of
    penhmain)?"""
    p = Path(folder)
    return (p / ex.RECORD).is_file() or (p / ex.OUTPUT).is_file()


def count_words(rec: ex.RunRecord | None, n: float) -> str:
    what = "decay" if rec is not None and rec.decays else "primary particle"
    return f"{fmt_count(n)} {what if abs(n - 1.0) < 1e-9 else what + 's'}"


def rate_text(rate: float) -> str:
    """Primary particles per second, as a count: «4,844», «12.3», «0.25» (0.22.1: it read «4844.16»)."""
    if rate >= 100.0:
        return fmt_int(round(rate))
    return f"{rate:.1f}" if rate >= 10.0 else fmt_num(rate, 3)


def left_text(c: ex.Clock, info: ex.OutputInfo, rec: ex.RunRecord, alive: bool) -> str:
    """«≈ 17:10», «at most 1:59:12», «finishing…», «–»."""
    if not alive:
        return "–"
    if info.phase == "finished":
        # penhmain has written «*** END ***» and its process is about to end (0.22.1: for that moment the Terminal
        # said «unknown until the first report» under «Finished»).
        return "finishing…"
    if info.phase in ("stopped", "error", "killed"):
        return "–"
    if info.phase in ("waiting", "initializing"):
        return "after the initialization"
    if c.left is None:
        return "unknown until the first report" if rec.period is not None else "unknown (no progress reports)"
    if c.left < 0.5:
        return "finishing…"
    return ("at most " if c.bound else "≈ ") + ex.fmt_clock(c.left)


def report_text(c: ex.Clock, rec: ex.RunRecord, alive: bool, info: ex.OutputInfo) -> str:
    """When penhmain says how it is going (DUMPP)."""
    if not alive or info.phase not in ("waiting", "initializing", "simulating"):
        return ""
    period = rec.period
    if period is None:
        return "penhmain reports its progress only at the end (DUMPP ≥ 1e10)"
    from ...results.folder import _fmt_period

    every = "once a day (no DUMPP in the .in)" if rec.dumpp is None else f"every {_fmt_period(period)} (DUMPP)"
    if c.next_report is None:
        return f"penhmain reports its progress {every}"
    return f"next report in {ex.fmt_clock(c.next_report)} · penhmain reports {every}"


def details_text(c: ex.Clock, rec: ex.RunRecord, info: ex.OutputInfo, alive: bool) -> str:
    parts = []
    if c.showers is not None:
        n = count_words(rec, c.showers)
        if rec.nsimsh is not None and rec.nsimsh >= 1:
            n += f" of {fmt_count(rec.target)}"
            if alive:
                n += f" ({100 * min(c.showers / rec.target, 1.0):.1f}%)"
        parts.append(n)
    elif alive and info.phase == "simulating":
        parts.append("no report from penhmain yet")
    if alive and c.rate:
        parts.append(f"{rate_text(c.rate)} per second")
    if alive and c.by == "showers":
        parts.append("ends when NSIMSH is reached")
    elif alive and c.by == "time":
        parts.append(f"ends when the allotted time runs out (TIME {ex.fmt_clock(rec.allotted)})")
    return " · ".join(parts)


class _Target:
    """A folder shown in the Terminal: its run (if it was launched from ARGUS) or its output read as it grows."""

    def __init__(self, path: Path):
        self.path = path
        self.tail = ex.OutputTail(path / ex.OUTPUT)
        self.state = None  # what the results say (ResultsFolder.state), for a run not launched from ARGUS
        self.state_at = 0.0


class TerminalView(QWidget):
    """The Terminal of a folder (or of each of its parallel runs)."""

    shown = Signal()  # it has been refreshed (for the tests)

    def __init__(self, manager=None, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.targets: list[_Target] = []
        self.current: _Target | None = None
        self._shown_text = ""
        self._shown_for: tuple | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 4)
        top = QHBoxLayout()
        self.which = QComboBox()
        self.which.setToolTip("Each of the parallel runs of this folder")
        self.which.currentIndexChanged.connect(self._choose)
        top.addWidget(self.which)
        self.state = QLabel("")
        self.state.setTextFormat(Qt.TextFormat.RichText)
        self.state.setWordWrap(True)
        top.addWidget(self.state, 1)
        self.stop_btn = QPushButton("Stop penhmain")
        self.stop_btn.setToolTip("Stops this simulation now; the results penhmain wrote at its last dump stay")
        self.stop_btn.clicked.connect(self.stop_current)
        self.stop_all_btn = QPushButton("Stop all")
        self.stop_all_btn.setToolTip("Stops all the runs of this folder")
        self.stop_all_btn.clicked.connect(self.stop_all)
        self.open_btn = QPushButton("Open folder")
        self.open_btn.setToolTip("The folder of the simulation, in the file explorer")
        self.open_btn.clicked.connect(self._open_folder)
        for b in (self.stop_btn, self.stop_all_btn, self.open_btn):
            b.setAutoDefault(False)
            top.addWidget(b)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(True)
        lay.addWidget(self.bar)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        big = QFont(self.font())
        big.setPointSizeF(max(big.pointSizeF() * 1.6, 13.0))
        big.setBold(True)
        self.elapsed_title = QLabel("Elapsed")
        self.left_title = QLabel("Time left")
        self.elapsed = QLabel("–")
        self.left = QLabel("–")
        for w in (self.elapsed, self.left):
            w.setFont(big)
        for w in (self.elapsed_title, self.left_title):
            w.setStyleSheet(f"color: {INK_2};")
        grid.addWidget(self.elapsed_title, 0, 0)
        grid.addWidget(self.left_title, 0, 1)
        grid.addWidget(self.elapsed, 1, 0)
        grid.addWidget(self.left, 1, 1)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.report = QLabel("")
        self.report.setStyleSheet(f"color: {INK_2};")
        self.report.setWordWrap(True)
        lay.addWidget(self.report)
        self.details = QLabel("")
        self.details.setWordWrap(True)
        lay.addWidget(self.details)
        self.close_row = QWidget()
        cr = QHBoxLayout(self.close_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(QLabel("When ARGUS is closed:"))
        self.rb_stop = QRadioButton("Stop penhmain")
        self.rb_keep = QRadioButton("Keep simulating in the background")
        self.rb_stop.setToolTip("penhmain stops when ARGUS is closed")
        self.rb_keep.setToolTip("penhmain keeps running without a window when ARGUS is closed; ARGUS shows it again "
                                "when it is opened")
        g = QButtonGroup(self)
        g.addButton(self.rb_stop)
        g.addButton(self.rb_keep)
        self.rb_stop.toggled.connect(self._on_close_changed)
        cr.addWidget(self.rb_stop)
        cr.addWidget(self.rb_keep)
        cr.addStretch(1)
        lay.addWidget(self.close_row)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.RichText)
        self.note.setStyleSheet(f"color: {INK_2};")
        lay.addWidget(self.note)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setMaximumBlockCount(50000)
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.text.setFont(f)
        self.text.setStyleSheet("QPlainTextEdit { background: #1e1e1e; color: #d8d8d8; "
                                "selection-background-color: #264f78; }")
        self.text.setPlaceholderText("penhmain has not written anything yet.")
        lay.addWidget(self.text, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        if manager is not None:
            manager.stopDone.connect(self._stop_done)

    # -- what it shows --------------------------------------------------------------------------------------------
    def set_manager(self, manager) -> None:
        if self.manager is manager:
            return
        self.manager = manager
        if manager is not None:
            manager.stopDone.connect(self._stop_done)

    def show_folders(self, folders: list[str | os.PathLike], select: str | os.PathLike | None = None) -> None:
        """The folders to show (one, or each parallel run of a folder); ``select``: the one shown first."""
        paths = [Path(f) for f in folders]
        keys = [os.path.normcase(os.path.abspath(p)) for p in paths]
        old = {os.path.normcase(os.path.abspath(t.path)): t for t in self.targets}
        same = keys == list(old)
        self.targets = [old.get(k) or _Target(p) for k, p in zip(keys, paths)]
        want = os.path.normcase(os.path.abspath(select)) if select is not None else None
        cur = os.path.normcase(os.path.abspath(self.current.path)) if self.current is not None else None
        pick = want if want in keys else (cur if cur in keys else None)
        if pick is None:
            pick = self._first_running(keys)
        self.which.blockSignals(True)
        if not same:
            self.which.clear()
            for t in self.targets:
                self.which.addItem(t.path.name or str(t.path))
        self.which.setCurrentIndex(keys.index(pick) if pick in keys else 0)
        self.which.blockSignals(False)
        self.which.setVisible(len(self.targets) > 1)
        self.current = self.targets[self.which.currentIndex()] if self.targets else None
        self.refresh()

    def _first_running(self, keys: list[str]) -> str | None:
        if self.manager is None:
            return keys[0] if keys else None
        for t, k in zip(self.targets, keys):
            e = self.manager.find(t.path)
            if e is not None and e.alive() and not e.queued:
                return k
        return keys[0] if keys else None

    def _choose(self, i: int) -> None:
        if 0 <= i < len(self.targets):
            self.current = self.targets[i]
            self.refresh()

    def execution(self, target: _Target | None = None) -> ex.Execution | None:
        target = target or self.current
        if target is None or self.manager is None:
            return None
        return self.manager.get(target.path)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.timer.start()
        self.refresh()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self.timer.stop()

    # -- refreshing -----------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        t = self.current
        if t is None:
            self._show_nothing()
            return
        e = self.execution(t)
        if e is not None:
            self._show_run(t, e)
        else:
            self._show_output_only(t)
        self._label_targets()
        self.shown.emit()

    def _show_nothing(self) -> None:
        self.state.setText("")
        self.text.clear()
        self._shown_text = ""
        for w in (self.stop_btn, self.stop_all_btn, self.close_row, self.bar):
            w.setVisible(False)

    def _set_text(self, text: str, run_id: tuple) -> None:
        sb = self.text.verticalScrollBar()
        at_end = sb.value() >= sb.maximum() - 2
        if run_id != self._shown_for or not text.startswith(self._shown_text):
            self.text.setPlainText(text)
        elif len(text) > len(self._shown_text):
            cur = QTextCursor(self.text.document())
            cur.movePosition(QTextCursor.MoveOperation.End)
            cur.insertText(text[len(self._shown_text):])
        else:
            return
        self._shown_text = text
        self._shown_for = run_id
        if at_end:
            sb.setValue(sb.maximum())

    def _show_run(self, t: _Target, e: ex.Execution) -> None:
        e.observe()
        info = e.info()
        alive = e.alive()
        queued = e.queued and alive
        c = e.clock()
        rec = e.record
        stopping = self.manager is not None and self.manager.stopping(e)
        text, color = PHASES.get(info.phase, ("", MUTED))
        if info.phase == "initializing" and info.step:
            text += f" ({html.escape(info.step.strip().rstrip('. '))})"
        elif info.phase == "simulating" and info.gpu:  # 0.23.0: PENHAN of ARGUS on the graphics card
            text += " on the graphics card (the showers are known when it ends)"
        elif info.phase == "simulating" and info.workers > 1:  # 0.23.0: «-j N»
            text += f" ({info.workers} processes)"
        elif info.phase == "simulating" and info.step:  # 0.23.0: «Adding up the results of N workers ...»
            text += f" ({html.escape(info.step.strip().rstrip('. '))})"
        elif info.phase == "finished" and rec.bundled and rec.stopped is not None:  # 0.23.0: penhmain.stop
            text = "Ended at your request (its results, of the showers simulated until then, are written)"
        if info.gpu_note and info.phase in ("simulating", "finished"):  # 0.23.0: the card could not do it
            text += f" · on the CPU: {html.escape(info.gpu_note.rstrip('. '))}"
        if info.reason:
            text += ": " + html.escape(info.reason)
        if stopping:
            text, color = "Stopping penhmain…", WARN
        how = "with WSL" if rec.how == "wsl" else ""
        # 0.23.0: PENHAN of ARGUS says so («PENHAN of ARGUS (CPU, 3 processes)»).
        what = f"{html.escape(rec.input)} · {html.escape(rec.program_text)}" + (f" ({how})" if how else "")
        self.state.setText(f"<span style='color:{color}; font-weight:600'>● {text}</span>"
                           f"<span style='color:{MUTED}'> · {what}</span>")
        self.bar.setVisible(c.progress is not None)
        if c.progress is not None:
            self.bar.setValue(int(1000 * c.progress))
            self.bar.setFormat(f"{100 * c.progress:.1f}%")
        started = alive and not queued
        self.elapsed_title.setVisible(not queued and info.phase != "skipped")
        self.elapsed.setVisible(not queued and info.phase != "skipped")
        self.elapsed_title.setText("Elapsed" if alive else "Ran for")
        self.elapsed.setText(ex.fmt_clock(c.elapsed))
        self.left_title.setVisible(started)
        self.left.setVisible(started)
        self.left.setText(left_text(c, info, rec, alive))
        self.report.setText(report_text(c, rec, started, info))
        self.details.setText(details_text(c, rec, info, started))
        batch = self.manager.batch_of(e) if self.manager is not None else None
        self.stop_btn.setVisible(True)
        self.stop_btn.setEnabled(alive and not stopping and not e.foreign)
        self.stop_btn.setText("Stopping…" if stopping else ("Do not run it" if queued else "Stop penhmain"))
        running = [x for x in (self.execution(o) for o in self.targets) if x is not None and x.alive()]
        self.stop_all_btn.setVisible(len(self.targets) > 1)
        self.stop_all_btn.setEnabled(bool(running) and not (batch is not None and self.manager.stopping(batch)))
        on_close = batch.record.on_close if batch is not None else rec.on_close
        self.close_row.setVisible(alive)
        for b, v in ((self.rb_stop, ex.ON_CLOSE_STOP), (self.rb_keep, ex.ON_CLOSE_KEEP)):
            b.blockSignals(True)
            b.setChecked(on_close == v)
            b.blockSignals(False)
        notes = []
        if batch is not None and alive:
            n_wait = batch.waiting()
            n_run = len(batch.running())
            notes.append(f"One of {len(batch.runs)} runs in parallel, {batch.record.jobs} at a time: {n_run} "
                         f"running, {n_wait} waiting.")
            if batch.native and n_wait:
                notes.append("Those waiting are started by ARGUS: if it is closed, they start when it is opened "
                             "again.")
        if e.foreign:
            notes.append(f"Launched on another computer ({html.escape(rec.host)}): ARGUS cannot see its process "
                         "from here.")
        if not alive and info.phase == "killed":
            notes.append("What penhmain wrote at its last dump stays in the folder (the results window shows it).")
        if not alive and info.phase == "error":
            why = e.launcher_text().strip()
            if why:
                notes.append("What the system said: " + html.escape(" · ".join(why.splitlines()[-3:])))
        if e.tail.trimmed:
            notes.append(f"Only the end of the output is shown (all of it is in {ex.OUTPUT}).")
        self.note.setText("<br>".join(notes))
        self.note.setVisible(bool(notes))
        self._set_text(e.tail.text, (t.path, rec.launched))

    def _show_output_only(self, t: _Target) -> None:
        """A folder without a run launched from ARGUS: its screen output and what its results say."""
        from ...results.folder import ResultsFolder

        t.tail.read()
        now = time.time()
        if now - t.state_at >= FOLDER_STATE_EVERY or t.state is None:
            try:
                t.state = ResultsFolder(t.path, runs=False).state(now)
            except OSError:
                t.state = None
            t.state_at = now
        st = t.state
        status = st.status if st is not None else "vacia"
        color = {"simulando": RUNNING, "empezando": RUNNING, "terminada": GOOD, "error": BAD,
                 "parada": WARN}.get(status, MUTED)
        text = html.escape(st.text) if st is not None else ""
        self.state.setText(f"<span style='color:{color}; font-weight:600'>● {text}</span>")
        self.bar.setVisible(bool(st is not None and st.progress is not None))
        if st is not None and st.progress is not None:
            self.bar.setValue(int(1000 * st.progress))
            self.bar.setFormat(f"{100 * st.progress:.1f}%")
        self.elapsed_title.setText("Elapsed")
        self.elapsed.setText("–")
        running = st is not None and status in ("simulando", "empezando")
        self.left_title.setVisible(running and st.eta is not None)
        self.left.setVisible(running and st.eta is not None)
        if st is not None and st.eta is not None:
            self.left.setText("≈ " + ex.fmt_clock(st.eta))
        self.report.setText("")
        self.details.setText("")
        self.stop_btn.setVisible(False)
        self.stop_all_btn.setVisible(False)
        self.close_row.setVisible(False)
        self.note.setText("This simulation was not launched from ARGUS: this is its screen output "
                          f"({ex.OUTPUT}) and what its results say.")
        self.note.setVisible(True)
        self._set_text(t.tail.text, (t.path, None))

    def _label_targets(self) -> None:
        if len(self.targets) < 2:
            return
        for i, t in enumerate(self.targets):
            e = self.execution(t)
            label = t.path.name or str(t.path)
            if e is not None:
                info = e.info()
                if e.queued and e.alive():
                    label += " — waiting"
                elif e.alive():
                    c = e.clock()
                    label += f" — {PHASES['simulating'][0].lower() if info.phase == 'simulating' else 'starting'}"
                    if c.progress is not None:
                        label += f" {100 * c.progress:.0f}%"
                else:
                    label += f" — {PHASES.get(info.phase, ('', ''))[0].lower()}"
            if self.which.itemText(i) != label:
                self.which.setItemText(i, label)

    # -- actions ------------------------------------------------------------------------------------------------------
    def _on_close_changed(self, _on: bool) -> None:
        e = self.execution()
        if e is None:
            return
        target = (self.manager.batch_of(e) if self.manager is not None else None) or e
        try:
            target.set_on_close(ex.ON_CLOSE_STOP if self.rb_stop.isChecked() else ex.ON_CLOSE_KEEP)
        except ValueError:
            pass
        if self.manager is not None:
            self.manager.changed.emit()

    def stop_current(self, confirm: bool = True) -> None:
        e = self.execution()
        if e is None or not e.alive() or self.manager is None:
            return
        if confirm and not self._confirm([e]):
            return
        self.manager.stop(e)
        self.refresh()

    def stop_all(self, confirm: bool = True) -> None:
        runs = [x for x in (self.execution(t) for t in self.targets) if x is not None and x.alive()]
        if not runs or self.manager is None:
            return
        if confirm and not self._confirm(runs):
            return
        batches = {}
        for e in runs:
            b = self.manager.batch_of(e)
            if b is not None:
                batches[b.key()] = b  # the batch: no other run starts, and its runs are stopped
            else:
                self.manager.stop(e)
        for b in batches.values():
            self.manager.stop(b)
        self.refresh()

    def _confirm(self, runs: list) -> bool:
        if len(runs) == 1 and runs[0].queued:
            text = f"Do not run {runs[0].folder.name}? It is waiting for a free processor; the others go on."
        elif len(runs) == 1:
            e = runs[0]
            c = e.clock()
            done = f" ({count_words(e.record, c.showers)} so far)" if c.showers is not None else ""
            text = (f"Stop penhmain now? The simulation of {e.record.input} ends here{done}: what penhmain wrote at "
                    "its last dump stays in the folder.")
            if e.record.bundled:  # 0.23.0: PENHAN of ARGUS ends in an orderly way (penhmain.stop)
                text = (f"Stop penhmain now? The simulation of {e.record.input} ends here{done}: PENHAN of ARGUS "
                        "finishes the shower it is simulating and writes its results, as at the end of a simulation "
                        "(if it does not within half a minute, or it is still initializing or on the graphics card, "
                        "it is stopped and what it wrote at its last dump stays).")
        else:
            text = (f"Stop the {len(runs)} runs that are simulating? What each one wrote at its last dump stays in "
                    "its folder.")
        box = QMessageBox(QMessageBox.Icon.Question, "ARGUS", text, parent=self)
        label = "Do not run it" if len(runs) == 1 and runs[0].queued else (
            "Stop penhmain" if len(runs) == 1 else "Stop them")
        stop = box.addButton(label, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is stop

    def _stop_done(self, e, ok: bool) -> None:
        if not ok and self.isVisible():
            QMessageBox.warning(self, "ARGUS", f"Could not stop penhmain in {e.folder}: it is still running (stop it "
                                               "from the task manager of the system).")
        self.refresh()

    def _open_folder(self) -> None:
        t = self.current
        if t is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(t.path)))


__all__ = ["TERMINAL_KEY", "TERMINAL_TIP", "TERMINAL_TITLE", "TerminalView", "count_words", "details_text",
           "has_terminal", "left_text", "rate_text", "report_text"]
