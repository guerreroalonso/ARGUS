"""Oráculo diferencial con ejecuciones completas (0.22.4, ADR-035).

Hace variantes al azar de un caso (valores cambiados y palabras clave añadidas), ejecuta con cada una el penhmain real
con pocas lluvias y compara cómo acaba (``*** END ***``, un IRETRN, una caída o un cuelgue) con lo que ARGUS dice
antes de ejecutar (los errores del lector, de ``validate_case`` y de la sesión, como el diálogo «Ejecutar»).

Uso::

    python tools/run_oracle.py CARPETA/caso.in --out /tmp/oraculo --n 200 --seed 1 [--penhmain RUTA]
        [--showers 20] [--timeout 45] [--jobs 4] [--compare-only]

Cada variante va en ``OUT/vNNNN`` con su ``.in``, la salida de penhmain (``oracle-out.txt``) y
``oracle-result.json``; si se interrumpe, se sigue donde se quedó. Los ficheros del caso (geometría, ``.mat``, ENDF…)
se **copian** a la carpeta de cada variante para ejecutarla y compararla, y se borran después: nunca se enlazan, porque
penhmain escribe sus salidas (``geometry.rep``, los ``.dat``…) sobre lo que encuentra y un enlace las escribiría en la
carpeta del caso. ``--compare-only`` solo vuelve a comparar (tras cambiar ARGUS). Una diferencia
no es por fuerza un fallo de ARGUS: ARGUS da por error lo que en penhmain es comportamiento indefinido (un campo para
una etiqueta que no existe: escribe fuera de sus tablas) aunque esa vez acabe, y penhmain puede pasar del tiempo por
ser lento (los hadrones tardan en inicializarse). Las que hubo en la revisión de 0.22.4 se explican en ADR-035.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from argus.penhan.keywords import ORDER, SPEC  # noqa: E402

REAL = [0, -1, 0.5, 1, 5, 10, 45, 90, 180, 181, 360, -20, 50, 1e3, -1e4, 1e4, 1e5, 1e6, 1e7, 2e8, 1e9, 1e10]
INT = [-1, 0, 1, 2, 10, 100, 1000, 1001, 5000]
ENERGY = [0, 50, 55, 100, 1e3, 1e4, 1e5, 1.00005e5, 1.01e5, 1e6, 1e7, 2e7, 2e8, 1e9]
SEEDS = [(1, 1), (0, 0), (0, 5), (5, 0), (-1, 5), (-2000, 1), (2147483563, 2147483399), (12345, 54321)]
SKIP = {"TITLE", "GEOMFN", "MFNAME", "NSIMSH", "TIME", "DUMPTO", "DUMPP", "RESUME", "LTRACK", "SRNUCL", "IPSFN",
        "EDSPC", "ADSPC", "IDSPC", "IDPSF", "IDFLNC", "IDAGE", "EPROF"}
# Lo que no se copia de la carpeta del caso: salidas de penhmain y de ARGUS, y lo que penhmain no lee.
NOT_INPUTS = (".dat", ".trk", ".dmp", ".out", ".rep", ".txt", ".log", ".bak", ".in", ".sh", ".bat", ".exe", ".x",
              ".json", ".png", ".pdf")
OUT_TXT, RESULT = "oracle-out.txt", "oracle-result.json"


def _f(v) -> str:
    return repr(v) if isinstance(v, float) else str(v)


def _labels(case: Path) -> list[str]:
    """Etiquetas de los cuerpos de la geometría del caso, y algunas que no existen."""
    out = ["0", "'XXXX'", "-1"]
    try:
        from argus.session import open_case

        cf = open_case(case)
        geo = cf.session.geo if cf.session is not None and cf.session.ok else None
        for b in getattr(geo, "bodies", []) or []:
            lab = str(getattr(b, "label", "")).strip()
            if lab:
                out.append(f"'{lab}'")
    except Exception:  # noqa: BLE001 - sin geometría, solo las inventadas
        pass
    return out


def _kw(line: str) -> str:
    return line[:6].strip()


def _new_values(kw: str, rng: random.Random, labels: list[str]) -> str | None:
    spec = SPEC.get(kw)
    if spec is None:
        return None
    if kw == "RSEED":
        a, b = rng.choice(SEEDS)
        return f"{a} {b}"
    vals = []
    if spec.mode == "body" or kw in ("DSMAX", "EABSB", "EABSBH", "EFIELD", "BFIELD", "IFORCE", "IBRSPL", "IXRSPL"):
        vals.append(rng.choice(labels))
    elif spec.mode != "list":
        return None
    energies = kw in ("SENERG", "SPECTR", "SLINES", "MSIMPA", "MSIMPH", "EABSB", "EABSBH", "NBE", "ENDETC", "ADENER",
                      "IMPDET", "EPMAX")
    for k in spec.kinds:
        if k == "int":
            vals.append(_f(rng.choice(INT)))
        elif k == "real":
            vals.append(_f(rng.choice(ENERGY if energies else REAL)))
    return " ".join(vals)


def mutate(lines: list[str], rng: random.Random, labels: list[str]) -> tuple[list[str], list[str]]:
    lines = list(lines)
    done: list[str] = []
    for _ in range(rng.choice([1, 1, 2, 3])):
        present = [i for i, ln in enumerate(lines) if _kw(ln) in SPEC and _kw(ln) not in SKIP]
        if present and rng.random() < 0.6:  # cambiar los valores de una línea
            i = rng.choice(present)
            kw = _kw(lines[i])
            vals = _new_values(kw, rng, labels)
            if vals is None:
                continue
            old = lines[i][7:].split("[")[0].split()
            new = vals.split()
            if old and len(new) == len(old) and rng.random() < 0.6:  # solo uno de los valores
                j = rng.randrange(len(old))
                old[j] = new[j]
                new = old
            comment = lines[i][lines[i].index("["):] if "[" in lines[i] else ""
            if rng.random() < 0.1:  # sin el comentario: con una etiqueta al final, FWORD no acaba (ARGUS lo dice)
                comment = ""
            lines[i] = f"{kw.ljust(6)} {' '.join(new)}" + (f"    {comment}" if comment else "")
            done.append(f"{kw}={' '.join(new)}" + ("" if comment else " (no comment)"))
        else:  # añadir una línea donde la leería penhmain
            have = {_kw(ln) for ln in lines}  # repetir lo que no se repite ya lo prueba fuzz_in_reader
            kw = rng.choice([k for k in SPEC if k not in SKIP and (SPEC[k].repeat or k not in have)])
            vals = _new_values(kw, rng, labels)
            if vals is None:
                continue
            rank = ORDER[kw]
            at = len(lines)
            for i, ln in enumerate(lines):
                k = _kw(ln)
                if k in ORDER and ORDER[k] > rank and k not in ("TITLE",):
                    at = i
                    break
            bare = rng.random() < 0.1
            lines.insert(at, f"{kw.ljust(6)} {vals}" + ("" if bare else "    [run_oracle]"))
            done.append(f"+{kw} {vals}" + (" (no comment)" if bare else ""))
    return lines, done


def _prepare(case: Path, out: Path, showers: int, time_limit: float) -> list[str]:
    raw = case.read_bytes().decode("latin-1").replace("\r\n", "\n").split("\n")
    keep = []
    for ln in raw:
        k = _kw(ln)
        if k in ("DUMPTO", "DUMPP", "RESUME", "LTRACK"):
            continue
        if k == "NSIMSH":
            ln = f"NSIMSH {showers}"
        elif k == "TIME":
            ln = f"TIME   {time_limit:g}"
        keep.append(ln)
    if not any(_kw(ln) == "NSIMSH" for ln in keep):
        keep.append(f"NSIMSH {showers}")
    out.mkdir(parents=True, exist_ok=True)
    return keep


def _inputs(case: Path) -> list[Path]:
    """Los ficheros de la carpeta del caso que penhmain puede leer (se copian a cada variante)."""
    return [f for f in sorted(case.parent.iterdir()) if f.is_file() and not f.name.lower().endswith(NOT_INPUTS)]


def _copy_inputs(case: Path, d: Path) -> list[Path]:
    out = []
    for f in _inputs(case):
        dst = d / f.name
        if not dst.exists():
            shutil.copyfile(f, dst)  # una copia: nunca un enlace (penhmain escribiría a través de él)
            out.append(dst)
    return out


def _clean(d: Path, keep: str) -> None:
    for f in d.iterdir():
        if f.is_file() and f.name not in (keep, OUT_TXT, RESULT):
            f.unlink(missing_ok=True)


def run_one(exe: str, case: Path, d: Path, text: str, done: list[str], timeout: float) -> dict:
    if (d / RESULT).exists():
        return json.loads((d / RESULT).read_text())
    d.mkdir(parents=True, exist_ok=True)
    inp = d / case.name
    inp.write_text(text, encoding="latin-1")
    _copy_inputs(case, d)
    kw = {}
    if os.name == "posix":
        import resource

        def lim():  # que una variante no se coma la memoria
            resource.setrlimit(resource.RLIMIT_AS, (3_000_000_000, 3_000_000_000))
        kw["preexec_fn"] = lim
    extra = ""
    with open(d / OUT_TXT, "wb") as fo, open(inp, "rb") as fi:
        try:
            p = subprocess.run([exe], stdin=fi, cwd=d, stdout=fo, stderr=subprocess.STDOUT, timeout=timeout, **kw)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc, extra = None, "\n[TIMEOUT]"
    size = os.path.getsize(d / OUT_TXT)
    with open(d / OUT_TXT, "rb") as fi:
        head = fi.read(3000).decode("latin-1")
        fi.seek(max(0, size - 3000))
        tail = fi.read().decode("latin-1") + extra
    if size > 1_000_000:
        os.truncate(d / OUT_TXT, 1_000_000)
    tail = (head if "IRETRN" in head and "IRETRN" not in tail else "") + tail
    _clean(d, case.name)  # las salidas y las copias: que no ocupen
    r = {"rc": rc, "end": "*** END ***" in tail, "tail": tail[-1500:], "mut": done}
    (d / RESULT).write_text(json.dumps(r))
    return r


def predict(inp: Path) -> list[tuple[int | None, str]]:
    """Los errores que ARGUS da antes de ejecutar, como el diálogo «Ejecutar»."""
    from argus.penhan.validate import validate_case
    from argus.session import open_case

    cf = open_case(inp)
    doc = cf.input_doc
    geo = cf.session.geo if cf.session is not None and cf.session.ok else None
    errs = [x for x in doc.diagnostics if x.severity == 2]
    errs += [x for x in validate_case(doc, geo, inp.parent) if x.severity == 2]
    if cf.session is not None and not cf.session.ok:
        errs += [x for x in cf.session.diagnostics if x.severity == 2]
    return [(x.code, x.message) for x in errs]


def outcome(r: dict) -> str | int:
    m = re.search(r"IRETRN *= *(\d+)", r["tail"])
    if m:
        return int(m.group(1))
    if r["end"]:
        return "END"
    return "TIMEOUT" if "[TIMEOUT]" in r["tail"] else "CRASH"


def agrees(real, pred) -> bool:
    codes = {c for c, _ in pred}
    if real == "END":
        return not pred
    if isinstance(real, int):
        return real in codes
    if real == "TIMEOUT":
        return any(w in t for _, t in pred for w in ("hang", "without end", "infinite loop"))
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("case", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--penhmain", default=os.environ.get("ARGUS_PENHMAIN"))
    ap.add_argument("--showers", type=int, default=20)
    ap.add_argument("--time", type=float, default=20.0)
    ap.add_argument("--timeout", type=float, default=45.0)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--compare-only", action="store_true")
    args = ap.parse_args()
    case = args.case.resolve()
    base = _prepare(case, args.out, args.showers, args.time)
    rng = random.Random(args.seed)
    labels = _labels(case)
    jobs = []
    for k in range(args.n):
        lines, done = mutate(base, rng, labels)
        jobs.append((args.out / f"v{k:04d}", "\n".join(lines) + "\n", done))
    if not args.compare_only:
        if not args.penhmain:
            ap.error("give --penhmain or set ARGUS_PENHMAIN")
        with ThreadPoolExecutor(args.jobs) as ex:
            list(ex.map(lambda j: run_one(args.penhmain, case, j[0], j[1], j[2], args.timeout), jobs))
    agree = 0
    report = []
    for d, _, done in jobs:
        if not (d / RESULT).exists():
            continue
        r = json.loads((d / RESULT).read_text())
        real = outcome(r)
        _copy_inputs(case, d)  # ARGUS lee la geometría y las cabeceras de los .mat, como en la carpeta del caso
        try:
            pred = predict(d / case.name)
        except Exception as exc:  # noqa: BLE001
            pred = [("EXC", repr(exc))]
        finally:
            _clean(d, case.name)
        ok = agrees(real, pred)
        agree += ok
        report.append({"variant": d.name, "mutations": done, "penhmain": real, "argus": pred, "agree": ok})
        if not ok:
            print(f"{d.name} {done} penhmain={real}")
            for c, t in pred:
                print(f"      ARGUS {c}: {t[:150]}")
    (args.out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"{agree}/{len(report)} variants: ARGUS predicts what penhmain does")
    return 0 if agree == len(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
