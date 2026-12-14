# ADR-028 · Running penhmain inside ARGUS: the Terminal, the countdown and the background (0.19.0)

**Status:** accepted (version 0.19.0)

## Context

Rafael asked on 2026-10-30 (ADR-027 has the whole request) for the terminal to open inside the program, “as a tab with
the shower”; for ARGUS to ask, before running, whether penhmain must be killed when the program is closed or must keep
simulating in the background, without anything on screen, with ARGUS closed; for a real-time countdown of what is left
of the simulation, bearing in mind that a simulation can end before its maximum time; and for parallel runs of a case
launched and combined by ARGUS. Restoring the session and the tabs come in 0.20.0; the `.in` tab, in 0.21.0.

Until 0.18.0 “Run penhmain…” wrote `argus-run.sh` (or `.bat`, `.command`) and opened it in a terminal window of the
system: on Windows the Linux terminal (WSL) or the console. ARGUS did not own that process: it could not show it, stop
it or know how long was left, and closing the terminal window killed the simulation.

## Decisions

### 1. penhmain without a window; its output in the Terminal of the results window

`penhan/execution.py` starts penhmain hidden in the folder of the `.in`, with its screen output in `penhmain.out`
(unbuffered: `GFORTRAN_UNBUFFERED_PRECONNECTED=y`), and the results window shows it in a **Terminal** node (the first
one of the folder, next to “Showers (3D)” and the outputs): the output as it is written, its state (initializing,
simulating, finished, stopped by penhmain with its IRETRN, error, stopped from ARGUS), the elapsed time, the time left,
when penhmain will report next, the progress, “Stop penhmain” and “Open folder”. “Run penhmain…” opens the results
window in the Terminal; Simulation → “Terminal of the simulation”, a button in the status bar of the main window
(“▶ case.in · 42% · ≈ 17:10 left”) and Simulation → “Simulations launched from ARGUS” go back to it.

How it is started (no terminal to choose any more):

* Linux and macOS: `sh argus-penhmain.sh`, in a new session (closing ARGUS, or the terminal it was started from, does
  not stop it);
* Windows with a Linux penhmain: `wsl.exe --cd <folder> -e sh argus-penhmain.sh`, hidden. `wsl.exe` stays alive while
  penhmain runs: WSL stops its Linux processes when nothing uses it;
* Windows with a Windows penhmain: the executable itself, hidden, with its input and output in files.

On Windows the process is created out of the job of ARGUS when the job allows it (`CREATE_BREAKAWAY_FROM_JOB`; some
launchers put their programs in a job that kills them when they close) and in its own process group. The script writes
the PID of penhmain in `argus-pid` and, when it ends, its exit code in `argus-rc`; for a Windows penhmain ARGUS writes
both. `argus-run.json` describes the run: the `.in`, penhmain, how it runs, where, when it was launched and when the
simulation started and ended, what happens when ARGUS is closed and the job of the `.in` at that moment (NSIMSH, TIME,
DUMPP, RESUME, a radioactive source): the `.in` may be edited while penhmain runs.

### 2. Stop it, or keep it simulating in the background

Before running, the dialog asks (“When ARGUS is closed while penhmain is running”): **Stop penhmain** or **Keep
simulating in the background**. Nothing is chosen the first time (it must be chosen); then the last choice is offered.
It can be changed in the Terminal while it runs.

* Stopping kills penhmain only, after checking that the PID is still the one of that folder (`/proc/<pid>/cwd`, also
  inside WSL; on Windows, the folder of the executable); the script writes in `penhmain.out` “ARGUS: penhmain was
  stopped from ARGUS.” and `stopped` in `argus-rc`. What penhmain wrote at its last dump stays.
* When ARGUS is closed with runs to stop, it asks: “Stop penhmain and close”, “Keep simulating in the background” or
  “Cancel”. The others keep running without a window.
* When ARGUS is opened, it looks (in another thread: with WSL each check calls `wsl.exe`) for the runs it launched
  (noted in its settings) that are still running or that ended while it was closed, follows them again and shows the
  most recent in its Terminal. A run that ended and was seen is forgotten. A run of another session of ARGUS (or of
  another computer, with the folder shared) is found by its `argus-run.json` when its folder is opened.
* “Run penhmain…” knows from the record that penhmain is running in the folder, and says so before running again.

### 3. The countdown

penhmain writes on the screen, at each dump (every DUMPP s, clipped to 30 s – 1 day; without DUMPP, once a day), “No.
of simulated showers = N, time = T s” (penhmain.f 1310, T is wall-clock time since penhmain started: TIMER in
timer.f), “The simulation is started ...” when the initialization ends, and at the end the last count and “*** END
***”. The allotted time (TIME) counts from the end of the initialization (TSECA = TIMEA + TSECIN). The date of
`penhmain.out` is the time of its last line. So:

* time left = the smaller of what is left of TIME (from when “The simulation is started” was written) and the time to
  reach NSIMSH at the speed between the last two reports (with one, since the start of the simulation; with RESUME
  only between two, because the count includes the previous runs);
* between reports it counts down with the clock; before the first report only the TIME bound is known (“at most”), and
  without TIME and without a report it is unknown (not “63 years”);
* the Terminal says when the next report comes, and “Run penhmain…” offers “Report every 60 s” (DUMPP 60) when DUMPP is
  missing or longer than ten minutes.

Checked with the real penhmain: with TIME 32 s and DUMPP 30 s the end predicted after the first report is within a
second or two of the real one.

### 4. Parallel runs launched by ARGUS

“Parallel simulations…” and “Simulation campaign…” prepare the folders as before and, with **Run them in ARGUS when
they are prepared** (checked if there is a penhmain), run them J at a time (“At a time”) with the same choice for when
ARGUS is closed. With sh (Linux, macOS, WSL) a script, `argus-parallel.sh`, starts each run with its own
`argus-penhmain.sh` when there is a free slot, stops starting them when ARGUS writes `stop` in its `argus-rc`, skips a
run stopped while it waited, and at the end, if all ended well and ARGUS found a penhmain-sum (next to penhmain or in
the penhan folder), runs `combine.sh` into `sum`; it goes on with ARGUS closed. With a Windows penhmain ARGUS starts
them itself; those waiting start when ARGUS is opened again. The Terminal shows each run (waiting, running, finished…)
and “Stop all”; the results window combines them as it already did.

### 5. What is not done

* The external terminal is no longer offered (the functions that write `argus-run.*` stay, and the old scripts are still
  recognized).
* penhmain is never restarted by ARGUS, and nothing of the user is deleted: the control files are ARGUS's, rewritten at
  each launch; the previous `penhmain.out` is kept with the previous results when they are kept.
* Windows has not been tested here (no Windows in the cloud): the commands, flags and files are checked with a fake
  `Popen`; Linux, with fake penhmains and with the real one.

## Consequences

New files in the folder of a run: `argus-run.json`, `argus-penhmain.sh` (not with a Windows penhmain), `argus-pid` and
`argus-rc`; in a batch folder, also `argus-parallel.sh`. What sh or `wsl.exe` say when they cannot start penhmain goes
to the temporary folder of the computer (and is shown in the Terminal). The settings keep `ejecutar/al_cerrar`,
`lote/ejecutar` and the list of runs `runs/known`.
