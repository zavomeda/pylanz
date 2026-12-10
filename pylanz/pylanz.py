#!/usr/bin/env python3
"""
PyLanz (PLz) - crea accesos directos (Windows .lnk / Linux .desktop) para una app Python.

Uso:
    python pylanz.py                                       # abre la interfaz
    python pylanz.py --cli --app MiApp.py --name "Mi App"  # modo consola
    python pylanz.py --remove --app MiApp.py --name "Mi App"
    python pylanz.py --version

Instalación: copia este único archivo junto a tu aplicación (app.py / APP.py).

TODO lo que genera PyLanz vive en UNA sola carpeta, PL_data, junto a la app:
    <carpeta de la app>/PL_data/pylanz.json       datos y registro recordados
    <carpeta de la app>/PL_data/icon.png          icono generado (único)
    <carpeta de la app>/PL_data/icon.ico          icono generado (solo Windows, único)
    <carpeta de la app>/PL_data/<lanzador>        copia del lanzador (.lnk / .desktop)
Además se crea el acceso directo en el Escritorio (y, en Linux, la entrada del
menú de aplicaciones). No hay copias con hash ni archivos sueltos: un solo
lanzador, un solo icono, un solo JSON. La carpeta se crea sola al crear el
lanzador y se borra por completo al eliminarlo.

Requisitos: Python 3.8+ y nada más. Tkinter solo hace falta para la interfaz
(Linux: sudo apt install python3-tk); el modo --cli funciona sin él.
Pillow es opcional (pip install Pillow): permite usar JPG/BMP/ICO como icono y
generar el icono automático con la inicial del nombre. Sin Pillow se admite un
PNG propio y, si no hay icono, se usa el logo PLz.
No necesita Internet.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 8):  # pragma: no cover
    sys.exit("PyLanz necesita Python 3.8 o superior.")

import argparse
import ast
import base64
import glob
import hashlib
import io
import json
import os
import queue
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import textwrap
import threading
import time
import zlib
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

try:  # Tkinter es opcional: sin él sigue funcionando el modo --cli
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter import font as tkfont
except ImportError:
    tk = None

# ====================================================================
#  CONFIGURACIÓN (valores por defecto; edítalos al copiar PyLanz a tu app)
# ====================================================================
__version__ = "1.0.0"

IS_WIN = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")
FROZEN = bool(getattr(sys, "frozen", False))  # True si corre empaquetado (PyInstaller)

APP_NAMES = ("APP.py", "app.py")        # nombres que se buscan junto a PyLanz
DEFAULT_APP_NAME = "Paint Node"         # nombre visible por defecto
DESKTOP_CATEGORIES = "Utility;"         # categorías del menú en Linux

DATA_DIRNAME = "PL_data"
SETTINGS_NAME = "pylanz.json"
ICON_PNG_NAME = "icon.png"
ICON_ICO_NAME = "icon.ico"
ICON_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
MAX_LOG_LINES = 500
PY_SUFFIXES = (".py", ".pyw")


def _script_dir() -> Path:
    """Carpeta donde vive PyLanz (o el .exe si está empaquetado)."""
    if FROZEN:
        return Path(os.path.abspath(sys.executable)).parent
    return Path(os.path.abspath(__file__)).parent


_HERE = _script_dir()


def _detect_app(folder: Path) -> Path | None:
    for name in APP_NAMES:
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


DEFAULT_APP_FILE = _detect_app(_HERE) or _detect_app(Path.cwd()) or (_HERE / APP_NAMES[0])

# Paleta: negro, grises y celeste oscuro
BG = "#0a0a0b"
SURFACE = "#121315"
SURFACE2 = "#1a1b1e"
HOVER = "#232529"
BORDER = "#26282c"
TEXT = "#d9dbde"
MUTED = "#7c8087"
DISABLED = "#575b62"
ACCENT = "#1f8fb0"
ACCENT_HOVER = "#2aa3c7"
ACCENT_DIM = "#164f61"
ERROR = "#d0605e"
# ====================================================================

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

LogFn = Callable[[str], None]


def _quiet(_msg: str) -> None:
    """Registro que no hace nada (limpiezas internas)."""


def _abs(value) -> Path:
    """Ruta absoluta sin resolver enlaces (evita convertir unidades de red en UNC)."""
    return Path(os.path.abspath(os.path.expanduser(str(value).strip())))


# ---------------------------------------------------------------- config
def default_interpreter() -> Path:
    """Intérprete que ejecutará la app. Empaquetado: busca Python en el PATH."""
    if FROZEN:
        for name in ("python", "python3"):
            found = shutil.which(name)
            if found:
                return Path(found)
    return Path(sys.executable)


@dataclass
class Config:
    app_file: Path
    app_name: str
    icon_source: Path = Path("")
    python_executable: Path | None = None

    @property
    def base_dir(self) -> Path:
        return self.app_file.parent

    @property
    def data_dir(self) -> Path:
        return self.base_dir / DATA_DIRNAME

    @property
    def work_dir(self) -> Path:
        return self.app_file.parent

    @property
    def png_path(self) -> Path:
        return self.data_dir / ICON_PNG_NAME

    @property
    def ico_path(self) -> Path:
        return self.data_dir / ICON_ICO_NAME

    @property
    def interpreter(self) -> Path:
        return self.python_executable or default_interpreter()

    @property
    def has_icon_source(self) -> bool:
        return str(self.icon_source) not in ("", ".")

    @property
    def ident(self) -> str:
        return hashlib.sha256(str(self.app_file).encode("utf-8", errors="replace")).hexdigest()[:8]

    @property
    def safe_name(self) -> str:
        """Nombre interno con hash (solo para la entrada del menú de Linux)."""
        stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.app_name).strip("._-") or "app"
        return f"{stem[:48]}_{self.ident}"

    @property
    def display_name(self) -> str:
        return " ".join(self.app_name.split()) or DEFAULT_APP_NAME

    @property
    def file_label(self) -> str:
        """Nombre de archivo limpio y válido (sin hash) para los accesos directos."""
        clean = "".join(
            c if c.isalnum() or c in " -_()." else "_"
            for c in self.app_name
            if ord(c) >= 32
        )
        clean = clean.strip(" .")[:48].strip(" .") or "App"
        if clean.upper().split(".")[0] in {
            "CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10)),
        }:
            clean = f"_{clean}"
        return clean


def make_config(app_file: Path, app_name: str, icon_source: Path = Path(""),
                python_executable: Path | None = None) -> Config:
    return Config(app_file=app_file, app_name=app_name, icon_source=icon_source,
                  python_executable=python_executable)


def _data_dir_is_safe(cfg: Config) -> bool:
    """Evita escribir o borrar a través de un PL_data que sea un enlace simbólico."""
    folder = cfg.data_dir
    return not folder.is_symlink() and (not folder.exists() or folder.is_dir())


def _atomic_write_text(path: Path, content: str) -> None:
    """Escribe texto en el mismo volumen y reemplaza el destino de forma atómica."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=str(path.parent),
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temp_name = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name:
            try:
                Path(temp_name).unlink()
            except OSError:
                pass


def _file_ok(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


# --------------------------------------------------------- preferencias
_SETTING_STRINGS = ("app_file", "app_name", "icon_source", "python_executable", "launcher_name")


def load_settings(folder: Path | None = None) -> dict:
    """Lee pylanz.json. Con `folder` solo mira esa carpeta; sin él, las carpetas por defecto."""
    candidates = [folder] if folder else [
        DEFAULT_APP_FILE.parent / DATA_DIRNAME,
        _HERE / DATA_DIRNAME,
    ]
    for candidate in candidates:
        try:
            data = json.loads((candidate / SETTINGS_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        clean = {k: data[k] for k in _SETTING_STRINGS if isinstance(data.get(k), str)}
        lines = data.get("log_lines", [])
        clean["log_lines"] = (
            [str(x) for x in lines if isinstance(x, (str, int, float))]
            if isinstance(lines, list) else []
        )[-MAX_LOG_LINES:]
        return clean
    return {}


def save_settings(cfg: Config, log_lines: list[str] | None = None,
                  launcher_name: str | None = None) -> None:
    """Guarda pylanz.json. Lo que no se pasa se conserva del archivo anterior."""
    if not _data_dir_is_safe(cfg):
        return
    old = load_settings(cfg.data_dir)
    payload = {
        "app_file": str(cfg.app_file),
        "app_name": cfg.app_name,
        "icon_source": str(cfg.icon_source) if cfg.icon_source.is_file() else "",
    }
    if cfg.python_executable:  # solo si se eligió explícitamente
        payload["python_executable"] = str(cfg.python_executable)
    name = launcher_name if launcher_name is not None else old.get("launcher_name", "")
    if name:
        payload["launcher_name"] = name  # nombre con el que se crearon los accesos directos
    lines = log_lines if log_lines is not None else old.get("log_lines", [])
    payload["log_lines"] = list(lines)[-MAX_LOG_LINES:]
    try:
        _atomic_write_text(cfg.data_dir / SETTINGS_NAME,
                           json.dumps(payload, ensure_ascii=False, indent=2))
    except (OSError, TypeError, ValueError):
        pass  # la configuración nunca debe impedir usar o cerrar la aplicación


# ---------------------------------------------------------------- iconos
def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _in_round_rect(x: float, y: float, r: float = 0.22) -> bool:
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return False
    cx, cy = min(max(x, r), 1 - r), min(max(y, r), 1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _in_letters(x: float, y: float) -> bool:
    """Logo 'PLz' en coordenadas 0..1."""
    # P
    if 0.14 <= x <= 0.22 and 0.22 <= y <= 0.78:
        return True
    if 0.14 <= x <= 0.38 and (0.22 <= y <= 0.31 or 0.43 <= y <= 0.52):
        return True
    if 0.30 <= x <= 0.38 and 0.22 <= y <= 0.52:
        return True
    # L
    if 0.45 <= x <= 0.53 and 0.22 <= y <= 0.78:
        return True
    if 0.45 <= x <= 0.63 and 0.70 <= y <= 0.78:
        return True
    # z
    if 0.68 <= x <= 0.86:
        if 0.42 <= y <= 0.50 or 0.70 <= y <= 0.78:
            return True
        if 0.46 <= y <= 0.74 and abs(x - (0.86 - (y - 0.46) * 0.643)) <= 0.05:
            return True
    return False


def _logo_coverage(size: int, ss: int = 3):
    """Por cada fila, (n_fuera, n_placa, n_letra) de cada píxel (supermuestreo ss x ss)."""
    for py in range(size):
        row = []
        for px in range(size):
            n_out = n_plate = n_letter = 0
            for sy in range(ss):
                y = (py + (sy + 0.5) / ss) / size
                for sx in range(ss):
                    x = (px + (sx + 0.5) / ss) / size
                    if not _in_round_rect(x, y):
                        n_out += 1
                    elif _in_letters(x, y):
                        n_letter += 1
                    else:
                        n_plate += 1
            row.append((n_out, n_plate, n_letter))
        yield row


def _png_encode(width: int, height: int, rows: list[bytes]) -> bytes:
    """PNG RGBA 8 bits con la biblioteca estándar (sin Pillow)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def _png_size(data: bytes) -> tuple[int, int] | None:
    if len(data) > 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def _ico_from_png(png: bytes) -> bytes | None:
    """ICO de una sola imagen que incrusta el PNG (válido desde Windows Vista)."""
    size = _png_size(png)
    if size is None or max(size) > 256:
        return None
    w, h = (0 if n >= 256 else n for n in size)
    return struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png), 22) + png


def _logo_png_bytes(size: int = 256) -> bytes:
    """Icono por defecto sin dependencias: el logo PLz con fondo transparente."""
    plate, letter = _hex_to_rgb(SURFACE2), _hex_to_rgb(ACCENT)
    rows = []
    for cov in _logo_coverage(size, 2):
        raw = bytearray()
        for n_out, n_plate, n_letter in cov:
            inside = n_plate + n_letter
            if not inside:
                raw += b"\x00\x00\x00\x00"
                continue
            rgb = [(n_plate * plate[i] + n_letter * letter[i]) // inside for i in range(3)]
            raw += bytes((*rgb, inside * 255 // (inside + n_out)))
        rows.append(bytes(raw))
    return _png_encode(size, size, rows)


def _load_pillow():
    try:
        from PIL import Image
        return Image
    except ImportError:
        return None


def _lanczos(Image):
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS")


def _normalize_icon_image(source: Path):
    """Imagen cuadrada 256x256 RGBA a partir de cualquier imagen (requiere Pillow)."""
    Image = _load_pillow()
    if Image is None:
        raise RuntimeError("Pillow no está instalado")
    with Image.open(source) as im:
        im = im.convert("RGBA")
        w, h = im.size
        side = max(w, h)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(im, ((side - w) // 2, (side - h) // 2))
        return square.resize((256, 256), _lanczos(Image))


def _default_icon_pillow(name: str):
    """Icono automático con la inicial del nombre (requiere Pillow). None si falla."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([16, 16, 240, 240], radius=50, fill=SURFACE2,
                               outline=ACCENT_DIM, width=8)
        initial = (name.strip()[:1] or "?").upper()
        font = None
        for font_name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf",
                          "LiberationSans-Bold.ttf", "DejaVuSans.ttf", "arial.ttf"):
            try:
                font = ImageFont.truetype(font_name, 120)
                break
            except OSError:
                continue
        if font is None:
            try:
                font = ImageFont.load_default(120)  # Pillow >= 10.1
            except TypeError:
                font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), initial, font=font)
        tx = (256 - (bbox[2] - bbox[0])) / 2 - bbox[0]
        ty = (256 - (bbox[3] - bbox[1])) / 2 - bbox[1]
        draw.text((tx, ty), initial, font=font, fill=ACCENT)
        return img
    except Exception:
        return None


def _clear_generated_icons(cfg: Config) -> None:
    """Elimina únicamente los iconos administrados por PyLanz."""
    for path in (cfg.png_path, cfg.ico_path):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _icon_bytes_without_pillow(source: Path, log: LogFn) -> tuple[bytes | None, bytes | None]:
    """(png, ico) a partir del archivo elegido cuando no hay Pillow."""
    try:
        data = source.read_bytes()
    except OSError as e:
        log(f"[aviso] No se pudo leer {source}: {e}")
        return None, None
    suffix = source.suffix.lower()
    if suffix == ".png" and _png_size(data):
        return data, _ico_from_png(data)
    if suffix == ".ico" and IS_WIN:
        return None, data
    log("[aviso] Sin Pillow solo se admite un PNG como icono (pip install Pillow para JPG/BMP/ICO).")
    return None, None


def make_icons(cfg: Config, log: LogFn = print):
    """Genera un único icon.png (+ icon.ico en Windows) en PL_data. Devuelve (ico, png)."""
    if not _data_dir_is_safe(cfg):
        log(f"[error] La ruta de datos no es una carpeta segura: {cfg.data_dir}")
        return None, None

    Image = _load_pillow()
    img = None
    png_bytes = ico_bytes = None

    if cfg.has_icon_source:
        if not cfg.icon_source.is_file():
            log(f"[aviso] No existe {cfg.icon_source}: el lanzador quedará sin icono propio.")
            _clear_generated_icons(cfg)
            return None, None
        if Image is not None:
            try:
                img = _normalize_icon_image(cfg.icon_source)
            except Exception as e:
                log(f"[aviso] No se pudo leer la imagen: {e}")
                _clear_generated_icons(cfg)
                return None, None
        else:
            png_bytes, ico_bytes = _icon_bytes_without_pillow(cfg.icon_source, log)
            if png_bytes is None and ico_bytes is None:
                _clear_generated_icons(cfg)
                return None, None
    else:
        log("[info] No se seleccionó un icono; se generará uno automático.")
        img = _default_icon_pillow(cfg.app_name) if Image is not None else None
        if img is None:
            png_bytes = _logo_png_bytes()
            ico_bytes = _ico_from_png(png_bytes)

    try:
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        _clear_generated_icons(cfg)  # nunca queda un icono anterior
        ico = png = None
        if img is not None:
            img.save(cfg.png_path, format="PNG")
            png = cfg.png_path
            if IS_WIN:
                img.save(cfg.ico_path, format="ICO", sizes=ICON_SIZES)
                ico = cfg.ico_path
        else:
            if png_bytes:
                cfg.png_path.write_bytes(png_bytes)
                png = cfg.png_path
            if ico_bytes and IS_WIN:
                cfg.ico_path.write_bytes(ico_bytes)
                ico = cfg.ico_path
        return ico, png
    except Exception as e:
        log(f"[aviso] No se pudo crear el icono: {e}")
        _clear_generated_icons(cfg)
        return None, None


# ------------------------------------------------- diagnóstico del entorno
_QT_FRAMEWORKS = ("PyQt6", "PyQt5", "PySide6", "PySide2")
_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_]\w*)", re.M)
_FIND_SPEC = ("import importlib.util,sys; s=importlib.util.find_spec(sys.argv[1]); "
              "print('__NONE__' if s is None else "
              "'\\n'.join(s.submodule_search_locations or ['__OK__']))")


def _imported_modules(app_file: Path) -> set[str]:
    try:
        text = app_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return set()
    try:
        found: set[str] = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module.split(".")[0])
        return found
    except (SyntaxError, ValueError, RecursionError):
        return set(_IMPORT_RE.findall(text))


def detect_pyqt_app(app_file: Path) -> str | None:
    modules = _imported_modules(app_file)
    return next((t for t in _QT_FRAMEWORKS if t in modules), None)


def _run_probe(interpreter, code: str, *args: str):
    try:
        return subprocess.run(
            [str(interpreter), "-c", code, *args], capture_output=True, text=True,
            errors="replace", timeout=20, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None


def check_pyqt_env(framework: str, interpreter: Path | None = None) -> dict:
    result = {"framework": framework, "warnings": [], "suggestions": []}
    executable = str(interpreter or default_interpreter())
    probe = _run_probe(executable, _FIND_SPEC, framework)
    if probe is None or probe.returncode != 0:
        result["warnings"].append(f"No se pudo comprobar {framework} usando el intérprete {executable}.")
        return result
    lines = [ln.strip() for ln in probe.stdout.splitlines() if ln.strip()]
    if lines == ["__NONE__"] or not lines:
        result["warnings"].append(
            f"{framework} no está instalado en {executable}. "
            f"Instálalo con: {Path(executable).name} -m pip install {framework}")
        return result
    if not IS_LINUX:
        return result

    plugin_dirs = [Path(p) for p in glob.glob("/usr/lib*/*/qt*/plugins/platforms")]
    plugin_dirs += [Path(p) for p in glob.glob("/usr/lib/qt*/plugins/platforms")]
    for loc in lines:
        if loc != "__OK__":
            plugin_dirs += list(Path(loc).glob("Qt*/plugins/platforms"))
    if not any(d.glob("libq*.so") for d in plugin_dirs if d.is_dir()):
        result["warnings"].append(
            "No se localizaron plugins de plataforma Qt (XCB/Wayland). "
            "La app podría necesitar paquetes Qt del sistema.")
        result["suggestions"].append(
            "sudo apt install libxcb-xinerama0 libxcb-cursor0 libxkbcommon-x11-0 "
            "libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 "
            "libxcb-render-util0 libxcb-shape0 libxcb-xkb1   "
            "(o el equivalente en tu distribución)")
    return result


def check_tk_env(interpreter: Path | None = None) -> dict:
    result = {"framework": "Tkinter", "warnings": [], "suggestions": []}
    executable = str(interpreter or default_interpreter())
    probe = _run_probe(executable, "import tkinter")
    if probe is None:
        result["warnings"].append(f"No se pudo comprobar Tkinter usando {executable}.")
    elif probe.returncode != 0:
        result["warnings"].append(f"Tkinter no está disponible en {executable}.")
        if IS_LINUX:
            result["suggestions"].append("sudo apt install python3-tk   (o el equivalente en tu distribución)")
        else:
            result["suggestions"].append("Reinstala Python marcando la opción 'tcl/tk and IDLE'.")
    return result


def _report(env: dict, log: LogFn) -> None:
    log(f"[info] App detectada: {env['framework']}")
    for w in env["warnings"]:
        log(f"[aviso] {w}")
    for s in env["suggestions"]:
        log(f"[sugerencia] {s}")


def report_pyqt_env(framework: str, log: LogFn = print, interpreter: Path | None = None) -> None:
    _report(check_pyqt_env(framework, interpreter), log)


def report_app_env(app_file: Path, log: LogFn = print, interpreter: Path | None = None) -> None:
    """Avisa si al intérprete le faltan Qt o Tkinter para la app (no bloquea nada)."""
    modules = _imported_modules(app_file)
    qt = next((t for t in _QT_FRAMEWORKS if t in modules), None)
    if qt:
        report_pyqt_env(qt, log, interpreter)
    if "tkinter" in modules:
        _report(check_tk_env(interpreter), log)


# --------------------------------------------------------------- Windows
def _ps_quote(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _ps_encode(script: str) -> str:
    """-EncodedCommand evita cualquier problema de comillas o acentos en la ruta."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def _find_pythonw(interpreter: Path | None = None) -> Path | None:
    exe = Path(interpreter or default_interpreter())
    if exe.name.lower() == "pythonw.exe":
        return exe
    candidate = exe.with_name("pythonw.exe")
    if candidate.exists():
        return candidate
    if interpreter is None:
        found = shutil.which("pythonw")
        return Path(found) if found else None
    return None


def _win_known_desktop() -> Path | None:
    """Escritorio real (incluye OneDrive y nombres localizados) vía la API del shell."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        # FOLDERID_Desktop = B4BFCC3A-DB2C-424C-B029-7FE99A87C641
        guid = GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                    (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41))
        func = ctypes.windll.shell32.SHGetKnownFolderPath
        func.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                         ctypes.POINTER(ctypes.c_void_p)]
        func.restype = ctypes.c_long
        pointer = ctypes.c_void_p()
        if func(ctypes.byref(guid), 0, None, ctypes.byref(pointer)) != 0 or not pointer.value:
            return None
        try:
            return Path(ctypes.wstring_at(pointer.value))
        finally:
            ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pointer.value))
    except Exception:
        return None


def _windows_desktop() -> Path | None:
    found = _win_known_desktop()
    if found and found.is_dir():
        return found
    try:  # respaldo: PowerShell forzando UTF-8 (la salida por defecto usa la página OEM)
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
             "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True, check=True, timeout=15,
            creationflags=_NO_WINDOW).stdout.decode("utf-8", "replace").strip()
        if out and Path(out).is_dir():
            return Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    roots = [os.environ.get("OneDrive"), os.environ.get("OneDriveConsumer"), str(Path.home())]
    for root in filter(None, roots):
        for folder in ("Desktop", "Escritorio"):
            candidate = Path(root) / folder
            if candidate.is_dir():
                return candidate
    return None


def _win_refresh_icons() -> None:
    if not IS_WIN:
        return
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)
    except Exception:
        pass


def _windows_shortcut_paths(cfg: Config) -> list[Path]:
    filename = f"{cfg.file_label}.lnk"
    targets = [cfg.data_dir / filename]
    desktop = _windows_desktop()
    if desktop:
        targets.append(desktop / filename)
    # Evita procesar dos veces el mismo destino si PL_data está en el Escritorio.
    return list(dict.fromkeys(path.absolute() for path in targets))


def build_shortcut_script(cfg: Config, lnk, pythonw, ico) -> str:
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "$ws = New-Object -ComObject WScript.Shell",
        f"$s = $ws.CreateShortcut({_ps_quote(lnk)})",
        f"$s.TargetPath = {_ps_quote(pythonw)}",
        f"$s.Arguments = {_ps_quote(chr(34) + str(cfg.app_file) + chr(34))}",
        f"$s.WorkingDirectory = {_ps_quote(cfg.work_dir)}",
        f"$s.Description = {_ps_quote(cfg.display_name)}",
        f"$s.IconLocation = {_ps_quote(f'{ico or pythonw},0')}",
        "$s.Save()",
    ]
    return "\n".join(lines)


def create_windows(cfg: Config, ico, log: LogFn = print) -> bool:
    pythonw = _find_pythonw(cfg.python_executable)
    if not pythonw:
        log(f"[error] No se encontró pythonw.exe junto a {cfg.interpreter}.")
        return False
    powershell = shutil.which("powershell") or shutil.which("powershell.exe")
    if not powershell:
        log("[error] No se encontró Windows PowerShell; no se puede crear el acceso directo.")
        return False

    ok = False
    for lnk in _windows_shortcut_paths(cfg):
        try:
            lnk.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-EncodedCommand", _ps_encode(build_shortcut_script(cfg, lnk, pythonw, ico))],
                check=True, capture_output=True, text=True, errors="replace",
                timeout=30, creationflags=_NO_WINDOW)
            if _file_ok(lnk):
                log(f"[ok] Acceso directo creado: {lnk}")
                ok = True
            else:
                log(f"[aviso] PowerShell no reportó error, pero {lnk} no quedó válido.")
        except (OSError, subprocess.SubprocessError) as e:
            detail = (getattr(e, "stderr", "") or "").strip() or e
            log(f"[error] No se pudo crear {lnk}: {detail}")
    if ok:
        _win_refresh_icons()
    return ok


def remove_windows(cfg: Config, log: LogFn = print) -> tuple[int, int]:
    removed = failed = 0
    for lnk in _windows_shortcut_paths(cfg):
        try:
            if lnk.exists():
                lnk.unlink()
                log(f"[ok] Eliminado: {lnk}")
                removed += 1
            else:
                log(f"[info] No existe: {lnk}")
        except OSError as e:
            log(f"[error] No se pudo eliminar {lnk}: {e}")
            failed += 1
    return removed, failed


# ----------------------------------------------------------------- Linux
def _desktop_str_escape(value) -> str:
    """Escape de valores de tipo string de un .desktop."""
    return (str(value).replace("\\", "\\\\").replace("\r", " ")
            .replace("\n", " ").replace("\t", " "))


def _exec_arg(value) -> str:
    """Argumento de Exec entre comillas (regla de comillas de la especificación)."""
    text = str(value).replace("%", "%%")
    for ch in ("\\", '"', "`", "$"):
        text = text.replace(ch, "\\" + ch)
    return f'"{text}"'


def build_desktop_entry(cfg: Config, png) -> str:
    # La línea Exec pasa dos escapes: primero comillas y después string.
    exec_line = f"{_exec_arg(cfg.interpreter)} {_exec_arg(cfg.app_file)}"
    lines = [
        "[Desktop Entry]",
        "Version=1.0",
        "Type=Application",
        f"Name={_desktop_str_escape(cfg.display_name)}",
        f"Comment={_desktop_str_escape(cfg.display_name)}",
        f"Exec={_desktop_str_escape(exec_line)}",
        f"Path={_desktop_str_escape(cfg.work_dir)}",
        "Terminal=false",
        f"Categories={DESKTOP_CATEGORIES}",
        f"X-PyLanz-ID={cfg.ident}",  # marca de propiedad: solo se borra lo que PyLanz creó
    ]
    if png:
        lines.append(f"Icon={_desktop_str_escape(png)}")
    return "\n".join(lines) + "\n"


def _user_dirs_desktop() -> Path | None:
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    conf = (Path(base) if base else Path.home() / ".config") / "user-dirs.dirs"
    try:
        text = conf.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r'^XDG_DESKTOP_DIR="?(.*?)"?\s*$', text, re.M)
    if not match:
        return None
    return Path(match.group(1).replace("$HOME", str(Path.home())))


def _linux_desktop_dir() -> Path | None:
    candidates: list[Path] = []
    try:
        result = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True,
                                timeout=10, check=False)
        if result.returncode == 0 and result.stdout.strip():
            candidates.append(Path(result.stdout.strip()).expanduser())
    except (OSError, subprocess.SubprocessError):
        pass
    configured = _user_dirs_desktop()
    if configured:
        candidates.append(configured)
    candidates += [Path.home() / "Desktop", Path.home() / "Escritorio"]
    home = Path.home().resolve()
    for candidate in candidates:
        try:
            if candidate.is_dir() and candidate.resolve() != home:
                return candidate
        except OSError:
            continue
    return None


def _desktop_dir() -> Path | None:
    if IS_WIN:
        return _windows_desktop()
    if IS_LINUX:
        return _linux_desktop_dir()
    return None


def _linux_data_home() -> Path:
    value = os.environ.get("XDG_DATA_HOME", "").strip()
    data_home = Path(value) if value else Path.home() / ".local" / "share"
    return data_home if data_home.is_absolute() else Path.home() / data_home


def _linux_targets(cfg: Config) -> list[Path]:
    """PL_data y Escritorio usan el nombre limpio; el menú usa el nombre con hash."""
    label = f"{cfg.file_label}.desktop"
    targets = [cfg.data_dir / label,
               _linux_data_home() / "applications" / f"{cfg.safe_name}.desktop"]
    desktop = _linux_desktop_dir()
    if desktop:
        targets.append(desktop / label)
    return list(dict.fromkeys(path.absolute() for path in targets))


def _linux_legacy_targets(cfg: Config) -> list[Path]:
    """Nombres con hash que creaban versiones anteriores en PL_data y el Escritorio."""
    legacy = f"{cfg.safe_name}.desktop"
    targets = [cfg.data_dir / legacy]
    desktop = _linux_desktop_dir()
    if desktop:
        targets.append(desktop / legacy)
    return [p.absolute() for p in targets]


def _is_ours(path: Path, cfg: Config) -> bool:
    if path.name == f"{cfg.safe_name}.desktop":
        return True
    try:
        return f"X-PyLanz-ID={cfg.ident}" in path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False


def _unlink_quiet(path: Path) -> bool:
    try:
        if path.exists() or path.is_symlink():
            path.unlink()
            return True
    except OSError:
        pass
    return False


def create_linux(cfg: Config, png, log: LogFn = print) -> bool:
    content = build_desktop_entry(cfg, png)
    current = set(_linux_targets(cfg))
    for old in _linux_legacy_targets(cfg):  # evita duplicados con el nombre antiguo
        if old not in current and _unlink_quiet(old):
            log(f"[info] Reemplazado lanzador antiguo: {old}")

    ok = False
    for path in _linux_targets(cfg):
        try:
            if path.exists() and not _is_ours(path, cfg):
                log(f"[aviso] {path} ya existe y no es de PyLanz: se omite.")
                continue
            _atomic_write_text(path, content)
            path.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR
                       | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
            if shutil.which("gio"):
                try:
                    subprocess.run(["gio", "set", str(path), "metadata::trusted", "true"],
                                   capture_output=True, timeout=10)
                except (OSError, subprocess.SubprocessError):
                    pass
            if _file_ok(path):
                log(f"[ok] Lanzador creado: {path}")
                ok = True
            else:
                log(f"[aviso] {path} no quedó válido.")
        except OSError as e:
            log(f"[error] No se pudo crear {path}: {e}")
    if ok:
        updater = shutil.which("update-desktop-database")
        if updater:
            try:
                subprocess.run([updater, str(_linux_data_home() / "applications")],
                               capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                pass
        log("[info] Si en el escritorio aparece como archivo de texto: clic derecho -> "
            "'Permitir lanzar' / 'Allow Launching'.")
    return ok


def remove_linux(cfg: Config, log: LogFn = print) -> tuple[int, int]:
    removed = failed = 0
    current = _linux_targets(cfg)
    for path in dict.fromkeys(current + _linux_legacy_targets(cfg)):
        try:
            if path.exists() or path.is_symlink():
                if not _is_ours(path, cfg):
                    log(f"[aviso] {path} no es de PyLanz: no se elimina.")
                    continue
                path.unlink()
                log(f"[ok] Eliminado: {path}")
                removed += 1
            elif path in current:
                log(f"[info] No existe: {path}")
        except OSError as e:
            log(f"[error] No se pudo eliminar {path}: {e}")
            failed += 1
    return removed, failed


# ------------------------------------------------------------------ API
def _remove_shortcuts(cfg: Config, log: LogFn) -> tuple[int, int]:
    if IS_WIN:
        return remove_windows(cfg, log)
    if IS_LINUX:
        return remove_linux(cfg, log)
    return 0, 0


def _rmtree_onerror(func, path, _exc):
    """Quita el atributo de solo lectura (Windows) y reintenta."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def remove_data_dir(cfg: Config, log: LogFn = print) -> tuple[int, int]:
    folder = cfg.data_dir
    if folder.is_symlink():
        log(f"[aviso] No se elimina {folder}: es un enlace simbólico.")
        return 0, 1
    if not folder.exists():
        log(f"[info] No existe: {folder}")
        return 0, 0
    if folder.name != DATA_DIRNAME or not folder.is_dir():
        log(f"[aviso] No se elimina {folder}: no es una carpeta {DATA_DIRNAME} normal.")
        return 0, 1
    last: Exception | None = None
    for _ in range(4):
        try:
            shutil.rmtree(folder, onerror=_rmtree_onerror)
        except OSError as e:
            last = e
        if not folder.exists():
            break
        time.sleep(0.4)
    if folder.exists():
        log(f"[error] No se pudo eliminar por completo {folder} (¿algún archivo en uso?): {last}")
        return 0, 1
    log(f"[ok] Eliminada la carpeta de datos: {folder}")
    return 1, 0


def create_all(cfg: Config, log: LogFn = print) -> bool:
    if not (IS_WIN or IS_LINUX):
        log("[error] Plataforma no soportada. PyLanz funciona en Windows y Linux.")
        return False
    if not _data_dir_is_safe(cfg):
        log(f"[error] La ruta de datos no es una carpeta segura: {cfg.data_dir}")
        return False
    if not cfg.app_file.is_file():
        log(f"[error] No se encuentra el archivo de aplicación: {cfg.app_file}")
        return False
    if cfg.app_file.suffix.lower() not in PY_SUFFIXES:
        log(f"[error] El archivo seleccionado no es Python (.py / .pyw): {cfg.app_file}")
        return False
    interpreter = cfg.interpreter
    if not interpreter.is_file():
        log(f"[error] No se encuentra el intérprete Python: {interpreter}")
        return False
    if IS_LINUX and not os.access(interpreter, os.X_OK):
        log(f"[error] El intérprete no tiene permisos de ejecución: {interpreter}")
        return False

    report_app_env(cfg.app_file, log, interpreter)

    # Si el lanzador se renombró, quita el que se creó con el nombre anterior.
    previous = load_settings(cfg.data_dir).get("launcher_name", "")
    if previous and previous != cfg.app_name:
        removed, _ = _remove_shortcuts(replace(cfg, app_name=previous), _quiet)
        if removed:
            log(f"[info] Reemplazado el lanzador anterior '{previous}'.")

    ico, png = make_icons(cfg, log)
    log(f"[info] Datos guardados en: {cfg.data_dir}")
    if _desktop_dir() is None:
        log("[aviso] No se encontró la carpeta del Escritorio: no se creará el acceso directo allí.")

    ok = create_windows(cfg, ico, log) if IS_WIN else create_linux(cfg, png, log)
    if ok:
        save_settings(cfg, launcher_name=cfg.app_name)
        log("[info] Si mueves la carpeta del proyecto, vuelve a crear el lanzador.")
    return ok


def remove_all(cfg: Config, log: LogFn = print) -> tuple[int, int]:
    """Elimina accesos directos y PL_data. Devuelve (eliminados, fallos)."""
    if not (IS_WIN or IS_LINUX):
        log("[aviso] Plataforma no soportada.")
        return 0, 1
    names = list(dict.fromkeys(
        n for n in (cfg.app_name, load_settings(cfg.data_dir).get("launcher_name", "")) if n))
    removed = failed = 0
    for name in names:  # el nombre actual y el usado al crear
        r, f = _remove_shortcuts(replace(cfg, app_name=name), log)
        removed, failed = removed + r, failed + f
    r, f = remove_data_dir(cfg, log)
    _win_refresh_icons()
    return removed + r, failed + f


# ------------------------------------------------------- utilidades de SO
def _win_setup_process() -> None:
    if not IS_WIN:
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pylanz")
    except Exception:
        pass


def _win_dark_titlebar(root) -> None:
    if not IS_WIN:
        return
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def _pick_font(root, candidates, fallback: str) -> str:
    available = set(tkfont.families(root))
    return next((c for c in candidates if c in available), fallback)


# ------------------------------------------------------------ logo "PLz"
_LOGO_CACHE: dict = {}


def make_logo(master, size: int, corner_bg: str = BG):
    key = (size, corner_bg)
    if key in _LOGO_CACHE:
        return _LOGO_CACHE[key]
    plate, letter, outside = _hex_to_rgb(SURFACE2), _hex_to_rgb(ACCENT), _hex_to_rgb(corner_bg)
    rows = []
    for cov in _logo_coverage(size, 3):
        row = []
        for n_out, n_plate, n_letter in cov:
            rgb = [(n_out * outside[i] + n_plate * plate[i] + n_letter * letter[i]) // 9
                   for i in range(3)]
            row.append("#%02x%02x%02x" % tuple(rgb))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows), to=(0, 0))
    _LOGO_CACHE[key] = img
    return img


# ------------------------------------------------------ helpers de dibujo
def _mix(a: str, b: str, t: float) -> str:
    ra, rb = _hex_to_rgb(a), _hex_to_rgb(b)
    return "#%02x%02x%02x" % tuple(round(ra[i] + (rb[i] - ra[i]) * t) for i in range(3))


def _ellipsize(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:max(1, limit - 1)] + "…"


def _ellipsize_left(text: str, limit: int) -> str:
    return text if len(text) <= limit else "…" + text[-max(1, limit - 1):]


def _round_rect(canvas, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


# -------------------------------------------------------------------- GUI
LEVEL_TAGS = {"[ok]": "ok", "[error]": "error", "[aviso]": "warn",
              "[sugerencia]": "warn", "[info]": "info"}
FINAL_W = 230
FINAL_MIN_H = 300
FINAL_ICON = 72
FINAL_MENU_ICON = 24


def _level_for(msg: str) -> str:
    if msg.startswith("==="):
        return "head"
    return next((tag for prefix, tag in LEVEL_TAGS.items() if msg.startswith(prefix)), "info")


class LanzadorGUI:
    def __init__(self, root, cfg: Config):
        self.root = root
        self._q: queue.Queue = queue.Queue()
        self._refresh_job = None
        self._preview_job = None
        self._final_photos = (None, None)
        self._final_cache = None
        self._final_info = (DEFAULT_APP_NAME, "", False, "none",
                            DEFAULT_APP_FILE.parent / DATA_DIRNAME, False)
        self._desktop = "pending"
        self._badge = None
        self._badge_job = None
        self._pulse_job = None
        self._reported_app = None
        self._alive = True
        self._log_history: deque = deque(maxlen=MAX_LOG_LINES)

        root.title("PyLanz")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(840, sw - 40), min(740, sh - 80)
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}")
        root.minsize(min(760, w), min(520, h))

        saved = load_settings()
        python_saved = saved.get("python_executable", "")
        self._python = cfg.python_executable or (
            Path(python_saved) if python_saved and Path(python_saved).is_file() else None)
        self.var_name = tk.StringVar(value=saved.get("app_name", cfg.app_name))
        self.var_app = tk.StringVar(
            value=saved.get("app_file", str(cfg.app_file) if cfg.app_file.is_file() else ""))
        self.var_icon = tk.StringVar(
            value=saved.get("icon_source", str(cfg.icon_source) if cfg.icon_source.is_file() else ""))

        self._apply_theme()
        self._set_window_icon()
        self._build_ui()
        self._restore_log(saved.get("log_lines", []))

        self._refresh_app_info()
        self._schedule_preview(delay=0)
        threading.Thread(target=self._detect_desktop, daemon=True).start()
        self.var_app.trace_add("write", lambda *_: (self._schedule_refresh(),
                                                    self._schedule_preview(delay=350)))
        self.var_icon.trace_add("write", lambda *_: self._schedule_preview())
        self.var_name.trace_add("write", lambda *_: self._schedule_preview(delay=120))
        self._drain_queue()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        _win_dark_titlebar(root)

    # ---------------- tema ----------------
    def _apply_theme(self):
        self.root.configure(bg=BG)
        self.font_ui = _pick_font(
            self.root, ("Segoe UI", "Inter", "Ubuntu", "Cantarell", "DejaVu Sans"), "Helvetica")
        self.font_mono = _pick_font(
            self.root, ("Cascadia Mono", "Consolas", "JetBrains Mono", "Ubuntu Mono",
                        "DejaVu Sans Mono"), "Courier")
        ui = self.font_ui

        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass

        s.configure(".", background=BG, foreground=TEXT, font=(ui, 10), bordercolor=BORDER,
                    focuscolor=BG, troughcolor=BG)
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Title.TLabel", font=(ui, 15, "bold"))
        s.configure("Muted.TLabel", foreground=MUTED, font=(ui, 9))
        s.configure("Section.TLabel", foreground=MUTED, font=(ui, 8, "bold"))

        s.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT, insertcolor=TEXT,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=8,
                    selectbackground=ACCENT_DIM, selectforeground="#ffffff")
        s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
              darkcolor=[("focus", ACCENT)])

        def flat_button(name, bg, hover, fg, off_bg, border, padding, bold=False):
            s.configure(name, background=bg, foreground=fg, bordercolor=border,
                        lightcolor=bg, darkcolor=bg, borderwidth=1, focusthickness=0,
                        padding=padding, font=(ui, 10, "bold") if bold else (ui, 10))
            s.map(name,
                  background=[("disabled", off_bg), ("active", hover)],
                  lightcolor=[("disabled", off_bg), ("active", hover)],
                  darkcolor=[("disabled", off_bg), ("active", hover)],
                  bordercolor=[("disabled", BORDER), ("active", hover)],
                  foreground=[("disabled", DISABLED)])

        flat_button("Accent.TButton", ACCENT, ACCENT_HOVER, "#ffffff", SURFACE2, ACCENT,
                    (18, 9), bold=True)
        flat_button("Ghost.TButton", SURFACE2, HOVER, TEXT, SURFACE, BORDER, (14, 9))

        s.configure("Link.TButton", background=BG, foreground=MUTED, bordercolor=BG,
                    lightcolor=BG, darkcolor=BG, borderwidth=0, focusthickness=0,
                    padding=(0, 4), font=(ui, 9))
        s.map("Link.TButton", background=[("active", BG)], lightcolor=[("active", BG)],
              darkcolor=[("active", BG)], bordercolor=[("active", BG)],
              foreground=[("active", TEXT)])

        s.layout("Log.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {
                "sticky": "ns",
                "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        s.configure("Log.Vertical.TScrollbar", background=HOVER, troughcolor=BG,
                    bordercolor=BG, lightcolor=HOVER, darkcolor=HOVER, gripcount=0, width=8)
        s.map("Log.Vertical.TScrollbar", background=[("active", DISABLED)],
              lightcolor=[("active", DISABLED)], darkcolor=[("active", DISABLED)])

    def _set_window_icon(self):
        self._icons = [make_logo(self.root, n) for n in (16, 32, 64)]
        self.root.iconphoto(True, *self._icons)
        self._header_logo = make_logo(self.root, 40)

    # ---------------- UI ----------------
    def _build_ui(self):
        body = ttk.Frame(self.root, padding=(28, 24, 28, 22))
        body.pack(fill="both", expand=True)

        head = ttk.Frame(body)
        head.pack(fill="x")
        tk.Label(head, image=self._header_logo, bg=BG, bd=0).pack(side="left")
        titles = ttk.Frame(head)
        titles.pack(side="left", padx=(14, 0))
        ttk.Label(titles, text="PyLanz", style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles, text="Crea accesos directos para tus apps Python",
                  style="Muted.TLabel").pack(anchor="w")

        tk.Frame(body, height=1, bg=BORDER).pack(fill="x", pady=(18, 0))

        cols = ttk.Frame(body)
        cols.pack(fill="x")
        left = ttk.Frame(cols)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(cols)
        right.pack(side="right", fill="y", padx=(22, 0))

        self._field(left, "NOMBRE VISIBLE", self.var_name)
        self._field(left, "APLICACIÓN (.PY)", self.var_app,
                    lambda: self._pick_file(self.var_app, [("Python", "*.py *.pyw")]))
        self._field(left, "ICONO (OPCIONAL)", self.var_icon,
                    lambda: self._pick_file(
                        self.var_icon, [("Imágenes", "*.png *.jpg *.jpeg *.bmp *.ico")]))
        ttk.Button(left, text="✕  Quitar icono", style="Link.TButton",
                   command=lambda: self.var_icon.set("")).pack(anchor="w", pady=(4, 0))

        ttk.Label(right, text="VERSIÓN FINAL", style="Section.TLabel").pack(anchor="w", pady=(16, 5))
        self.final = tk.Canvas(
            right, width=FINAL_W, height=FINAL_MIN_H, bg=SURFACE,
            highlightthickness=1, highlightbackground=BORDER, bd=0)
        self.final.pack(fill="both", expand=True)
        self.final.bind("<Configure>", lambda _e: self._draw_final())
        ttk.Button(right, text="▸  Abrir carpeta de datos", style="Link.TButton",
                   command=self._open_folder).pack(anchor="w", pady=(4, 0))

        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(16, 0))
        self.btn_create = ttk.Button(btns, text="Crear lanzador", style="Accent.TButton",
                                     command=self._on_create)
        self.btn_create.pack(side="left")
        self.btn_remove = ttk.Button(btns, text="Eliminar", style="Ghost.TButton",
                                     command=self._on_remove)
        self.btn_remove.pack(side="left", padx=(8, 0))
        ttk.Button(btns, text="Limpiar registro", style="Ghost.TButton",
                   command=self._clear_log).pack(side="right")

        ttk.Label(body, text="REGISTRO", style="Section.TLabel").pack(anchor="w", pady=(20, 6))
        logfrm = ttk.Frame(body)
        logfrm.pack(fill="both", expand=True)
        self.txt = tk.Text(
            logfrm, height=8, wrap="word", state="disabled", bg=SURFACE, fg=TEXT,
            insertbackground=TEXT, relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=BORDER, padx=12, pady=10,
            font=(self.font_mono, 9), spacing1=2, selectbackground=ACCENT_DIM,
            selectforeground="#ffffff")
        scroll = ttk.Scrollbar(logfrm, orient="vertical", style="Log.Vertical.TScrollbar",
                               command=self.txt.yview)
        self.txt.configure(yscrollcommand=scroll.set)
        self.txt.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y", padx=(6, 0))

        self.txt.tag_configure("ok", foreground=ACCENT)
        self.txt.tag_configure("error", foreground=ERROR)
        self.txt.tag_configure("warn", foreground=TEXT)
        self.txt.tag_configure("info", foreground=MUTED)
        self.txt.tag_configure("head", foreground=TEXT, font=(self.font_mono, 9, "bold"))

    def _field(self, parent, label, var, browse=None):
        ttk.Label(parent, text=label, style="Section.TLabel").pack(anchor="w", pady=(16, 5))
        row = ttk.Frame(parent)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)
        if browse:
            ttk.Button(row, text="···", width=4, style="Ghost.TButton",
                       command=browse).pack(side="left", padx=(8, 0))

    # ---------------- versión final ----------------
    def _schedule_preview(self, delay: int = 250):
        if not self._alive:
            return
        if self._preview_job is not None:
            try:
                self.root.after_cancel(self._preview_job)
            except tk.TclError:
                pass
        self._preview_job = self.root.after(delay, self._run_preview)

    def _run_preview(self):
        self._preview_job = None
        if not self._alive:
            return
        if self._badge is not None:
            self._set_badge(None)
        self._update_final()

    def _detect_desktop(self):
        self._q.put(("desktop", _desktop_dir()))

    def _open_folder(self):
        folder = self._final_info[4]
        if not folder.is_dir():
            folder = folder.parent
        try:
            if not folder.is_dir():
                self.log(f"[aviso] La carpeta no existe: {folder}")
                return
            if IS_WIN:
                os.startfile(str(folder))  # type: ignore[attr-defined]
            else:
                opener = shutil.which("xdg-open") or shutil.which("gio")
                if not opener:
                    self.log("[aviso] No se encontró xdg-open ni gio para abrir la carpeta.")
                    return
                command = ([opener, "open", str(folder)] if Path(opener).name == "gio"
                           else [opener, str(folder)])
                subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.log(f"[aviso] No se pudo abrir la carpeta: {e}")

    def _final_target(self, cfg: Config) -> tuple[str, str]:
        if IS_WIN:
            return cfg.file_label, f"{cfg.file_label}.lnk"
        if IS_LINUX:
            return cfg.display_name, f"{cfg.file_label}.desktop"
        return cfg.app_name, ""

    def _final_icon_photos(self, path: Path):
        sizes = (FINAL_ICON, FINAL_MENU_ICON)
        if _load_pillow() is not None:
            try:
                Image = _load_pillow()
                img = _normalize_icon_image(path)
                out = []
                for n in sizes:
                    buf = io.BytesIO()
                    img.resize((n, n), _lanczos(Image)).save(buf, format="PNG")
                    out.append(tk.PhotoImage(
                        master=self.root, data=base64.b64encode(buf.getvalue())))
                return tuple(out)
            except Exception:
                pass
        try:
            base = tk.PhotoImage(master=self.root, file=str(path))
        except Exception:
            return None, None
        out = []
        for n in sizes:
            factor = max(1, (max(base.width(), base.height()) + n - 1) // n)
            out.append(base.subsample(factor, factor) if factor > 1 else base)
        return tuple(out)

    def _update_final(self):
        raw = self.var_icon.get().strip()
        photos, icon_state = (None, None), "none"
        if raw:
            try:
                path = Path(raw).expanduser()
                key = (str(path), path.stat().st_mtime_ns) if path.is_file() else None
            except (OSError, ValueError, RuntimeError):
                path, key = None, None
            if key is None:
                icon_state = "missing"
            else:
                if self._final_cache and self._final_cache[0] == key:
                    photos = self._final_cache[1]
                else:
                    photos = self._final_icon_photos(path)
                    self._final_cache = (key, photos)
                icon_state = "ok" if photos[0] is not None else "nopreview"
        self._final_photos = photos

        try:
            cfg = self._current_cfg()
            label, fname = self._final_target(cfg)
            app_ok = bool(self.var_app.get().strip()) and cfg.app_file.is_file()
            folder = cfg.data_dir
        except (OSError, ValueError, RuntimeError):
            label, fname, app_ok = self.var_name.get().strip() or DEFAULT_APP_NAME, "", False
            folder = DEFAULT_APP_FILE.parent / DATA_DIRNAME
        self._final_info = (label, fname, app_ok, icon_state, folder, folder.is_dir())
        self._draw_final()

    def _draw_final(self):
        if not self._alive:
            return
        c = self.final
        c.delete("all")
        w = c.winfo_width() if c.winfo_width() > 1 else FINAL_W
        h = c.winfo_height() if c.winfo_height() > 1 else FINAL_MIN_H
        label, fname, app_ok, icon_state, folder, folder_exists = self._final_info
        big, small = self._final_photos
        ui = self.font_ui
        initial = (label.strip()[:1] or "?").upper()

        top = _mix(SURFACE, ACCENT_DIM, 0.28)
        steps = 24
        for i in range(steps):
            c.create_rectangle(0, h * i // steps, w, h * (i + 1) // steps + 1,
                               fill=_mix(top, BG, i / (steps - 1)), outline="")
        c.create_text(12, 12, anchor="w", text="ESCRITORIO", fill=MUTED, font=(ui, 7, "bold"))

        cx = w // 2
        th = 134
        ty = 26 + max(0, (h - 150 - th) // 2)
        _round_rect(c, cx - 66, ty, cx + 66, ty + th, 12,
                    fill=_mix(BG, ACCENT_DIM, 0.55), outline=ACCENT_DIM, width=1, tags="tile")
        icy = ty + 14 + FINAL_ICON // 2
        if big is not None:
            c.create_image(cx, icy, image=big)
        else:
            half = FINAL_ICON // 2
            _round_rect(c, cx - half, icy - half, cx + half, icy + half, 18,
                        fill=SURFACE2, outline=BORDER)
            c.create_text(cx, icy, text=initial, fill=ACCENT, font=(ui, 28, "bold"))
        lines = textwrap.wrap(label, width=17, max_lines=2, placeholder="…") or [label]
        ly = ty + 14 + FINAL_ICON + 10
        for line in lines:
            c.create_text(cx + 1, ly + 1, text=line, fill="#000000", font=(ui, 9), anchor="n")
            c.create_text(cx, ly, text=line, fill="#ffffff", font=(ui, 9), anchor="n")
            ly += 15
        if self._badge == "created":
            bx, by = cx + 58, ty + 8
            c.create_oval(bx - 11, by - 11, bx + 11, by + 11, fill=ACCENT, outline=BG, width=2)
            c.create_text(bx, by, text="✓", fill="#ffffff", font=(ui, 10, "bold"))

        my = h - 104
        c.create_text(12, my - 10, anchor="w", text="MENÚ DE APLICACIONES",
                      fill=MUTED, font=(ui, 7, "bold"))
        _round_rect(c, 10, my, w - 10, my + 34, 8, fill=SURFACE, outline=BORDER)
        if small is not None:
            c.create_image(28, my + 17, image=small)
        else:
            _round_rect(c, 16, my + 5, 40, my + 29, 6, fill=SURFACE2, outline=BORDER)
            c.create_text(28, my + 17, text=initial, fill=ACCENT, font=(ui, 10, "bold"))
        c.create_text(48, my + 17, anchor="w", text=_ellipsize(label, 16), fill=TEXT, font=(ui, 9))
        if fname:
            c.create_text(w - 16, my + 17, anchor="e", text=Path(fname).suffix,
                          fill=DISABLED, font=(ui, 7))

        if self._badge == "created":
            text, color = "✓  Lanzador creado", ACCENT
        elif self._badge == "removed":
            text, color = "Lanzador eliminado", MUTED
        elif not app_ok:
            text, color = "Elige una aplicación (.py)", MUTED
        elif icon_state == "missing":
            text, color = "Icono no encontrado", ERROR
        elif icon_state == "nopreview":
            text, color = "Sin vista previa del icono", MUTED
        elif icon_state == "none":
            text, color = "Sin icono · se generará automático", MUTED
        else:
            text, color = "Listo para crear", TEXT
        c.create_text(cx, h - 44, text=text, fill=color, font=(ui, 8, "bold"))
        prefix = "Datos: " if folder_exists else "Se creará en: "
        c.create_text(cx, h - 29, text=prefix + _ellipsize_left(str(folder), 40 - len(prefix)),
                      fill=MUTED, font=(ui, 7))
        if self._desktop == "pending":
            dtext, dcolor = "Escritorio: buscando…", MUTED
        elif self._desktop is None:
            dtext, dcolor = "Escritorio: no encontrado", ERROR
        else:
            dtext, dcolor = "Escritorio: ✓ " + _ellipsize(Path(self._desktop).name, 22), ACCENT
        c.create_text(cx, h - 14, text=dtext, fill=dcolor, font=(ui, 7))

    def _set_badge(self, kind):
        if not self._alive:
            return
        if self._badge_job is not None:
            try:
                self.root.after_cancel(self._badge_job)
            except tk.TclError:
                pass
            self._badge_job = None
        self._badge = kind
        self._update_final()
        if kind == "created":
            self._pulse()
        if kind:
            try:
                self._badge_job = self.root.after(6000, lambda: self._set_badge(None))
            except tk.TclError:
                self._badge_job = None

    def _pulse(self, step: int = 0):
        if not self._alive:
            return
        if self._pulse_job is not None:
            try:
                self.root.after_cancel(self._pulse_job)
            except tk.TclError:
                pass
            self._pulse_job = None
        try:
            if step >= 6:
                self.final.itemconfigure("tile", outline=ACCENT, width=2)
                return
            on = step % 2 == 0
            self.final.itemconfigure("tile", outline=ACCENT_HOVER if on else ACCENT_DIM,
                                     width=3 if on else 1)
            self._pulse_job = self.root.after(120, self._pulse, step + 1)
        except tk.TclError:
            self._pulse_job = None

    # ---------------- utilidades ----------------
    def _pick_file(self, var, filetypes):
        current = Path(var.get()).expanduser().parent
        path = filedialog.askopenfilename(
            filetypes=filetypes, initialdir=str(current) if current.is_dir() else None)
        if path:
            var.set(path)

    def log(self, msg: str, level: str | None = None):
        """Seguro desde cualquier hilo: encola el mensaje para la interfaz."""
        self._q.put(("log", msg, level or _level_for(msg)))

    def _append_log_to_ui(self, msg: str, level: str):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n", level)
        total = int(self.txt.index("end-1c").split(".")[0])
        if total > MAX_LOG_LINES:  # el widget tampoco crece sin límite
            self.txt.delete("1.0", f"{total - MAX_LOG_LINES + 1}.0")
        self.txt.see("end")
        self.txt.configure(state="disabled")
        self._log_history.append(msg)

    def _restore_log(self, lines: list[str]):
        self.txt.configure(state="normal")
        for line in (lines if isinstance(lines, list) else [])[-MAX_LOG_LINES:]:
            if isinstance(line, str):
                self.txt.insert("end", line + "\n", _level_for(line))
                self._log_history.append(line)
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _drain_queue(self):
        if not self._alive:
            return
        try:
            while True:
                event = self._q.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._append_log_to_ui(event[1], event[2])
                elif kind == "done":
                    self._set_busy(False)
                elif kind == "badge":
                    self._set_badge(event[1])
                elif kind == "desktop":
                    self._desktop = event[1]
                    self._update_final()
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            self.root.after(80, self._drain_queue)
        except tk.TclError:
            pass

    def _on_close(self):
        self._alive = False
        try:
            cfg = self._current_cfg()
            if self.var_app.get().strip() and cfg.data_dir.is_dir():
                save_settings(cfg, log_lines=list(self._log_history))
        except (OSError, ValueError, RuntimeError):
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _clear_log(self):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")
        self._log_history.clear()

    def _set_busy(self, busy: bool):
        state = "disabled" if busy else "normal"
        self.btn_create.configure(state=state)
        self.btn_remove.configure(state=state)

    def _current_cfg(self) -> Config:
        app_raw = self.var_app.get().strip()
        icon_raw = self.var_icon.get().strip()
        return make_config(
            app_file=_abs(app_raw) if app_raw else DEFAULT_APP_FILE,
            app_name=self.var_name.get().strip() or DEFAULT_APP_NAME,
            icon_source=_abs(icon_raw) if icon_raw else Path(""),
            python_executable=self._python,
        )

    def _schedule_refresh(self):
        if not self._alive:
            return
        if self._refresh_job is not None:
            try:
                self.root.after_cancel(self._refresh_job)
            except tk.TclError:
                pass
        self._refresh_job = self.root.after(500, self._refresh_app_info)

    def _refresh_app_info(self):
        """Revisa (una vez por archivo) si a la app le faltan Qt o Tkinter."""
        self._refresh_job = None
        raw_app = self.var_app.get().strip()
        if not self._alive or not raw_app:
            return
        try:
            app = _abs(raw_app)
            if not app.is_file() or app == self._reported_app:
                return
        except (TypeError, ValueError, OSError):
            return
        self._reported_app = app
        interpreter = self._python or default_interpreter()
        threading.Thread(target=report_app_env, args=(app, self.log, interpreter),
                         daemon=True).start()

    # ---------------- acciones ----------------
    def _run_in_thread(self, func, *args, ok_event: str | None = None, ok_check=bool):
        self._set_busy(True)

        def worker():
            try:
                result = func(*args)
                if ok_event and ok_check(result):
                    self._q.put(("badge", ok_event))
            except Exception as e:  # nunca dejar la interfaz bloqueada
                self.log(f"[error] {e}")
            finally:
                self._q.put(("done",))

        threading.Thread(target=worker, daemon=True).start()

    def _on_create(self):
        cfg = self._current_cfg()
        if not self.var_app.get().strip() or not cfg.app_file.is_file():
            messagebox.showerror("Error", "Selecciona un archivo Python existente (.py).")
            return
        self.log(f"=== Creando lanzador para '{cfg.app_name}' ===")
        self._run_in_thread(create_all, cfg, self.log, ok_event="created")

    def _on_remove(self):
        cfg = self._current_cfg()
        if not messagebox.askyesno(
                "Eliminar lanzador",
                f"¿Eliminar el lanzador '{cfg.app_name}'?\n\n"
                f"Se borran los accesos directos y la carpeta completa:\n"
                f"{cfg.data_dir}\n"
                f"(iconos generados y datos guardados). No se borra la app."):
            return
        self.log(f"=== Eliminando lanzador de '{cfg.app_name}' ===")
        self._run_in_thread(remove_all, cfg, self.log, ok_event="removed",
                            ok_check=lambda r: r[0] > 0 and r[1] == 0)


# ------------------------------------------------------------------ CLI
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pylanz.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cli", action="store_true", help="modo consola (sin interfaz)")
    p.add_argument("--remove", action="store_true",
                   help="elimina los accesos directos y PL_data (implica --cli)")
    p.add_argument("--app", metavar="ARCHIVO.py", help="aplicación a lanzar")
    p.add_argument("--name", metavar="NOMBRE", help="nombre visible del lanzador")
    p.add_argument("--icon", metavar="IMAGEN", help="imagen para el icono (png, jpg, bmp, ico)")
    p.add_argument("--python", metavar="INTERPRETE", help="intérprete Python de la aplicación")
    p.add_argument("--version", action="version", version=f"PyLanz {__version__}")
    return p


def cfg_from_args(args: argparse.Namespace) -> Config:
    return make_config(
        app_file=_abs(args.app) if args.app else DEFAULT_APP_FILE,
        app_name=(args.name or "").strip() or DEFAULT_APP_NAME,
        icon_source=_abs(args.icon) if args.icon else Path(""),
        python_executable=_abs(args.python) if args.python else None,
    )


def main_cli(cfg: Config, remove: bool = False) -> int:
    if remove:
        _removed, failed = remove_all(cfg, print)
        return 0 if failed == 0 else 1
    return 0 if create_all(cfg, print) else 1


def main_gui(cfg: Config) -> int:
    if tk is None:
        print("Tkinter no está instalado (Linux: sudo apt install python3-tk). "
              "Usa --cli para el modo consola.", file=sys.stderr)
        return 1
    _win_setup_process()
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"No se pudo abrir la interfaz gráfica ({e}). Usa --cli.", file=sys.stderr)
        return 1
    LanzadorGUI(root, cfg)
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.app and not args.remove and not _abs(args.app).is_file():
        parser.error(f"No existe el archivo indicado: {args.app}")
    if args.python and not _abs(args.python).is_file():
        parser.error(f"No existe el intérprete indicado: {args.python}")
    cfg = cfg_from_args(args)
    if args.cli or args.remove:
        return main_cli(cfg, remove=args.remove)
    return main_gui(cfg)


if __name__ == "__main__":
    sys.exit(main())