"""Simulaciones en paralelo (como MultiRuns de penhan) y campañas de simulaciones.

ARGUS prepara las carpetas y las órdenes para lanzarlas; el usuario las lanza
(ARGUS no ejecuta penhmain) y la ventana de resultados las sigue mientras
simulan.

* **En paralelo**: el mismo .in en N carpetas ``run-01``… con semillas
  independientes (``RSEED -i 0``: el par i de la tabla de RAND0 de penhmain,
  de 1 a 1001) y las lluvias repartidas. Sus resultados se combinan como hace
  penhmain-sum (la ventana de resultados, o el propio penhmain-sum con la orden
  ``combinar``).
* **Campaña**: variantes del caso cambiando uno o dos parámetros (la energía,
  un material, un PARINP de la geometría o cualquier valor de una palabra clave
  del .in), cada una en su carpeta y, si se pide, con varias ejecuciones en
  paralelo; la ventana de resultados las compara y dibuja una medida frente al
  parámetro.

En cada ejecución: DUMPTO (``dump.dmp``) y DUMPP (resultados cada DUMPP s, para
seguirla y poder reanudarla), sin RESUME. Nada se sobrescribe: si una carpeta
o un fichero ya existen, no se tocan.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..core.numfmt import comma_number, lower_first, plural
from . import sections as sc
from .inputfile import InDocument, parse_in_text, write_in_text
from .sections import kw6

MAX_SEED_PAIR = 1001  # pares de semillas de RAND0 en penhmain
RUN_SET_BY_ARGUS = {"RSEED", "RESUME", "DUMPTO"}  # cada ejecución lleva los suyos
MIN_DUMPP = 30.0
MANIFEST_PARALLEL = "argus-parallel.json"
MANIFEST_CAMPAIGN = "argus-campaign.json"
OUTPUT_NAME = "penhmain.out"  # salida en pantalla de cada ejecución
# The folder that ARGUS proposes for each kind of batch («caso-paralelo», «caso-campana» before 0.18.0).
BATCH_FOLDER_WORDS = {"paralelo": "parallel", "campana": "campaign"}


# ---------------------------------------------------------------------------------------------------------------------
# Parámetros de una campaña
# ---------------------------------------------------------------------------------------------------------------------

# Nombre de cada valor de las palabras clave que más se cambian (para los rótulos de las variantes).
VALUE_NAMES = {
    "SENERG": [""], "SPOSIT": ["x", "y", "z"], "SCONE": ["θ", "φ", "α"], "SRECTA": ["θ1", "θ2", "φ1", "φ2"],
    "SBOX": ["width x", "width y", "width z"], "NSIMSH": [""], "TIME": [""], "DUMPP": [""],
}

@dataclass
class Param:
    """Lo que cambia de una variante a otra.

    ``kind``: 'keyword' (el valor ``index``, desde 0, de la línea ``keyword``), 'parinp' (PARINP ``number``) o
    'material' (el fichero .mat del material ``number``).
    """

    kind: str
    values: list
    keyword: str = ""
    index: int = 0
    number: int = 0
    unit: str = ""

    @property
    def name(self) -> str:
        if self.kind == "parinp":
            return f"PARINP {self.number}"
        if self.kind == "material":
            return f"material {self.number}"
        kw = self.keyword.strip().upper()
        names = VALUE_NAMES.get(kw)
        if names and self.index < len(names):
            return f"{kw} {names[self.index]}" if names[self.index] else kw
        return kw + (f"[{self.index + 1}]" if self.index else "")

    def text(self, v) -> str:
        if self.kind == "material":
            return f"{self.name} = {v}"
        return f"{self.name} = {float(v):g}" + (f" {self.unit}" if self.unit else "")

    def slug(self, v) -> str:
        """Trozo del nombre de la carpeta de la variante."""
        if self.kind == "material":
            s = Path(str(v)).stem
        else:
            s = f"{float(v):g}".replace("+", "")
        base = self.keyword.strip() or ("P" if self.kind == "parinp" else "M")
        if self.kind == "parinp":
            base = f"P{self.number}"
        elif self.kind == "material":
            base = f"M{self.number}"
        return "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in f"{base}_{s}")

    def apply(self, doc: InDocument, v) -> None:
        """Pone el valor ``v`` en el .in (``ValueError`` si no se puede o no tendría efecto)."""
        if self.kind == "parinp":
            vals = sc.parinp(doc)
            vals[int(self.number)] = float(v)
            sc.set_parinp(doc, vals)
            return
        if self.kind == "material":
            from .materials import mat_filename_problem, set_material

            n = len(doc.model.materials)
            if not 1 <= int(self.number) <= n:
                raise ValueError(f"The .in has {plural(n, 'material')}: there is no material "
                                 f"{int(self.number)} to change")
            why = mat_filename_problem(str(v))
            if why:
                raise ValueError(why)
            set_material(doc, int(self.number), fname=str(v))
            return
        kw = self.keyword.strip().upper()
        if kw6(kw) not in sc.SPEC:
            raise ValueError(f"“{kw}” is not a keyword of the penhmain .in")
        if kw in RUN_SET_BY_ARGUS:
            raise ValueError(f"{kw} is set by ARGUS in each run (different seeds, its own dump file and no RESUME): "
                             "it cannot be a campaign parameter")
        if kw == "SCONE" and sc.value(doc, "SRECTA") and not sc.value(doc, "SCONE"):
            raise ValueError("The source is a rectangular beam (SRECTA): a conical beam (SCONE) would replace it")
        cur = sc.value(doc, kw)
        try:
            default = sc.default(kw)
        except KeyError as exc:
            raise ValueError(f"“{kw}” is not a keyword of the penhmain .in") from exc
        vals = list(cur) if cur else list(default)
        if not vals:
            raise ValueError(f"{kw} has no numeric values to change")
        if self.index >= len(vals):
            raise ValueError(f"{kw} does not have {self.index + 1} values")
        old = vals[self.index]
        vals[self.index] = int(round(float(v))) if isinstance(old, int) else float(v)
        sc.set_value(doc, kw, vals)


# ---------------------------------------------------------------------------------------------------------------------
# El plan
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class RunPlan:
    folder: str  # relativa a la carpeta de la campaña o del paralelo («run-01», «v01-SENERG_5e7/run-02»)
    in_text: str
    seed: int
    label: str = ""
    values: dict = field(default_factory=dict)
    files: object | None = None  # simfolder.SimPlan (qué copiar a la carpeta)


@dataclass
class Variant:
    folder: str
    label: str
    values: dict
    runs: list[RunPlan]


@dataclass
class BatchPlan:
    kind: str  # 'paralelo' o 'campana'
    dest: Path
    in_path: Path
    in_name: str
    variants: list[Variant]
    showers: float | None  # lluvias de cada ejecución (None: las del .in)
    dumpp: float
    params: list[Param] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    exe_name: str = "penhmain"
    exe_system: str | None = None  # 'windows', 'linux', 'macos', 'script' (#!) o None (sin penhmain)
    sum_exe: Path | None = None  # penhmain-sum, si se sabe dónde está

    @property
    def runs(self) -> list[RunPlan]:
        return [r for v in self.variants for r in v.runs]

    @property
    def with_wsl(self) -> bool:
        """¿En Windows se lanza con WSL? Un penhmain de Linux o un guion con «#!» (como lo ejecuta ARGUS: 0.16.3)."""
        return self.exe_system in ("linux", "script")

    @property
    def copy_bytes(self) -> int:
        return sum(r.files.copy_bytes for r in self.runs if r.files is not None)

    @property
    def problems(self) -> list[str]:
        out = []
        for r in self.runs:
            if r.files is None:
                continue
            for it in r.files.problems:
                out.append(f"{r.folder}: {lower_first(it.kind_text)} {it.name} ({it.status_text})")
        return out


def _prepare_doc(doc: InDocument, *, showers: float | None, seed: int, dumpp: float, notes: list[str]) -> InDocument:
    d = parse_in_text(write_in_text(doc), doc.path)
    if sc.text(d, "RESUME"):
        sc.set_text(d, "RESUME", None)
        if "RESUME" not in " ".join(notes):
            notes.append("RESUME has been removed: each run starts from scratch (with its own seeds).")
    sc.set_text(d, "DUMPTO", "dump.dmp")
    sc.set_value(d, "DUMPP", [max(float(dumpp), MIN_DUMPP)])
    if showers is not None:
        sc.set_value(d, "NSIMSH", [float(showers)])
    sc.set_seeds(d, [(-int(seed), 0)])
    return d


def _check_seeds(first: int, count: int) -> None:
    if first < 1 or first + count - 1 > MAX_SEED_PAIR:
        raise ValueError(f"penhmain has {MAX_SEED_PAIR} pre-calculated seed pairs: with {count} runs, the first one "
                         f"can be at most pair {MAX_SEED_PAIR - count + 1}")


def make_parallel(doc: InDocument, in_path: str | os.PathLike, dest: str | os.PathLike, n: int, *,
                  total_showers: float | None = None, each_showers: float | None = None, first_seed: int = 1,
                  dumpp: float = 60.0) -> BatchPlan:
    """N ejecuciones del mismo .in con semillas independientes (``total_showers``: repartidas entre todas;
    ``each_showers``: las de cada una; ninguna: las del .in en cada una, como MultiRuns)."""
    if n < 2:
        raise ValueError("At least two runs are needed")
    _check_seeds(first_seed, n)
    in_path = Path(in_path)
    notes: list[str] = []
    per = math.ceil(total_showers / n) if total_showers else each_showers
    width = max(2, len(str(n)))
    runs = []
    for i in range(n):
        seed = first_seed + i
        d = _prepare_doc(doc, showers=per, seed=seed, dumpp=dumpp, notes=notes)
        runs.append(RunPlan(f"run-{i + 1:0{width}d}", write_in_text(d), seed))
    return BatchPlan("paralelo", Path(dest), in_path, in_path.name, [Variant("", "", {}, runs)], per, dumpp,
                     notes=notes)


def make_campaign(doc: InDocument, in_path: str | os.PathLike, dest: str | os.PathLike, params: list[Param], *,
                  replicas: int = 1, showers: float | None = None, same_seeds: bool = False, first_seed: int = 1,
                  dumpp: float = 60.0) -> BatchPlan:
    """Una variante por cada combinación de los valores de ``params`` (uno o dos), cada una con ``replicas``
    ejecuciones en paralelo (``showers``: las lluvias de cada variante, repartidas entre sus ejecuciones)."""
    if not params or len(params) > 2:
        raise ValueError("A campaign changes one or two parameters")
    if any(not p.values for p in params):
        raise ValueError("Each parameter needs at least one value")
    combos = list(itertools.product(*[p.values for p in params]))
    replicas = max(1, int(replicas))
    total_runs = replicas if same_seeds else len(combos) * replicas
    _check_seeds(first_seed, total_runs)
    in_path = Path(in_path)
    notes: list[str] = []
    per = math.ceil(showers / replicas) if showers else None
    width = max(2, len(str(len(combos))))
    rwidth = max(2, len(str(replicas)))
    variants = []
    k = 0
    for i, combo in enumerate(combos):
        vd = parse_in_text(write_in_text(doc), doc.path)
        v_showers, v_dumpp = showers, dumpp
        for p, v in zip(params, combo):
            p.apply(vd, v)
            kw = p.keyword.strip().upper() if p.kind == "keyword" else ""
            if kw == "NSIMSH":  # las lluvias de esta variante (repartidas entre sus ejecuciones)
                v_showers = float(v)
            elif kw == "DUMPP":
                v_dumpp = float(v)
        v_per = math.ceil(v_showers / replicas) if v_showers else None
        label = ", ".join(p.text(v) for p, v in zip(params, combo))
        folder = f"v{i + 1:0{width}d}-" + "-".join(p.slug(v) for p, v in zip(params, combo))
        values = {p.name: (v if p.kind == "material" else float(v)) for p, v in zip(params, combo)}
        runs = []
        for r in range(replicas):
            seed = first_seed + (r if same_seeds else k)
            k += 1
            d = _prepare_doc(vd, showers=v_per, seed=seed, dumpp=v_dumpp, notes=notes)
            sub = f"{folder}/run-{r + 1:0{rwidth}d}" if replicas > 1 else folder
            runs.append(RunPlan(sub, write_in_text(d), seed, label, values))
        variants.append(Variant(folder, label, values, runs))
    if same_seeds:
        notes.append("All the variants use the same seeds: the differences between them have less noise, but their "
                      "results are not independent.")
    if any(p.kind == "keyword" and p.keyword.strip().upper() == "NSIMSH" for p in params):
        per = None  # cada variante, las suyas
    return BatchPlan("campana", Path(dest), in_path, in_path.name, variants, per, dumpp, params=params, notes=notes)


def check_variants(batch: BatchPlan, limit: int = 60, *, penhan: str | os.PathLike | None = None,
                   cttrack_fixed: bool = False) -> list[str]:
    """Lo que penhmain no aceptaría de cada variante (como al abrir su .in): errores de lectura (PMRDR0) y de las
    comprobaciones con su geometría (con sus PARINP). Una ejecución de cada variante (las demás solo cambian las
    semillas).

    0.23.2: after :func:`plan_files`, what it copies to the folder of each run is not missing: with protons, the ENDF
    files that are only in the database of penhan (the usual thing) made ARGUS refuse to prepare the runs, although
    it was going to copy them. ``penhan``: the database of PENHAN of ARGUS, if it is its penhmain (its limits)."""
    from ..pengeom.compiler import compile_geometry
    from ..pengeom.parser import load_geometry
    from .validate import solved_by_copy, validate_case

    out: list[str] = []
    folder = batch.in_path.parent
    geos: dict[tuple, object] = {}
    for v in batch.variants:
        if not v.runs or len(out) >= limit:
            break
        d = parse_in_text(v.runs[0].in_text, str(batch.in_path))
        who = v.label or v.folder or "the runs"
        errs = [x.message for x in d.diagnostics.errors]
        geo = None
        if d.model.ok and d.model.geomfn.strip():
            key = (d.model.geomfn.strip(), tuple(d.model.parinp_list()))
            if key not in geos:
                try:
                    gdoc = load_geometry(folder / key[0])
                    geos[key] = compile_geometry(gdoc, parinp=list(key[1]), base_dir=folder)
                except (OSError, ValueError) as exc:
                    geos[key] = str(exc)
            geo = geos[key]
            if isinstance(geo, str):
                errs.append(f"geometry file: {geo}")
                geo = None
            elif not geo.ok:
                errs += [f"geometry file: {x.message}" for x in geo.diagnostics.errors][:3]
        if d.model.ok:
            files = v.runs[0].files
            copied = {Path(it.name).name.lower() for it in files.items if it.status == "copy"} if files else set()
            nucs = {n for n in copied if n.endswith(".nuc")}
            errs += [x.message for x in validate_case(d, geo, folder, cttrack_fixed=cttrack_fixed, penhan=penhan).errors
                     if not solved_by_copy(x.message, x.code, copied, nucs)]
        out += [f"{who}: {e}" for e in errs[:4]]
    return out


def plan_files(batch: BatchPlan, *, database=None, extra_dirs=None, penhmain=None, endf_dir=None) -> None:
    """Qué hay que copiar a la carpeta de cada ejecución (lo que lea su .in, y penhmain), sin copiar nada."""
    from .simfolder import plan_folder

    if penhmain:
        from .programs import exe_info

        info = exe_info(penhmain)
        batch.exe_name = Path(penhmain).name
        batch.exe_system = info.system
    # Los nombres, como los entiende ese penhmain (uno de Linux o de macOS no entiende las rutas de Windows: 0.16.3).
    linux = batch.exe_system in ("linux", "macos", "script")
    for r in batch.runs:
        d = parse_in_text(r.in_text, str(batch.in_path))
        plan = plan_folder(batch.in_path, d, batch.dest / r.folder, database=database, extra_dirs=extra_dirs,
                           penhmain=penhmain, endf_dir=endf_dir, linux=linux)
        plan.items = [it for it in plan.items if it.kind != "in"]  # el .in de cada ejecución lo escribe ARGUS
        r.files = plan


# ---------------------------------------------------------------------------------------------------------------------
# Órdenes para lanzarlas
# ---------------------------------------------------------------------------------------------------------------------

def _sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def _sh_single(s: str) -> str:
    """Nombre para una orden de sh que va entre comillas dobles: entre comillas simples de sh."""
    return "'" + s.replace("'", "'\\''").replace('"', '\\"') + "'"


def _dq(s: str) -> str:
    """Texto para ir entre comillas dobles en sh."""
    return "".join("\\" + ch if ch in '"$`\\' else ch for ch in s)


def launch_sh(batch: BatchPlan, jobs: int) -> str:
    folders = " ".join(_sh_quote(r.folder) for r in batch.runs)
    exe = batch.exe_name if batch.exe_system != "windows" else "penhmain"
    # Dentro de la orden entre comillas simples de «sh -c»: nombres entre comillas dobles. Una carpeta que ya se
    # lanzó (tiene su salida o sus resultados) no se vuelve a lanzar: empezaría desde cero encima de lo que hay.
    inner = (f'cd "$1" || exit 1; if [ -e {OUTPUT_NAME} ] || [ -e penhmain-res.dat ]; then '
             f'echo "Already launched (not launched again): $1"; else ./"{_dq(exe)}" < "{_dq(batch.in_name)}" '
             f'> {OUTPUT_NAME} 2>&1; echo "Finished: $1"; fi')
    return f"""#!/bin/sh
# Generated by ARGUS: launches the {len(batch.runs)} simulations of this folder, {jobs} at a time (Linux, macOS or WSL).
# Usage: sh launch.sh [how many at a time]
# Each one writes its results in its folder; ARGUS shows them as they come (Results → Open the results of a
# folder… and choose this one). Those already launched (they have {OUTPUT_NAME} or penhmain-res.dat) are not launched
# again.
cd "$(dirname "$0")" || exit 1
J=${{1:-{jobs}}}
export GFORTRAN_UNBUFFERED_PRECONNECTED=y
export PENHAN_JOBS=1  # (PENHAN 2026.5: each simulation is a single process)
for d in {folders}; do printf '%s\\n' "$d"; done | xargs -P "$J" -I{{}} sh -c {_sh_quote(inner)} _ {{}}
"""


def launch_ps1(batch: BatchPlan, jobs: int) -> str:
    folders = ", ".join("'" + r.folder.replace("/", "\\").replace("'", "''") + "'" for r in batch.runs)
    in_name = batch.in_name.replace("'", "''")
    # Start-Process une los argumentos con espacios sin comillas: se le pasa una sola cadena ya entrecomillada, y la
    # carpeta de cada ejecución como carpeta de trabajo (WSL empieza en la misma carpeta, vista desde Linux).
    if batch.with_wsl:
        sh_cmd = (f"GFORTRAN_UNBUFFERED_PRECONNECTED=y PENHAN_JOBS=1 ./{_sh_single(batch.exe_name)} "
                  f"< {_sh_single(batch.in_name)} > {OUTPUT_NAME} 2>&1")
        args = f'-e sh -c "{sh_cmd}"'.replace("'", "''")
        start = (f"Start-Process -FilePath 'wsl.exe' -ArgumentList '{args}' -WorkingDirectory $dir "
                 "-WindowStyle Hidden -PassThru")
        what = "with WSL (Linux penhmain)"
    else:
        exe = (batch.exe_name if batch.exe_system == "windows" else "penhmain.exe").replace("'", "''")
        # cmd /c quita la primera y la última comilla: todo entre un par de comillas más (nombres con espacios o
        # paréntesis, como «penhmain (1).exe»).
        args = f'/c ""{exe}" < "{in_name}" > {OUTPUT_NAME} 2>&1"'
        start = (f"Start-Process -FilePath 'cmd.exe' -ArgumentList '{args}' -WorkingDirectory $dir "
                 "-WindowStyle Hidden -PassThru")
        what = "with the Windows penhmain"
    n = len(batch.runs)
    return f"""# Generated by ARGUS: launches the {n} simulations of this folder, {jobs} at a time, {what}.
# Usage: launch.bat (or, in PowerShell: .\\launch.ps1 -Jobs 4)
# Those already launched (they have {OUTPUT_NAME} or penhmain-res.dat) are not launched again.
param([int]$Jobs = {jobs})
$env:GFORTRAN_UNBUFFERED_PRECONNECTED = 'y'
$env:PENHAN_JOBS = '1'  # (PENHAN 2026.5: each simulation is a single process)
$env:PENHAN_NOPAUSE = '1'
Set-Location -LiteralPath $PSScriptRoot
if ($PSScriptRoot.StartsWith('\\\\')) {{
    Write-Host 'This folder is on the network (\\\\server\\...): cmd.exe and WSL cannot work in it.'
    Write-Host 'Copy it to a disk of this computer or map it to a drive letter.'
    exit 1
}}
$runs = @({folders})
$procs = @()
foreach ($r in $runs) {{
    $dir = Join-Path $PSScriptRoot $r
    $out = Join-Path $dir '{OUTPUT_NAME}'
    $res = Join-Path $dir 'penhmain-res.dat'
    if ((Test-Path -LiteralPath $out) -or (Test-Path -LiteralPath $res)) {{
        Write-Host "Already launched (not launched again): $r"
        continue
    }}
    while (@($procs | Where-Object {{ -not $_.HasExited }}).Count -ge $Jobs) {{ Start-Sleep -Seconds 2 }}
    $procs += {start}
    Write-Host "Launched: $r"
}}
if ($procs.Count) {{ $procs | Wait-Process }}
Write-Host 'All finished.'
"""


LAUNCH_BAT = """@echo off
rem Generated by ARGUS: launches the simulations of this folder (launch.ps1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch.ps1" %*
pause
"""
# Como launch.bat: con la política de guiones de Windows por defecto, «.\\combine.ps1» no se ejecuta (0.16.3).
COMBINE_BAT = """@echo off
rem Generated by ARGUS: combines the runs with penhmain-sum (combine.ps1).
rem Usage: combine.bat {usage} (or drag penhmain-sum onto this file)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0combine.ps1" %*
pause
"""


def combine_scripts(batch: BatchPlan) -> dict[str, str]:
    """Órdenes para combinar las ejecuciones de cada variante con penhmain-sum (en una carpeta nueva «sum»)."""
    out = {}
    groups = [(v.folder, [r for r in v.runs]) for v in batch.variants if len(v.runs) > 1]
    if not groups:
        return out
    sh = ["#!/bin/sh", "# Generated by ARGUS: combines the dump files of the runs with penhmain-sum (in “sum”).",
          "# Usage: sh combine.sh /path/to/penhmain-sum",
          'SUM=${1:-penhmain-sum}',
          'case "$SUM" in /*) ;; */*) SUM="$PWD/$SUM";; *) SUM="$(command -v "$SUM" || echo "$PWD/$SUM")";; esac',
          'cd "$(dirname "$0")" || exit 1',
          '[ -x "$SUM" ] || { echo "penhmain-sum not found: $SUM"; exit 1; }']
    ps = ["# Generated by ARGUS: combines the dump files of the runs with penhmain-sum (in “sum”).",
          "# Usage: combine.bat C:\\path\\penhmain-sum.exe (or, in PowerShell: .\\combine.ps1 -Sum "
          "C:\\path\\penhmain-sum.exe)",
          "param([string]$Sum = 'penhmain-sum.exe')",
          "if (Test-Path -LiteralPath $Sum) { $Sum = (Resolve-Path -LiteralPath $Sum).Path }",
          "elseif (-not (Get-Command $Sum -ErrorAction SilentlyContinue)) { Write-Host \"penhmain-sum not found: "
          "$Sum\"; exit 1 }",
          "Set-Location -LiteralPath $PSScriptRoot"]
    # penhmain-sum acaba con el código 0 aunque no haya podido combinar («Inconsistent dump file format», otro título)
    # y crea vacío el volcado que falta (OPEN sin STATUS): antes se mira que cada ejecución tenga su volcado completo
    # y después, que haya escrito el resumen y su «***  END  ***». Si falla, la carpeta «sum» (que crea el guion) se
    # renombra, para poder volver a combinar (duodécima revisión: decía «Combinadas» y no dejaba repetir).
    for folder, runs in groups:
        base = folder or "."
        target = f"{base}/sum" if folder else "sum"
        depth = "../" * (target.count("/") + 1)
        dumps = [depth + r.folder + "/dump.dmp" for r in runs]
        own = [r.folder + "/dump.dmp" for r in runs]
        sh.append("argus_ok=1")
        sh.append("for f in " + " ".join(_sh_quote(d) for d in own) + "; do")
        sh.append("  tail -c 400 \"$f\" 2>/dev/null | grep -q '[*][*][*] END [*][*][*]' || { echo \"There is no "
                  f"complete dump file yet in $f: {target} is not combined.\"; argus_ok=0; argus_fail=1; }}")
        sh.append("done")
        sh.append('if [ "$argus_ok" = 1 ]; then')
        sh.append(f"  mkdir {_sh_quote(target)} 2>/dev/null || {{ echo '{target} already exists: it is left as it "
                  "is.'; exit 1; }")
        listing = "\\n".join(dumps)
        sh.append(f"  if (cd {_sh_quote(target)} && printf '{listing}\\n' | \"$SUM\" > penhmain-sum.out 2>&1) && "
                  f"[ -f {_sh_quote(target + '/penhmain-res.dat')} ] && "
                  f"grep -q '[*][*][*]  END  [*][*][*]' {_sh_quote(target + '/penhmain-sum.out')}; then")
        sh.append(f"    echo 'Combined in {target}'")
        sh.append("  else")
        sh.append(f"    argus_bad={_sh_quote(target)}-failed-$(date +%Y%m%d-%H%M%S)")
        sh.append(f"    mv {_sh_quote(target)} \"$argus_bad\" && echo \"penhmain-sum has failed: see "
                  "$argus_bad/penhmain-sum.out\"")
        sh.append("    argus_fail=1")
        sh.append("  fi")
        sh.append("fi")
        win_target = target.replace("/", "\\")
        leaf = win_target.rsplit("\\", 1)[-1]
        parent = win_target[:-len(leaf)]
        win_own = ",".join("'" + d.replace("/", "\\") + "'" for d in own)
        ps.append("$argusOk = $true")
        ps.append(f"foreach ($f in @({win_own})) {{ if (-not ((Test-Path -LiteralPath $f) -and ((Get-Content "
                  "-LiteralPath $f -Tail 3) -match '\\*\\*\\* END \\*\\*\\*'))) { Write-Host ('There is no "
                  f"complete dump file yet in ' + $f + ': {win_target} is not combined.'); $argusOk = $false; "
                  "$argusFail = $true } }")
        ps.append("if ($argusOk) {")
        ps.append(f"  if (Test-Path -LiteralPath '{win_target}') {{ Write-Host '{win_target} already exists: it is "
                  "left as it is.'; exit 1 }")
        ps.append(f"  New-Item -ItemType Directory -Path '{win_target}' | Out-Null")
        ps_list = "`n".join(d.replace("/", "\\") for d in dumps)
        ps.append(f"  Push-Location -LiteralPath '{win_target}'; \"{ps_list}\" | & $Sum > penhmain-sum.out 2>&1; "
                  "Pop-Location")
        ps.append(f"  if ((Test-Path -LiteralPath '{win_target}\\penhmain-res.dat') -and (Select-String -LiteralPath "
                  f"'{win_target}\\penhmain-sum.out' -SimpleMatch '***  END  ***' -Quiet)) {{ Write-Host 'Combined "
                  f"in {win_target}' }}")
        ps.append(f"  else {{ $bad = '{leaf}-failed-' + (Get-Date -Format 'yyyyMMdd-HHmmss'); Rename-Item "
                  f"-LiteralPath '{win_target}' -NewName $bad; Write-Host ('penhmain-sum has failed: see "
                  f"{parent}' + $bad + '\\penhmain-sum.out'); $argusFail = $true }}")
        ps.append("}")
    sh.append('exit "${argus_fail:-0}"')
    ps.append("if ($argusFail) { exit 1 }")
    out["combine.sh"] = "\n".join(sh) + "\n"
    if batch.with_wsl:
        # penhmain (y penhmain-sum) de Linux en Windows: se combina con combine.sh dentro de WSL.
        out["combine.ps1"] = ("# Generated by ARGUS: combines with the Linux penhmain-sum (WSL) using combine.sh.\n"
                              "# Usage: combine.bat /linux/path/to/penhmain-sum (or, in PowerShell: .\\combine.ps1 "
                              "-Sum /linux/path/to/penhmain-sum)\n"
                              "param([string]$Sum = 'penhmain-sum')\n"
                              "wsl.exe --cd $PSScriptRoot -e sh combine.sh $Sum\n")
        out["combine.bat"] = COMBINE_BAT.format(usage="/linux/path/to/penhmain-sum")
    else:
        out["combine.ps1"] = "\n".join(ps) + "\n"
        out["combine.bat"] = COMBINE_BAT.format(usage="C:\\path\\penhmain-sum.exe")
    return out


def manifest(batch: BatchPlan) -> dict:
    """El índice de la carpeta: lo lee la ventana de resultados para encontrar y comparar las ejecuciones."""
    base = {"argus": 1, "kind": batch.kind, "input": batch.in_name, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "dumpp": batch.dumpp, "showers_per_run": batch.showers}
    if batch.kind == "paralelo":
        base["runs"] = [{"folder": r.folder, "seed": [-r.seed, 0]} for r in batch.runs]
        return base
    base["parameters"] = [{"name": p.name, "kind": p.kind, "keyword": p.keyword.strip(), "index": p.index,
                           "number": p.number, "unit": p.unit,
                           "values": [v if p.kind == "material" else float(v) for v in p.values]}
                          for p in batch.params]
    base["runs"] = [{"folder": v.folder, "label": v.label, "values": v.values,
                     "runs": [r.folder for r in v.runs] if len(v.runs) > 1 else []} for v in batch.variants]
    return base


def sub_manifest(v: Variant, batch: BatchPlan) -> dict:
    """Índice de las ejecuciones en paralelo de una variante de la campaña."""
    return {"argus": 1, "kind": "paralelo", "input": batch.in_name, "label": v.label,
            "runs": [{"folder": r.folder.split("/", 1)[1], "seed": [-r.seed, 0]} for r in v.runs]}


# ---------------------------------------------------------------------------------------------------------------------
# Escribir
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class Written:
    created: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)  # ya existían: no se han tocado
    failed: list[str] = field(default_factory=list)
    cancelled: bool = False


def write_batch(batch: BatchPlan, jobs: int, progress: Callable[[int, int, str], None] | None = None,
                cancel: Callable[[], bool] | None = None) -> Written:
    """Crea las carpetas, copia lo que necesita cada ejecución, escribe sus .in, las órdenes y el índice.

    Nunca sobrescribe: lo que ya exista se deja como está (y se cuenta en ``skipped``).
    """
    from ..core.files import latin1_text, write_new
    from .simfolder import execute

    w = Written()
    batch.dest.mkdir(parents=True, exist_ok=True)
    runs = batch.runs
    total = len(runs)

    def put(path: Path, data: bytes, executable: bool = False) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if write_new(path, data, executable=executable):
                w.created.append(path)
            else:
                w.skipped.append(path)
        except OSError as exc:
            w.failed.append(f"{path.name}: {exc.strerror or exc}")

    for i, r in enumerate(runs):
        if cancel is not None and cancel():
            w.cancelled = True
            break
        if progress is not None:
            progress(i, total, r.folder)
        folder = batch.dest / r.folder
        folder.mkdir(parents=True, exist_ok=True)
        put(folder / batch.in_name, latin1_text(r.in_text)[0].encode("latin-1", errors="replace"))
        if r.files is not None:
            copied = execute(r.files, cancel=cancel)
            w.created.extend(copied)
            if r.files.cancelled:
                w.cancelled = True
                break
            w.failed.extend(f"{r.folder}/{it.name}: {it.note}" for it in r.files.failed)
    if progress is not None:
        progress(total, total, "")
    if w.cancelled:
        return w
    put(batch.dest / "launch.sh", launch_sh(batch, jobs).encode("utf-8"), executable=True)
    put(batch.dest / "launch.ps1", _ps1_bytes(launch_ps1(batch, jobs)))
    put(batch.dest / "launch.bat", LAUNCH_BAT.replace("\n", "\r\n").encode("latin-1"))
    for name, text in combine_scripts(batch).items():
        if name.endswith(".ps1"):
            data = _ps1_bytes(text)
        elif name.endswith(".bat"):  # como launch.bat: fin de línea de Windows y solo ASCII
            data = text.replace("\n", "\r\n").encode("latin-1")
        else:
            data = text.encode("utf-8")
        put(batch.dest / name, data, executable=name.endswith(".sh"))
    name = MANIFEST_PARALLEL if batch.kind == "paralelo" else MANIFEST_CAMPAIGN
    put(batch.dest / name, json.dumps(manifest(batch), ensure_ascii=False, indent=2).encode("utf-8"))
    if batch.kind == "campana":
        for v in batch.variants:
            if len(v.runs) > 1:
                put(batch.dest / v.folder / MANIFEST_PARALLEL,
                    json.dumps(sub_manifest(v, batch), ensure_ascii=False, indent=2).encode("utf-8"))
    return w


def _ps1_bytes(text: str) -> bytes:
    """Windows PowerShell 5.1 lee como ANSI los .ps1 sin BOM: UTF-8 con BOM (y fin de línea de Windows)."""
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")


def default_batch_folder(in_path: str | os.PathLike, kind: str) -> Path:
    """A new folder next to the .in: "case-parallel" or "case-campaign" (with a number if it exists). ``kind``: the
    kind of the batch ('paralelo' or 'campana')."""
    p = Path(in_path)
    word = BATCH_FOLDER_WORDS.get(kind, kind)
    base = p.parent / f"{p.stem}-{word}"
    cand, k = base, 2
    while cand.exists():
        cand = p.parent / f"{p.stem}-{word}{k}"
        k += 1
    return cand


def parse_values(text: str) -> list[float]:
    """«50 100 150», «50; 100», «0,5 1,5» (coma decimal), «50:150:25» (de 50 a 150 de 25 en 25) o «50-150/5»
    (5 valores)."""
    out: list[float] = []
    toks: list[str] = []
    for tok in text.replace(";", " ").split():
        # La coma es decimal («0,5»); varias comas en un mismo trozo separan valores («50,100,150»).
        if tok.count(",") == 1 and "." not in tok:
            toks.append(comma_number(tok))  # «1,000»: ambiguous (ValueError)
        else:
            toks.extend(t for t in tok.split(",") if t)
    for tok in toks:
        tok = tok.strip()
        if not tok:
            continue
        if tok.count(":") == 2:
            a, b, c = (float(x) for x in tok.split(":"))
            if c <= 0 or b < a:
                raise ValueError(f"“{tok}”: from A to B in steps of C (A:B:C)")
            n = int(math.floor((b - a) / c + 1e-9)) + 1
            out.extend(a + k * c for k in range(n))
        elif "/" in tok and "-" in tok[1:]:
            rng, n = tok.split("/")
            i = rng.index("-", 1)
            a, b = float(rng[:i]), float(rng[i + 1:])
            m = int(n)
            if m < 2:
                raise ValueError(f"“{tok}”: at least 2 values")
            out.extend(a + (b - a) * k / (m - 1) for k in range(m))
        else:
            out.append(float(tok))
    return out


__all__ = ["BatchPlan", "MANIFEST_CAMPAIGN", "MANIFEST_PARALLEL", "Param", "RunPlan", "Variant", "Written",
           "check_variants", "combine_scripts", "default_batch_folder", "launch_ps1", "launch_sh", "make_campaign",
           "make_parallel", "manifest", "parse_values", "plan_files", "write_batch"]
