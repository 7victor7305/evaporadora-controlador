"""
Dónde guarda el programa sus archivos (datos y configuración).

- Ejecutando desde el código (python evaporadora_app.py): en la carpeta app/.
- Como .exe instalado (el instalador deja junto al .exe un archivo «instalado.txt»),
  o si no se puede escribir junto al .exe: en Documentos\\Evaporadora.
- Como .exe portable (el .zip descomprimido en el escritorio o en un pendrive):
  junto al .exe.
"""
import sys
from functools import lru_cache
from pathlib import Path

VERSION_APP = "1.0.0"


def carpeta_app() -> Path:
    """Carpeta del programa (la del .exe cuando está empaquetado)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _se_puede_escribir(carpeta: Path) -> bool:
    try:
        carpeta.mkdir(parents=True, exist_ok=True)
        prueba = carpeta / ".prueba_escritura"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
        return True
    except OSError:
        return False


@lru_cache(maxsize=1)
def carpeta_usuario() -> Path:
    """Carpeta donde se pueden guardar datos y configuración."""
    instalado = (carpeta_app() / "instalado.txt").exists()
    if not instalado and _se_puede_escribir(carpeta_app()):
        return carpeta_app()
    carpeta = Path.home() / "Documents" / "Evaporadora"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def carpeta_datos_por_defecto() -> Path:
    return carpeta_usuario() / "datos"


def archivo_config_shutter() -> Path:
    return carpeta_usuario() / "config_shutter.json"
