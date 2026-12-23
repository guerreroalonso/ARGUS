"""The runs of penhmain launched from ARGUS (0.19.0, ADR-028): it follows them every second, stops them without
freezing the interface, and finds again, when ARGUS is opened, those that kept simulating while it was closed. A
batch (runs of a folder in parallel, launched together) is followed as a whole and run by run.

There is one per main window (``MainWindow.runs``); the results window shows each run in its Terminal.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..penhan import execution as ex

POLL_MS = 1000


def _key(folder) -> str:
    return os.path.normcase(os.path.abspath(folder))


class RunManager(QObject):
    changed = Signal()  # a run was added, changed its state or ended
    ticked = Signal()  # every second while there are runs (the clocks)
    ended = Signal(object)  # Execution or BatchExecution that has just ended
    stopDone = Signal(object, bool)  # (Execution or BatchExecution, stopped) after ``stop``
    restored = Signal(list)  # [(Execution or BatchExecution, seen)]: those found when ARGUS is opened
    _found = Signal(list, list)
    _refreshed = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.runs: list[ex.Execution] = []  # those launched alone (and the runs of the batches, to show them)
        self.batches: list[ex.BatchExecution] = []
        self._state: dict[str, tuple] = {}
        self._stopping: set[str] = set()
        self._checking: set[str] = set()
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self._refreshed.connect(self.poll)
        self._found.connect(self._on_found)
        self._restore_thread: threading.Thread | None = None

    # -- the runs -----------------------------------------------------------------------------------------------------
    def find(self, folder) -> ex.Execution | None:
        key = _key(folder)
        return next((e for e in self.runs if e.key() == key), None)

    def find_batch(self, folder) -> ex.BatchExecution | None:
        """The batch of this folder, or the one a run in this folder belongs to."""
        key = _key(folder)
        for b in self.batches:
            if b.key() == key or any(e.key() == key for e in b.runs):
                return b
        return None

    def batch_of(self, e: ex.Execution) -> ex.BatchExecution | None:
        if not e.record.batch:
            return None
        b = self.find_batch(e.folder)
        if b is None and e.batch_folder is not None:
            b = ex.attach_batch(e.batch_folder)
            if b is not None:
                self.add_batch(b, remember=False)
        return b

    def _follow(self, item, remember: bool) -> None:
        self._state[item.key()] = self._snapshot(item)
        if remember:
            ex.remember(self.settings, item)
        if not self.timer.isActive():
            self.timer.start()
        self.changed.emit()

    def add(self, e: ex.Execution, *, remember: bool = True) -> ex.Execution:
        """A run launched now (or found): followed from now on; ``remember``, also the next time ARGUS is opened."""
        old = self.find(e.folder)
        if old is not None and old is not e:
            self.runs.remove(old)
        if e not in self.runs:
            self.runs.append(e)
        self._follow(e, remember and not e.record.batch)
        return e

    def add_batch(self, b: ex.BatchExecution, *, remember: bool = True) -> ex.BatchExecution:
        old = next((x for x in self.batches if x.key() == b.key()), None)
        if old is not None and old is not b:
            self.batches.remove(old)
        if b not in self.batches:
            self.batches.append(b)
        for e in b.runs:
            old = self.find(e.folder)
            if old is not None and old is not e:
                self.runs.remove(old)
            if e not in self.runs:
                self.runs.append(e)
        self._follow(b, remember)
        return b

    def get(self, folder) -> ex.Execution | None:
        """The run of the folder: the one followed, or the one described in it (launched by another session of ARGUS,
        or before it was closed), which is followed from now on."""
        e = self.find(folder)
        if e is not None:
            rec = ex.read_record(folder)
            if rec is None or abs(rec.launched - e.record.launched) <= 1.0 or e.record.queued:
                return e
            if not e.record.batch:
                self.runs.remove(e)  # another run has started there (from another session)
            else:
                return e
        e = ex.attach(folder)
        if e is None:
            return None
        self.add(e, remember=False)
        if e.record.batch:
            self.batch_of(e)
        return e

    def active(self) -> list[ex.Execution]:
        """The runs that are running (also those of the batches)."""
        return [e for e in self.runs if e.alive() and not e.queued]

    def active_items(self) -> list:
        """What is going on: the runs launched alone that are running, and the batches that go on."""
        return [e for e in self.runs if not e.record.batch and e.alive()] + [b for b in self.batches if b.alive()]

    def stopping(self, item) -> bool:
        if item.key() in self._stopping:
            return True
        b = self.batch_of(item) if isinstance(item, ex.Execution) else None
        return b is not None and b.key() in self._stopping

    # -- following them -------------------------------------------------------------------------------------------
    @staticmethod
    def _snapshot(item) -> tuple:
        if isinstance(item, ex.BatchExecution):
            return (item.alive(), item.phase(), item.record.on_close, item.waiting())
        return (item.alive(), item.info().phase, item.record.on_close)

    def poll(self) -> None:
        changed = False
        for b in list(self.batches):
            if b.needs_refresh() and b.key() not in self._checking:
                self._check_later(b)
            if b.key() not in self._stopping:
                b.check()
        for item in [*self.runs, *self.batches]:
            if isinstance(item, ex.Execution) and item.needs_refresh() and item.key() not in self._checking:
                self._check_later(item)
            if isinstance(item, ex.Execution):  # (a batch is its runs, read just above)
                try:
                    item.observe()
                except OSError:
                    pass
            snap = self._snapshot(item)
            before = self._state.get(item.key())
            if snap != before:
                self._state[item.key()] = snap
                changed = True
                if before is not None and before[0] and not snap[0]:
                    ex.mark_seen(self.settings, item)
                    if not (isinstance(item, ex.Execution) and item.record.batch):
                        self.ended.emit(item)
        if changed:
            self.changed.emit()
        if self.runs or self.batches:
            self.ticked.emit()
        if not self.active() and not self.active_items() and not self._stopping and not self._checking:
            self.timer.stop()

    def _check_later(self, item) -> None:
        """A run of another session with WSL: whether it is still running is asked to wsl.exe in another thread."""
        key = item.key()
        self._checking.add(key)

        def work():
            try:
                item.refresh_alive()
            finally:
                self._checking.discard(key)
                try:
                    self._refreshed.emit()
                except RuntimeError:
                    pass

        threading.Thread(target=work, name="argus-wsl-check", daemon=True).start()

    # -- stopping them ------------------------------------------------------------------------------------------------
    def stop(self, item) -> None:
        """Stops a run or a batch in another thread (with WSL it takes a few seconds); ``stopDone`` says how it
        went."""
        key = item.key()
        if key in self._stopping:
            return
        self._stopping.add(key)
        self.changed.emit()

        def work():
            try:
                ok = item.stop()
            except Exception:  # noqa: BLE001 - it is said in the interface
                ok = False
            self._stopping.discard(key)
            try:
                self.stopDone.emit(item, ok)
                self._refreshed.emit()
            except RuntimeError:
                pass

        if not self.timer.isActive():
            self.timer.start()
        threading.Thread(target=work, name="argus-stop", daemon=True).start()

    def stop_now(self, items: list) -> list:
        """Stops these runs or batches and waits (when ARGUS is closed); returns those that could not be stopped."""
        threads = []
        results: dict[int, bool] = {}

        def work(i, item):
            try:
                results[i] = item.stop()
            except Exception:  # noqa: BLE001
                results[i] = False

        for i, item in enumerate(items):
            t = threading.Thread(target=work, args=(i, item), name="argus-stop", daemon=True)
            t.start()
            threads.append(t)
        for t in threads:
            t.join(ex.STOP_WAIT + ex.PID_WAIT + ex.GRACE_WAIT + 10.0)  # 0.23.0: + the orderly end of PENHAN
        # 0.23.2: one that is still writing or adding up its results ends by itself (it has found penhmain.stop).
        return [item for i, item in enumerate(items) if not results.get(i)
                and not (threads[i].is_alive() and isinstance(item, ex.Execution) and item.record.bundled
                         and item.ending())]

    def on_close(self) -> tuple[list, list]:
        """What is going on: (what is stopped when ARGUS is closed, what keeps running)."""
        items = self.active_items()
        return ([x for x in items if x.record.on_close == ex.ON_CLOSE_STOP],
                [x for x in items if x.record.on_close == ex.ON_CLOSE_KEEP])

    # -- when ARGUS is opened -------------------------------------------------------------------------------------
    def restore(self) -> None:
        """Looks (in another thread: with WSL, each run asks wsl.exe) for the runs launched from ARGUS that kept
        running while it was closed, or that ended meanwhile; ``restored`` gives them."""
        if self._restore_thread is not None:
            return
        items = ex.registry(self.settings)  # (the settings, only from this thread)
        if not items:
            self.restored.emit([])
            return

        def work():
            try:
                found, keep = ex.check_registry(items)
            except Exception:  # noqa: BLE001 - nothing to restore
                found, keep = [], items
            try:
                self._found.emit(found, keep)
            except RuntimeError:
                pass

        self._restore_thread = threading.Thread(target=work, name="argus-restore", daemon=True)
        self._restore_thread.start()

    def _on_found(self, found: list, keep: list) -> None:
        ex.save_registry(self.settings, keep)
        self.restored.emit(found)

    def adopt(self, found: list) -> list:
        """Follows those found when ARGUS is opened; returns the ones to show (going on, or ended while it was closed
        and not seen yet). A batch of Windows penhmains with runs still waiting goes on starting them."""
        out = []
        for item, seen in found:
            if isinstance(item, ex.BatchExecution):
                if self.find_batch(item.folder) is None:
                    self.add_batch(item, remember=False)
                if item.native and item.rc() == "" and any(e.queued for e in item.runs):
                    item.start_queue()
            elif self.find(item.folder) is None:
                self.add(item, remember=False)
            alive = item.alive()
            # What the user stopped from ARGUS (also when closing it: «Stop penhmain and close») is not news the next
            # time (0.22.1: ARGUS opened saying «penhmain finished while ARGUS was closed», with its Terminal).
            if alive or (not seen and not stopped_by_user(item)):
                out.append(item)
            if not alive:
                ex.mark_seen(self.settings, item)
        return out


def stopped_by_user(item) -> bool:
    """Was it stopped from ARGUS (the whole batch, or the run)?"""
    if isinstance(item, ex.BatchExecution):
        return item.rc() == ex.STOPPED
    if item.record.stopped is None:
        return False
    phase = item.info().phase
    # 0.23.0: PENHAN of ARGUS asked to end (penhmain.stop) ends «finished», with the showers it had simulated.
    return phase == "killed" or (phase == "finished" and item.record.bundled)


def item_phase(item) -> str:
    """'running', 'finished', 'killed' (stopped from ARGUS), 'stopped' (by penhmain), 'error' or 'ended'."""
    if isinstance(item, ex.BatchExecution):
        return item.phase()
    if item.alive():
        return "running"
    p = item.info().phase
    return p if p in ("finished", "killed", "stopped", "error") else "ended"


PHASE_WORDS = {"running": "running", "finished": "finished", "killed": "stopped from ARGUS",
               "stopped": "stopped by penhmain", "error": "ended with an error", "ended": "ended"}


def show_target(item) -> tuple[Path, Path | None, Path | None]:
    """Where its Terminal is: (folder to open, its .in, the run shown first)."""
    if isinstance(item, ex.BatchExecution):
        return item.folder, None, None
    if item.record.batch and item.batch_folder is not None:
        return item.batch_folder, None, item.folder
    return item.folder, item.in_path, None


def run_label(item) -> str:
    """«case.in (folder)», «4 runs of case.in (folder)»."""
    name = Path(item.folder).name or str(item.folder)
    if isinstance(item, ex.BatchExecution):
        return f"{len(item.runs)} runs of {item.record.input} ({name})"
    return f"{item.record.input} ({name})"


__all__ = ["PHASE_WORDS", "RunManager", "item_phase", "run_label", "show_target", "stopped_by_user"]
