# ADR-029 · Several cases and simulations in tabs, and the session (0.20.0)

**Status:** accepted (version 0.20.0)

## Context

Rafael asked on 2026-10-30 (ADR-027 has the whole request) for ARGUS to open several files in several tabs and to run
several simulations at once (“multisimulation”), so that several geometries can be open, even simulating, and the user
can switch between them easily, with the main window and the simulation window each with its own tabs, so that the
user chooses what is seen in each one: the geometry in one, the showers and the simulations in the other. He also asked
for ARGUS, when it is opened, to offer the files of the previous session, and to reopen everything without asking,
with the tabs of the simulations, when a simulation was running. “Multisimulation” means both things (his answer of
2026-10-30): several cases simulating at once, each in its tab, and one case split into N parallel runs launched by
ARGUS and combined with penhmain-sum (0.19.0, ADR-028). The `.in` tab comes in 0.21.0.

## Decisions

### 1. The main window: a tab for each case

A tab bar above the central area holds the cases open: a `.in` with its geometry, or a geometry alone. The window has
**one set of views and panels** and each tab keeps what is its own (`ui/case_tabs.py`, `CaseTab`): the geometry
(`GeometrySession`), the `.in` (`InputController`), the controller of the geometry, the undo and redo of the case,
the problem of the case, and its views: the plane, center and zoom of the 2D slice, the 3D camera, the clipping point,
the hidden bodies and the materials hidden or translucent. To show a tab, the window takes those and shows them; the
other cases stay in memory with their unsaved changes. A widget per tab was not chosen: each 3D view needs its own
OpenGL context and its GPU memory (Rafael's laptop has an Intel UHD), and every panel would be duplicated.

* **Open** (“Open…”, “Open geometry only…”, the recent files, a file dropped on the window, the command line) opens the
  file in its tab if it is already open, in the tab shown if it is empty, and if not, in a new tab. **New geometry…**
  and the geometry of **Import a CT (DICOM)…** go in a new tab (they no longer ask to save or close the case shown).
  Reload, Save as… and “New .in for this geometry” act on the case shown, as before.
* File → **New tab** (`Ctrl+T`, an empty tab where the next file goes) and **Close tab** (`Ctrl+W`, it asks about the
  unsaved changes of that case; the last tab stays, empty: “No case”); `Ctrl+Tab` and `Ctrl+Shift+Tab` (or
  `Ctrl+PgDown` and `Ctrl+PgUp`) go to the next and previous tab; the tabs can be dragged to reorder them.
* The text of a tab is the name of the `.in` (or of the geometry), with “*” when something is not saved, its folder in
  brackets when two cases have the same name, and “●” in front while penhmain, launched from ARGUS, runs in its folder;
  its tooltip has the paths.
* Another tab is not shown while something is half done in the case shown (a drag, a field being typed), nor during the
  manual edit of “Complex geometries”; the changes not applied in “Complex geometries” are discarded after asking.
* What the results window put on the geometry (a map with isolines, the tracks) belongs to the case shown, and is
  removed when another tab is shown.
* When ARGUS is closed, it asks about the unsaved changes of each tab that has them, showing it.

The menus act on the case shown, so several cases can simulate at once: “Run penhmain…” in one tab, then in another;
each simulation has its tab in the simulation window, and the tab of its case says “●”.

### 2. The simulation window: a tab for each simulation

The simulation window (“ARGUS · Results”) has its own tab bar: a tab for each simulation (a folder with its runs). Each
tab keeps its folders (the main one and those added to compare), what was chosen in its tree, which nodes were
expanded and the measured data loaded. The views are one set, as in the main window (the shower viewer has its own
OpenGL context).

* **Open folder…** opens the folder in its tab, in the tab shown if it is empty, or in a new one. **Show the results of
  this case** (`Ctrl+R`), the Terminal of a simulation and “Showers (3D)” go to the tab of that folder as it was left
  (read again), or open it.
* The text of a tab is the folder, with “●” while penhmain runs there. Closing a tab (`Ctrl+W`, or its ×) closes what
  it shows: penhmain goes on, and its tab comes back with its Terminal (Simulation → “Terminal of the simulation”,
  “Simulations launched from ARGUS” or the button of the status bar).
* Only the tab shown is read again when penhmain writes; the others are read when shown. The simulations themselves are
  followed by ARGUS whichever tab is shown (the countdown, the notice when they end).

### 3. The session

When ARGUS is closed (after the questions about unsaved changes and about the simulations running), it notes in its
settings (`session/cases`) the files of each tab (the `.in` and its geometry; a tab with nothing saved is not noted),
the tab shown, the folders of the tabs of the simulation window, the one shown and whether that window was open.

When ARGUS is opened without a file to open, it first looks for the simulations launched from it (0.19.0: in another
thread, because with WSL each check calls `wsl.exe`), and then:

* if any kept running while it was closed, or ended meanwhile and has not been seen: it reopens everything **without
  asking**: the cases in their tabs (with the tab that was shown), the simulation window with its tabs, and each of
  those simulations in its tab, in its Terminal, with the most recent one shown;
* if not: it asks “Reopen the files of the last session?” with their names (“Reopen them” / “No”); the simulation
  window opens again if it was open.

The files and folders that no longer exist are left out. Opened with a file (the command line, or a file opened from
the system), ARGUS opens that file and does not offer the session; the simulations found are still shown.

### 4. What is not done

* The unsaved changes, the undo and the views (slice, camera) are not kept from one session to the next: ARGUS asks
  about the changes when it closes, as before.
* A tab cannot be taken out to a window of its own, and there is a single main window.
* The `.in` tab with the PenGUIn-style creator is 0.21.0.

## Consequences

The settings keep `session/cases`. `MainWindow.open_file` still opens in the tab shown (Reload uses it);
`open_in_tab` is what “Open…” uses. `ResultsWindow.open_folder` opens (or reads again from scratch) a folder in its
tab; `show_folder` shows its tab as it was left.
