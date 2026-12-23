"""Construye el ejecutable de ARGUS de este sistema y su paquete para distribuirlo (0.17.0, ADR-022).

Con el Python del entorno de ARGUS (``uv sync --frozen --no-dev``) y PyInstaller instalado en él:

    python packaging/construir.py --penhan PAQUETE-DE-PENHAN

1. Dibuja los iconos (``packaging/iconos.py``).
2. PyInstaller (``packaging/argus.spec``): ``dist/ARGUS``.
3. 0.23.0 (ADR-036): pone PENHAN 2026.5 (el penhan mejorado de Rafael: penhmain, penhmat, penhmain-sum, los dos
   programas de la tarjeta gráfica y su base de datos) en ``dist/ARGUS/penhan``, sacado del paquete de PENHAN de
   este sistema (``--penhan``: el .zip portable de Windows, el .run de Linux o una carpeta ya extraída). El paquete
   tiene que ser el de ``packaging/penhan.lock`` (su SHA-256); PENELOPE no va nunca en el repositorio de ARGUS, solo
   en sus paquetes.
4. Comprueba el ejecutable: lo abre con ``--comprobar`` (``argus.comprobar``, que también ejecuta el penhmain de
   PENHAN) y exige que todo salga bien.
5. Hace el paquete, en ``dist/paquetes``:

   * Windows: un instalador de Inno Setup (``packaging/windows/argus.iss``), con PENHAN como componente (marcado);
   * Linux: un .tar.gz con la carpeta de ARGUS (y ``ARGUS/penhan``), ``instalar.sh`` (menú de aplicaciones) y el
     icono.

   Con cada paquete va ``LEEME.txt`` (cómo instalarlo y abrirlo la primera vez).

   0.23.0: solo Windows y Linux (Rafael, 14-12-2026: «centrémonos a partir de ahora solo en las versiones de Windows
   y de Linux»); el paquete de macOS ya no se hace.

Paquetes con contraseña: si la variable de entorno ``ARGUS_CLAVE`` tiene una, el instalador de Windows la pide y
lleva los ficheros cifrados y en Linux sale un .7z cifrado (también los nombres de dentro) con el .tar.gz dentro.

Opciones: ``--sin-comprobar``; ``--solo-paquete`` (usa el ``dist`` que ya hay); ``--sin-numba`` (el paquete no lleva
Numba y la comprobación no lo exige); ``--iscc RUTA`` (el ISCC.exe de Inno Setup, si no está en su sitio de
siempre); ``--penhan RUTA`` (o la variable ``ARGUS_PENHAN_PAQUETE``); ``--sin-penhan`` (un paquete sin PENHAN: se
usa el penhmain de cada usuario); ``--penhan-otro`` (acepta un paquete de PENHAN que no es el de ``penhan.lock`` y
dice su SHA-256, para ponerlo en él).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = ROOT / "build"
PACKAGES = DIST / "paquetes"
README = ROOT / "packaging" / "LEEME.txt"  # (the release notes of the workflow: that name stays)
SHIPPED_README = "README.txt"  # its name in the packages (0.18.0: the interface is in English)
NAME = "ARGUS"
PASSWORD_ENV = "ARGUS_CLAVE"
PASSWORD_RE = re.compile(r"[A-Za-z0-9._,;:!?@#%+=*/-]{8,64}")
# 0.23.0 (ADR-036): PENHAN 2026.5 inside the packages.
PENHAN_LOCK = ROOT / "packaging" / "penhan.lock"
PENHAN_ENV = "ARGUS_PENHAN_PAQUETE"
PENHAN_DIR = "penhan"  # dist/ARGUS/penhan: where argus.penhan.bundle looks for it
PENHAN_PROGRAMS = ("penhmain", "penhmat", "penhmain-sum", "penhan-gpu-rapido", "penhan-gpu-exacto")
PENHAN_REQUIRED = ("penhmain", "penhmat")
PENHAN_PARTS = ("database", "doc", "src", "examples")  # (not gscripts, penhan-console.bat, sampler, stabil...)
PENHAN_MANIFEST = "argus-penhan.json"  # = argus.penhan.bundle.MANIFEST


class BuildError(SystemExit):
    def __init__(self, message: str):
        super().__init__(f"construir.py: {message}")


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def system_label() -> str:
    """«Windows» o «Linux-x86_64» (lo que va en el nombre del paquete). 0.23.0: macOS ya no se empaqueta."""
    if sys.platform == "win32":
        return "Windows"
    if sys.platform == "darwin":
        raise BuildError("desde 0.23.0 solo se hacen los paquetes de Windows y de Linux (ADR-036)")
    return f"Linux-{platform.machine() or 'x86_64'}"


def penhan_system() -> str:
    """La clave de ``penhan.lock`` de este sistema: «windows» o «linux»."""
    return "windows" if sys.platform == "win32" else "linux"


def package_password() -> str | None:
    """La contraseña de ``ARGUS_CLAVE`` (o None). Solo caracteres que no den problemas en ninguno de los tres."""
    pw = os.environ.get(PASSWORD_ENV, "")
    if not pw:
        return None
    if not PASSWORD_RE.fullmatch(pw):
        raise BuildError(f"{PASSWORD_ENV}: entre 8 y 64 caracteres, sin espacios ni tildes: letras, números y "
                         "._,;:!?@#%+=*/-")
    return pw


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    shown = [str(c) for c in cmd]
    print("$", " ".join(re.sub(r"^-p.+", "-p***", s) for s in shown), flush=True)  # sin la contraseña de 7z
    return subprocess.run(shown, check=True, **kwargs)


def app_executable() -> Path:
    if sys.platform == "win32":
        return DIST / NAME / f"{NAME}.exe"
    return DIST / NAME / NAME


def draw_icons() -> None:
    sys.path.insert(0, str(ROOT / "packaging"))
    from iconos import draw_icons as draw

    for kind, path in draw(BUILD / "iconos").items():
        print(f"icono {kind}: {path}")


def build_app() -> None:
    run([sys.executable, "-m", "PyInstaller", ROOT / "packaging" / "argus.spec", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", BUILD / "pyinstaller"])
    if not app_executable().is_file():
        raise BuildError(f"PyInstaller no dejó {app_executable()}")


def check_app(label: str, numba: bool, environ: dict[str, str]) -> Path:
    """Abre el ejecutable con ``--comprobar``; falla si la comprobación no sale bien (o falta Numba y debe estar).

    ``environ``: el entorno con el que se lanzó la construcción (dibujar los iconos pone la plataforma «offscreen»
    de Qt, y la comprobación debe usar la de verdad: la ventana, OpenGL...)."""
    report = BUILD / f"comprobacion-{label}.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)
    env = {k: v for k, v in environ.items() if k != PASSWORD_ENV}
    proc = subprocess.run([str(app_executable()), "--comprobar", str(report)], env=env, timeout=1800)
    text = report.read_text(encoding="utf-8") if report.is_file() else "(el ejecutable no escribió el informe)\n"
    print(text, flush=True)
    if proc.returncode != 0:
        raise BuildError(f"la comprobación del ejecutable ha fallado (código {proc.returncode}); véase {report}")
    if numba and not re.search(r"^\[\s*OK\s*\] Numba", text, re.MULTILINE):
        raise BuildError("el ejecutable no lleva Numba (o no compila sus núcleos)")
    return report


def find_iscc(given: str | None) -> Path:
    candidates = [given, os.environ.get("ISCC"), shutil.which("iscc"), shutil.which("ISCC.exe")]
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            base_path = Path(base) / ("Programs" if var == "LOCALAPPDATA" else "")
            candidates += [str(base_path / f"Inno Setup {n}" / "ISCC.exe") for n in (7, 6)]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    raise BuildError("no se encuentra ISCC.exe (Inno Setup 6 o 7: https://jrsoftware.org/isinfo.php); "
                     "dígase dónde está con --iscc")


def package_windows(v: str, password: str | None, iscc: Path) -> Path:
    name = f"ARGUS-{v}-Windows-installer"
    args = [iscc, "/Q", f"/DAppVersion={v}", f"/DSourceDir={DIST / NAME}", f"/DOutputDir={PACKAGES}",
            f"/DOutputName={name}", f"/DIconFile={BUILD / 'iconos' / 'argus.ico'}", f"/DReadme={README}"]
    key_file = BUILD / "clave.iss"
    if password:  # en un fichero aparte, no en la línea de órdenes; se borra al acabar
        key_file.write_text(f'#define Clave "{password}"\n', encoding="ascii")
        args.append(f"/DClaveFichero={key_file}")
    try:
        run([*args, ROOT / "packaging" / "windows" / "argus.iss"])
    finally:
        key_file.unlink(missing_ok=True)
    return PACKAGES / f"{name}.exe"


def _tar_entry(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    if info.name.endswith("/install.sh"):
        info.mode = 0o755
    elif f"/{PENHAN_DIR}/bin/" in info.name and info.isfile():
        info.mode = 0o755  # 0.23.0: the programs of PENHAN (whatever the folder they came from said)
    return info


# ---------------------------------------------------------------------------------------------------------------
# 0.23.0 (ADR-036): PENHAN 2026.5 in dist/ARGUS/penhan
# ---------------------------------------------------------------------------------------------------------------
def penhan_lock(path: Path = PENHAN_LOCK) -> dict:
    """``packaging/penhan.lock``: la versión de PENHAN y el nombre y el SHA-256 del paquete de cada sistema."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("version"), str) or not isinstance(data.get("packages"), dict):
        raise BuildError(f"{path.name}: le faltan «version» o «packages»")
    return data


def _exe(stem: str, system: str) -> str:
    return stem + (".exe" if system == "windows" else "")


def _penhan_root(folder: Path, system: str) -> Path | None:
    """La carpeta de PENHAN (la que tiene ``bin/penhmain`` y ``database``) en ``folder`` o una carpeta más abajo."""
    for c in (folder, *sorted(p for p in folder.iterdir() if p.is_dir())):
        if (c / "bin" / _exe("penhmain", system)).is_file() and (c / "database").is_dir():
            return c
    return None


def unpack_penhan(package: Path, work: Path, system: str) -> Path:
    """La carpeta de PENHAN de ``package``: una carpeta ya extraída, el .zip portable (Windows) o el .run (Linux,
    con su ``--extract``)."""
    if package.is_dir():
        root = _penhan_root(package, system)
    elif package.suffix.lower() == ".zip":
        out = work / "zip"
        with zipfile.ZipFile(package) as z:
            for info in z.infolist():
                target = (out / info.filename).resolve()
                if not str(target).startswith(str(out.resolve())):  # (nombres con «..»: no)
                    raise BuildError(f"{package.name}: {info.filename} sale de su carpeta")
            z.extractall(out)
        root = _penhan_root(out, system)
    elif package.suffix.lower() == ".run":
        out = work / "run"
        run(["sh", package, "--extract", out], stdin=subprocess.DEVNULL)
        root = _penhan_root(out, system)
    else:
        raise BuildError(f"{package}: el paquete de PENHAN es una carpeta, el .zip portable o el .run de Linux")
    if root is None:
        raise BuildError(f"{package} no tiene PENHAN (bin/{_exe('penhmain', system)} y database)")
    return root


def check_penhan_package(package: Path, lock: dict, system: str, other: bool) -> str:
    """El SHA-256 del paquete de PENHAN, que tiene que ser el de ``penhan.lock`` (salvo ``other``). Una carpeta no
    se comprueba (para probar: el paquete que se publica sale siempre de un fichero)."""
    if package.is_dir():
        print(f"PENHAN: carpeta {package} (no se comprueba con {PENHAN_LOCK.name})", flush=True)
        return ""
    digest = sha256(package)
    want = (lock["packages"].get(system) or {}).get("sha256", "")
    if digest != want:
        msg = (f"{package.name}: su SHA-256 es {digest} y {PENHAN_LOCK.name} dice {want or '(nada)'} para "
               f"{system}")
        if not other:
            raise BuildError(msg + " (si es un PENHAN nuevo, ponlo en penhan.lock o usa --penhan-otro)")
        print(f"AVISO: {msg}", flush=True)
    return digest


def penhan_version_text(penhmain: Path) -> str:
    """Lo que dice ``penhmain --version`` («PENHMAIN 2025 + mejoras 2026.5»)."""
    env = {**os.environ, "PENHAN_NOPAUSE": "1"}
    r = subprocess.run([str(penhmain), "--version"], capture_output=True, timeout=120, env=env,
                       stdin=subprocess.DEVNULL)
    text = " ".join((r.stdout + r.stderr).decode("utf-8", "replace").split())
    if r.returncode != 0:
        raise BuildError(f"{penhmain.name} --version ha acabado con el código {r.returncode}: {text[:300]}")
    return text


def _bundle_module():
    """argus.penhan.bundle (it reads the code of the GPU programs), from the source of ARGUS if it is not installed."""
    try:
        from argus.penhan import bundle
    except ImportError:
        sys.path.insert(0, str(ROOT / "src"))
        from argus.penhan import bundle
    return bundle


def check_gpu_programs(bin_dir: Path, system: str) -> dict:
    """0.23.1 (ADR-037): los programas de la tarjeta tienen que traer código propio para cada generación de NVIDIA,
    de la GTX 10xx a la RTX 50xx (``bundle.REQUIRED_ARCHS``). «compilar-gpu» sin «todas» solo lo trae para la tarjeta
    del ordenador que lo compiló: en las demás, penhmain simularía en los procesadores. Devuelve, por programa, para
    qué generaciones trae código (va a ``argus-penhan.json``)."""
    bd = _bundle_module()
    out = {}
    for stem in ("penhan-gpu-rapido", "penhan-gpu-exacto"):
        p = bin_dir / _exe(stem, system)
        if not p.is_file():
            continue
        code = bd.gpu_code(p)
        if code is None:
            raise BuildError(f"{p.name}: no lleva código de CUDA que ARGUS sepa leer")
        missing = code.missing()
        if missing:
            which = ", ".join(f"{a}.{b} ({bd.generation((a, b))})" for a, b in missing)
            raise BuildError(f"{p.name} no trae código propio para {which}: con esas tarjetas no se podría usar. "
                             "Compílalo para todas («compilar-gpu ... todas», con CUDA 12.8 o 12.9)")
        if not code.ptx:
            print(f"AVISO: {p.name} no trae PTX: las tarjetas posteriores a las RTX 50xx no podrán usarlo",
                  flush=True)
        out[p.name] = {"sass": [f"{a}.{b}" for a, b in code.sass], "ptx": [f"{a}.{b}" for a, b in code.ptx]}
    return out


def add_penhan(package: Path, *, other: bool = False, dest: Path | None = None, system: str | None = None,
               lock_path: Path = PENHAN_LOCK, run_check: bool = True) -> dict:
    """Pone PENHAN en ``dest`` (``dist/ARGUS/penhan``): sus programas, su base de datos, su documentación (con la
    licencia de PENELOPE), sus fuentes y sus ejemplos, y ``argus-penhan.json`` (qué paquete era). Devuelve eso."""
    system = system or penhan_system()
    dest = dest or DIST / NAME / PENHAN_DIR
    lock = penhan_lock(lock_path)
    digest = check_penhan_package(package, lock, system, other)
    with tempfile.TemporaryDirectory(prefix="argus-penhan-") as tmp:
        src = unpack_penhan(package, Path(tmp), system)
        shutil.rmtree(dest, ignore_errors=True)
        (dest / "bin").mkdir(parents=True)
        programs = {}
        for stem in PENHAN_PROGRAMS:
            p = src / "bin" / _exe(stem, system)
            if not p.is_file():
                if stem in PENHAN_REQUIRED:
                    raise BuildError(f"{package.name}: falta bin/{p.name}")
                print(f"AVISO: {package.name} no tiene bin/{p.name}", flush=True)
                continue
            q = dest / "bin" / p.name
            shutil.copy2(p, q)
            if system != "windows":
                q.chmod(q.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            programs[p.name] = sha256(q)
        gpu = check_gpu_programs(dest / "bin", system)  # 0.23.1
        for part in PENHAN_PARTS:
            if (src / part).is_dir():
                shutil.copytree(src / part, dest / part)
            elif part == "database":
                raise BuildError(f"{package.name}: falta la base de datos")
        for name in (".penhan",):
            if (src / name).is_file():
                shutil.copy2(src / name, dest / name)
    version = lock["version"]
    said = penhan_version_text(dest / "bin" / _exe("penhmain", system)) if run_check else ""
    if said and version not in said:
        raise BuildError(f"penhmain --version dice «{said}» y {PENHAN_LOCK.name}, la versión {version}")
    manifest = {"version": version, "sha256": digest, "package": package.name, "system": system,
                "penhmain_version": said, "programs": programs, "gpu": gpu}
    (dest / PENHAN_MANIFEST).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 2**20
    print(f"PENHAN {version} en {dest} ({size:.0f} MB): {said or '(sin comprobar)'}", flush=True)
    return manifest


def package_linux(v: str, password: str | None, label: str) -> Path:
    top = f"ARGUS-{v}-{label}"
    out = PACKAGES / f"{top}.tar.gz"
    with tarfile.open(out, "w:gz", compresslevel=9) as tar:
        tar.add(DIST / NAME, arcname=f"{top}/ARGUS", filter=_tar_entry)
        tar.add(ROOT / "packaging" / "linux" / "instalar.sh", arcname=f"{top}/install.sh", filter=_tar_entry)
        tar.add(README, arcname=f"{top}/{SHIPPED_README}", filter=_tar_entry)
        tar.add(BUILD / "iconos" / "argus.png", arcname=f"{top}/argus.png", filter=_tar_entry)
    if not password:
        return out
    seven = shutil.which("7z") or shutil.which("7zz")
    if not seven:
        raise BuildError("hace falta 7-Zip (7z) para el paquete de Linux con contraseña")
    protected = PACKAGES / f"{top}.7z"
    protected.unlink(missing_ok=True)
    # -mhe=on: cifra también los nombres; -mx=0: el .tar.gz ya va comprimido
    run([seven, "a", "-t7z", "-mx=0", "-mhe=on", f"-p{password}", protected, out])
    out.unlink()
    return protected


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def penhan_package(args) -> Path | None:
    """El paquete de PENHAN que se pone (None con ``--sin-penhan``). Sin una cosa ni otra, se para: un paquete sin
    PENHAN tiene que pedirse a propósito."""
    given = args.penhan or os.environ.get(PENHAN_ENV, "")
    if args.sin_penhan:
        if given:
            raise BuildError("--penhan y --sin-penhan a la vez")
        return None
    if not given:
        raise BuildError(f"falta el paquete de PENHAN: --penhan RUTA (o la variable {PENHAN_ENV}), o --sin-penhan "
                         "para un paquete sin él")
    path = Path(given).expanduser()
    if not path.exists():
        raise BuildError(f"no existe {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Construye el ejecutable de ARGUS de este sistema y su paquete.")
    ap.add_argument("--sin-comprobar", action="store_true", help="no abrir el ejecutable para comprobarlo")
    ap.add_argument("--solo-paquete", action="store_true", help="no volver a hacer el ejecutable (usa dist/)")
    ap.add_argument("--sin-numba", action="store_true", help="el paquete no lleva Numba")
    ap.add_argument("--iscc", help="ruta de ISCC.exe (Windows)")
    ap.add_argument("--penhan", help="el paquete de PENHAN de este sistema que dice packaging/penhan.lock (.zip "
                    "portable, .run o carpeta)")
    ap.add_argument("--sin-penhan", action="store_true", help="un paquete sin PENHAN")
    ap.add_argument("--penhan-otro", action="store_true", help="aceptar un paquete de PENHAN que no es el de "
                    "penhan.lock")
    args = ap.parse_args(argv)
    environ = dict(os.environ)
    v, label, password = version(), system_label(), package_password()
    penhan = penhan_package(args)
    print(f"ARGUS {v} para {label}" + (" (paquete con contraseña)" if password else "")
          + ("" if penhan else " (sin PENHAN)"), flush=True)
    if not args.solo_paquete:
        draw_icons()
        build_app()
    if penhan is not None:
        add_penhan(penhan, other=args.penhan_otro)
    else:
        shutil.rmtree(DIST / NAME / PENHAN_DIR, ignore_errors=True)  # (el de una construcción anterior)
    if not args.sin_comprobar:
        check_app(label, numba=not args.sin_numba, environ=environ)
    PACKAGES.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        out = package_windows(v, password, find_iscc(args.iscc))
    else:
        out = package_linux(v, password, label)
    size = out.stat().st_size / 2**20
    print(f"\nPaquete: {out} ({size:.0f} MB)\nSHA-256: {sha256(out)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
