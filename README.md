<div align="center">

<!-- Banner y título con la paleta exacta de PyLanz: Negro (#0a0a0b), Gris (#1a1b1e) y Celeste Oscuro (#1f8fb0) -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0a0a0b,55:164f61,100:1f8fb0&height=180&section=header&text=PyLanz&fontSize=56&fontColor=d9dbde&fontAlignY=38&desc=Accesos%20directos%20nativos%20(.lnk%20%7C%20.desktop)%20para%20Python&descSize=16&descAlignY=62&descColor=2aa3c7" width="100%" alt="PyLanz Banner"/>

[![Python](https://img.shields.io/badge/Python-3.8%2B-1f8fb0?style=for-the-badge&logo=python&logoColor=d9dbde&labelColor=121315)](https://www.python.org/)
[![Plataformas](https://img.shields.io/badge/Plataformas-Windows%20%7C%20Linux-1f8fb0?style=for-the-badge&labelColor=121315)](#compatibilidad-y-requisitos)
[![Dependencias](https://img.shields.io/badge/Dependencias-Cero%20(Stdlib)-1f8fb0?style=for-the-badge&labelColor=121315)](#arquitectura-y-filosofía)
[![Licencia](https://img.shields.io/badge/Licencia-MIT-164f61?style=for-the-badge&labelColor=121315)](LICENCIA)

**Un único archivo autocontenido (`Pylanz/pylanz.py`) con interfaz gráfica en Tkinter y modo CLI.**

[Características](#características) •
[Arquitectura](#arquitectura-y-filosofía) •
[Requisitos](#compatibilidad-y-requisitos) •
[Uso GUI](#modo-interfaz-gráfica-gui) •
[Uso CLI](#modo-consola-cli) •
[Argumentos](#referencia-de-argumentos)

</div>

---

## Características

* **Portabilidad total:** Todo el motor (interfaz gráfica, modo consola, diagnóstico AST y generación de íconos) vive dentro de `Pylanz/pylanz.py`. No requiere conexión a Internet ni paquetes externos obligatorios.
* **Nativo en Windows y Linux:**
  * **Windows:** Crea accesos directos `.lnk` mediante PowerShell y `WScript.Shell`, localiza el Escritorio real con la API `SHGetKnownFolderPath` (compatible con carpetas redirigidas a OneDrive y cualquier idioma) y ejecuta tu aplicación usando `pythonw.exe` para evitar ventanas de consola en segundo plano.
  * **Linux:** Genera lanzadores `.desktop` cumpliendo la especificación XDG en `~/.local/share/applications/` y en el Escritorio, asigna permisos de ejecución con `chmod +x`, registra confianza en GNOME mediante `gio` (`metadata::trusted`) y firma cada lanzador con `X-PyLanz-ID` para no sobrescribir ni borrar accesos directos ajenos.
* **Doble flujo de trabajo:** Incluye una interfaz oscura con vista previa en tiempo real del Escritorio y del Menú de Aplicaciones, además de un modo consola (`--cli`) pensado para scripts de instalación y despliegue.
* **Generación de íconos sin dependencias:** Codifica imágenes PNG RGBA y archivos `.ico` desde cero usando únicamente la biblioteca estándar (`struct` y `zlib`). Si tienes `Pillow` instalado, redimensiona y centra archivos `.jpg`, `.bmp` o `.ico`, o genera un ícono automático con la inicial de tu aplicación.
* **Diagnóstico preventivo del entorno:** Analiza el árbol sintáctico (AST) de tu script para detectar `Tkinter`, `PyQt5`, `PyQt6`, `PySide2` o `PySide6`, verificando que existan en el intérprete elegido (incluidos los plugins XCB/Wayland en Linux) antes de crear el acceso directo.

---

## Arquitectura y filosofía

PyLanz mantiene limpio el directorio de tu proyecto. Todo lo que genera se aísla dentro de una única carpeta `PL_data/` junto a tu aplicación:

```text
mi_proyecto/
├── APP.py                    # Tu aplicación Python (.py o .pyw)
├── pylanz.py                 # Script único de PyLanz
└── PL_data/                  # Creada automáticamente (y eliminada por completo con --remove)
    ├── pylanz.json           # Preferencias, historial de registro y nombre activo del lanzador
    ├── icon.png              # Ícono normalizado a 256×256 px
    ├── icon.ico              # Ícono multi-resolución (solo en Windows)
    └── Mi App.lnk/.desktop   # Copia local de respaldo del acceso directo
```

> **Limpieza atómica:** Al ejecutar `--remove` o pulsar **Eliminar** en la ventana, PyLanz borra los accesos directos del Escritorio, la entrada del menú de aplicaciones y toda la carpeta `PL_data/`, dejando intacto tu código fuente.

---

## Compatibilidad y requisitos

| Componente | Requisito | Detalles |
| :--- | :--- | :--- |
| **Python** | `3.8` o superior | Compatible con entornos virtuales (`venv`, `conda`) mediante `--python`. |
| **Interfaz Gráfica** | `tkinter` *(estándar)* | En Debian/Ubuntu: `sudo apt install python3-tk`. El modo `--cli` no requiere Tkinter. |
| **Íconos avanzados** | `Pillow` *(opcional)* | `pip install Pillow` añade soporte para `.jpg`, `.bmp` e íconos con inicial. |
| **Sistemas Operativos** | `Windows` y `Linux` | Windows usa PowerShell + COM; Linux usa estándares XDG (`xdg-user-dir`, `gio`). |

---

## Instalación

Clona el repositorio o copia únicamente el archivo `Pylanz/pylanz.py` dentro de la carpeta raíz de tu aplicación:

```bash
git clone [https://github.com/tu-usuario/Pylanz.git](https://github.com/tu-usuario/Pylanz.git)
cd Pylanz
```

---

## Modo Interfaz Gráfica (GUI)

Ejecuta el script sin argumentos para abrir la ventana principal:

* **En Windows:**
  ```powershell
  python Pylanz\pylanz.py
  ```
* **En Linux:**
  ```bash
  python3 Pylanz/pylanz.py
  ```

### Flujo en la ventana principal
1. **Nombre visible:** Define el título que aparecerá bajo el ícono en el Escritorio y en el menú de aplicaciones.
2. **Aplicación (`.py`):** Si existe `APP.py` o `app.py` junto a `pylanz.py`, se detecta automáticamente; de lo contrario, selecciónalo con el botón `···`.
3. **Ícono (opcional):** Elige una imagen (`.png`, `.jpg`, `.bmp`, `.ico`) o déjalo vacío para generar el ícono automático.
4. **Vista previa y creación:** Revisa el resultado en el panel **Versión Final** y haz clic en **Crear lanzador**.

> **Nota para Linux (GNOME / Ubuntu):** Si el acceso directo en el Escritorio aparece inicialmente como un archivo de texto, haz clic derecho sobre él y selecciona **Permitir lanzar** (*Allow Launching*).

---

## Modo Consola (CLI)

Ideal para automatizar instalaciones o crear lanzadores sin abrir ventanas gráficas.

### 1. Crear un acceso directo

* **Windows (PowerShell / CMD):**
  ```powershell
  python Pylanz\pylanz.py --cli --app "C:\Proyectos\MiApp\main.py" --name "Mi App" --icon "C:\Proyectos\MiApp\logo.png"
  ```
* **Linux (Bash / Zsh):**
  ```bash
  python3 Pylanz/pylanz.py --cli --app ./mi_app/main.py --name "Mi App" --icon ./mi_app/logo.png
  ```

### 2. Usar un entorno virtual (`venv` / `conda`)

Indica la ruta exacta del intérprete con `--python` para que el lanzador ejecute tu aplicación con sus dependencias instaladas:

* **Windows:**
  ```powershell
  python Pylanz\pylanz.py --cli --app .\app.py --name "Mi App" --python ".\.venv\Scripts\python.exe"
  ```
* **Linux:**
  ```bash
  python3 Pylanz/pylanz.py --cli --app ./app.py --name "Mi App" --python "./.venv/bin/python"
  ```

### 3. Eliminar accesos directos y limpiar `PL_data`

```bash
python3 Pylanz/pylanz.py --remove --app ./mi_app/main.py --name "Mi App"
```

---

## Referencia de argumentos

| Argumento | Descripción |
| :--- | :--- |
| `--cli` | Ejecuta PyLanz en modo consola sin abrir la interfaz gráfica. |
| `--remove` | Elimina los accesos directos creados y la carpeta `PL_data` (implica `--cli`). |
| `--app ARCHIVO.py` | Ruta al script Python (`.py` o `.pyw`) que ejecutará el acceso directo. |
| `--name NOMBRE` | Nombre visible del lanzador en el Escritorio y menú de aplicaciones. |
| `--icon IMAGEN` | Ruta a la imagen para el ícono (`.png`, `.jpg`, `.jpeg`, `.bmp`, `.ico`). |
| `--python INTERPRETE` | Ruta al ejecutable de Python con el que se iniciará la aplicación. |
| `--version` | Muestra la versión instalada (`PyLanz 1.0.0`) y finaliza. |
| `-h`, `--help` | Muestra la ayuda completa en terminal. |

---

## Personalización como plantilla

Si distribuyes `pylanz.py` dentro de tu propio repositorio, puedes editar las constantes de la cabecera del archivo para adaptar los valores iniciales:

```python
APP_NAMES = ("APP.py", "app.py")        # Archivos detectados automáticamente junto a pylanz.py
DEFAULT_APP_NAME = "Paint Node"         # Nombre visible por defecto
DESKTOP_CATEGORIES = "Utility;"         # Categoría XDG en el menú de Linux
```

> **Importante:** Si mueves la carpeta del proyecto a otra ubicación después de crear el acceso directo, vuelve a ejecutar PyLanz y pulsa **Crear lanzador** para actualizar las rutas internas.

<div align="center">
  <img src="https://capsule-render.vercel.app/api?type=waving&color=0:1f8fb0,45:164f61,100:0a0a0b&height=90&section=footer" width="100%" alt="PyLanz Footer"/>
</div>
