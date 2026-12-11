
<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0a0a0b,55:164f61,100:1f8fb0&height=165&section=header&text=PyLanz&fontSize=54&fontColor=d9dbde&fontAlignY=38&desc=Lanzadores%20nativos%20para%20aplicaciones%20Python&descSize=15&descAlignY=62&descColor=2aa3c7" width="100%" alt="PyLanz"/>

[![Python](https://img.shields.io/badge/Python-3.8%2B-1f8fb0?style=for-the-badge&logo=python&logoColor=white&labelColor=121315)](https://www.python.org/)
[![Plataformas](https://img.shields.io/badge/Plataformas-Windows%20%7C%20Linux-1f8fb0?style=for-the-badge&labelColor=121315)](#compatibilidad)
[![Dependencias](https://img.shields.io/badge/Dependencias-Biblioteca%20est%C3%A1ndar-1f8fb0?style=for-the-badge&labelColor=121315)](#requisitos)
[![Licencia](https://img.shields.io/badge/Licencia-MIT-164f61?style=for-the-badge&labelColor=121315)](LICENSE)

**Lanzadores nativos de escritorio para aplicaciones Python.**

Un administrador ligero, independiente y multiplataforma de lanzadores.

</div>

---

# PyLanz

PyLanz es una utilidad ligera desarrollada en Python para crear, administrar y eliminar accesos directos nativos de aplicaciones en Windows y Linux.

Proporciona una interfaz gráfica (GUI) y una interfaz de línea de comandos (CLI), que permiten ejecutar aplicaciones Python directamente desde el escritorio o el menú de aplicaciones sin necesidad de compilarlas en archivos ejecutables.

**Arquitectura de un solo archivo. Dependencias mínimas. Integración nativa.**

## Contenido

- [Características](#características)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Archivos generados](#archivos-generados)
- [Configuración](#configuración)
- [Compatibilidad](#compatibilidad)
- [Seguridad y confiabilidad](#seguridad-y-confiabilidad)
- [Arquitectura](#arquitectura)
- [Limitaciones](#limitaciones)
- [Buenas prácticas](#buenas-prácticas)

## Características

- **Arquitectura independiente:** Se distribuye como un único script de Python, sin necesidad de un proceso de instalación complejo.
- **Accesos directos nativos:** Crea accesos directos `.lnk` en Windows y lanzadores `.desktop` en Linux.
- **Ejecución directa:** Ejecuta la aplicación original `.py` o `.pyw` sin compilar su código fuente.
- **Compatibilidad multiplataforma:** Diseñado para entornos Windows y Linux.
- **Entornos virtuales:** Admite intérpretes de Python personalizados mediante `--python`.
- **Almacenamiento aislado:** Mantiene la configuración, los iconos y los archivos internos dentro de `PL_data/`.
- **Interfaz gráfica:** Incluye una interfaz Tkinter con vista previa de iconos y administración de lanzadores.
- **Interfaz de línea de comandos:** Permite crear y eliminar lanzadores mediante operaciones automatizadas.
- **Procesamiento de imágenes opcional:** Utiliza Pillow para admitir formatos de imagen adicionales y generar iconos.
- **Sin dependencias externas obligatorias:** La funcionalidad principal utiliza la biblioteca estándar de Python.

## Requisitos

### Requisitos mínimos

| Componente | Requisito |
|---|---|
| Python | 3.8 o superior |
| Sistema operativo | Windows o Linux |
| Interfaz gráfica | Tkinter |
| Almacenamiento | Permisos de escritura en el directorio del proyecto |
| Escritorio Linux | Entorno compatible con XDG |

### Dependencias opcionales

**Tkinter**

Necesario únicamente para utilizar la interfaz gráfica.

Ubuntu / Debian:

```bash
sudo apt update
sudo apt install python3-tk
```

**Pillow**

Permite utilizar formatos de imagen adicionales y funciones de procesamiento de imágenes.

```bash
pip install Pillow
```

Sin Pillow, PyLanz conserva su funcionalidad principal y utiliza sus capacidades nativas para generar iconos.

## Instalación

PyLanz no requiere una instalación convencional.

Coloca `pylanz.py` dentro del directorio raíz de tu aplicación:

```text
my_project/
│
├── app.py
├── pylanz.py
│
└── ...
```

Ejecuta el archivo con:

```bash
python pylanz.py
```

## Uso

### 1. Interfaz gráfica (GUI)

Ejecuta PyLanz sin argumentos adicionales:

```bash
python pylanz.py
```

La interfaz gráfica permite:

1. **Nombre de la aplicación:** Define el nombre que se mostrará en el acceso directo.
2. **Aplicación de destino:** Selecciona el script de Python (`.py` o `.pyw`).
3. **Icono personalizado:** Selecciona una imagen o utiliza un icono generado automáticamente.
4. **Vista previa:** Comprueba la apariencia final del lanzador.
5. **Crear lanzador:** Genera el acceso directo nativo.
6. **Eliminar lanzador:** Elimina los accesos directos administrados por PyLanz y limpia los datos asociados.

### 2. Interfaz de línea de comandos (CLI)

La CLI está diseñada para automatizaciones y entornos en los que no se requiere una interfaz gráfica.

| Operación | Comando |
|---|---|
| Crear lanzador | `python pylanz.py --cli --app app.py --name "My App"` |
| Icono personalizado | `python pylanz.py --cli --app app.py --name "My App" --icon logo.png` |
| Intérprete personalizado | `python pylanz.py --cli --app app.py --name "My App" --python /path/to/venv/bin/python` |
| Eliminar lanzador | `python pylanz.py --remove --app app.py --name "My App"` |
| Mostrar versión | `python pylanz.py --version` |

**Nota:** La ruta del intérprete debe apuntar al ejecutable de Python destinado a ejecutar la aplicación.

## Archivos generados

PyLanz organiza sus recursos internos dentro de `PL_data/`, manteniendo limpio el directorio del proyecto.

```text
my_project/
│
├── app.py
├── pylanz.py
│
└── PL_data/
    ├── pylanz.json
    ├── icon.png
    ├── icon.ico
    └── My App.lnk
```

| Archivo | Función |
|---|---|
| `pylanz.json` | Configuración persistente, historial y estado de la aplicación. |
| `icon.png` | Icono normalizado de la aplicación. |
| `icon.ico` | Recurso de icono para Windows. |
| `.lnk` | Copia de respaldo del acceso directo de Windows. |

En Linux, los lanzadores nativos `.desktop` se generan en las ubicaciones correspondientes del escritorio y del menú de aplicaciones.

## Configuración

PyLanz proporciona constantes editables cerca del inicio de su archivo fuente.

| Constante | Descripción |
|---|---|
| `APP_NAMES` | Nombres de los scripts detectados automáticamente. |
| `DEFAULT_APP_NAME` | Nombre predeterminado de la aplicación. |
| `DESKTOP_CATEGORIES` | Categorías del menú de aplicaciones de Linux. |
| Variables del tema | Colores de la interfaz gráfica. |

La identidad visual predeterminada utiliza:

| Color | Código hexadecimal | Función |
|---|---|---|
| Negro | `#0a0a0b` | Fondo principal |
| Gris | `#1a1b1e` | Superficies secundarias |
| Cian oscuro | `#1f8fb0` | Acentos e interacción |
| Gris claro | `#d9dbde` | Texto y contraste |

### Empaquetado opcional como ejecutable

PyLanz puede empaquetarse opcionalmente mediante PyInstaller:

```bash
pip install pyinstaller
pyinstaller --onefile --windowed pylanz.py
```

La aplicación detecta su entorno de ejecución empaquetado mediante `FROZEN`.

## Compatibilidad

| Característica | Windows | Linux |
|---|:---:|:---:|
| Accesos directos nativos | `.lnk` | `.desktop` |
| Integración con el escritorio | Sí | Sí |
| Menú de aplicaciones | Sí | Sí |
| Iconos personalizados | Sí | Sí |
| Entornos virtuales | Sí | Sí |
| Interfaz gráfica | Tkinter | Tkinter |
| Interfaz de línea de comandos | Sí | Sí |

**Integración con Windows**

- Utiliza `WScript.Shell` para crear accesos directos.
- Detecta la ubicación real del Escritorio.
- Admite `pythonw.exe` para aplicaciones gráficas.
- Actualiza la caché de iconos del sistema.

**Integración con Linux**

- Utiliza las convenciones de directorios XDG.
- Genera entradas `.desktop` nativas.
- Aplica permisos de ejecución.
- Admite la integración de confianza de entradas de escritorio cuando está disponible.
- Actualiza los menús de aplicaciones cuando existen las utilidades necesarias.

## Seguridad y confiabilidad

PyLanz sigue un enfoque conservador al interactuar con el sistema de archivos y el sistema operativo.

Sus mecanismos de protección documentados incluyen:

1. **Validación del destino:** Solo acepta archivos `.py` y `.pyw` existentes.
2. **Protección frente a enlaces simbólicos:** Rechaza un directorio `PL_data/` que sea en sí mismo un enlace simbólico.
3. **Escritura atómica de configuración:** Utiliza archivos temporales, `flush()`, `os.fsync()` y `os.replace()` para reducir el riesgo de corrupción de la configuración.
4. **Verificación de propiedad en Linux:** Utiliza el identificador `X-PyLanz-ID` para distinguir sus propios lanzadores de otras entradas de escritorio.
5. **Almacenamiento aislado:** Mantiene los recursos internos dentro de su directorio de datos dedicado.
6. **Operación no destructiva:** No modifica intencionalmente el código fuente de la aplicación original.

## Arquitectura

PyLanz sigue una arquitectura interna modular, manteniendo una distribución de un solo archivo.

| Módulo | Responsabilidad |
|---|---|
| Configuración | `Config`, `load_settings`, `save_settings`: configuración persistente, rutas e identificadores. |
| Motor de iconos | `make_icons`: procesamiento de imágenes y generación nativa de PNG/ICO. |
| Backend de Windows | `create_windows`, `remove_windows`: accesos directos nativos de Windows. |
| Backend de Linux | `create_linux`, `remove_linux`: integración con el escritorio XDG. |
| GUI | `LanzadorGUI`: interfaz Tkinter e interacciones del usuario. |
| CLI | Procesamiento de argumentos y ejecución de comandos. |

La interfaz gráfica delega las operaciones en segundo plano a hilos de trabajo y utiliza `queue.Queue` y `root.after` para la comunicación con el hilo principal de Tkinter.

## Limitaciones

PyLanz está diseñado específicamente para administrar accesos directos nativos de aplicaciones.

No realiza las siguientes operaciones:

- Compilar código fuente Python en archivos binarios `.exe`.
- Empaquetar dependencias de terceros.
- Instalar paquetes de Python automáticamente.
- Modificar accesos directos del sistema que no administra.
- Admitir macOS.
- Actualizar automáticamente las rutas de los accesos directos después de mover el directorio de un proyecto.
- Reemplazar herramientas de administración de entornos virtuales o dependencias.

## Buenas prácticas

- **Utiliza entornos virtuales:** Especifica el intérprete correspondiente mediante `--python` cuando tu aplicación requiera paquetes externos.
- **Mantén estables las rutas del proyecto:** Si mueves tu aplicación, vuelve a crear su lanzador.
- **Utiliza `.pyw` cuando corresponda:** En Windows, esta extensión es útil para aplicaciones gráficas que deben ejecutarse sin mostrar una consola.
- **Mantén copias de seguridad:** Conserva el código fuente de tu aplicación y los archivos de configuración importantes.
- **Comprueba los permisos:** Asegúrate de que PyLanz tenga los permisos necesarios para crear o actualizar accesos directos.
---

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:1f8fb0,45:164f61,100:0a0a0b&height=90&section=footer" width="100%" alt="Pie de página de PyLanz"/>

**PyLanz - Zavomeda**

</div>
