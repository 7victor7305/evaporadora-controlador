"""
Datos de una sesión de evaporación y su archivo .dat.

Aquí no hay nada de interfaz gráfica: solo los datos y cómo se guardan y se
leen. Así se puede reutilizar (o probar) desde cualquier script.

Formato del .dat (texto UTF-8, columnas separadas por tabuladores):

    # Evaporadora de moléculas orgánicas - Grupo de Nanofísica (UA)
    # sesion: C60_2A_3min
    # inicio: 2026-12-02 18:30:05
    # ...
    # columnas: t_s  T_termopar_C  T_placa_C  shutter_abierto  shutter  hora
    0.0     22.12   21.50   0   CERRADO   18:30:05
    1.0     22.15   21.50   0   CERRADO   18:30:06
    # NOTA  t_s=120.0  hora=18:32:05  I_A=1.25  P_hPa=4.6e-5  comentario=...

- Las líneas que empiezan por "#" son comentarios: Origin, gnuplot y numpy las
  ignoran. En Python:  numpy.loadtxt("archivo.dat", usecols=(0, 1, 2, 3))
- shutter_abierto vale 1 si el shutter estaba ABIERTO y 0 en cualquier otro caso.
- Si no había lectura de temperatura en ese momento se escribe "nan".
"""
import datetime as dt
import math
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Punto:
    t: float                # s desde el inicio de la sesión (sin contar las pausas)
    termopar: float         # °C (nan si no había lectura)
    placa: float            # °C
    shutter: str            # estado del shutter (ABIERTO, CERRADO, ...)
    hora: str               # hora del reloj, HH:MM:SS

    @property
    def abierto(self) -> bool:
        return self.shutter == "ABIERTO"


@dataclass
class Nota:
    t: float
    hora: str
    intensidad: str = ""    # A (texto tal cual lo escribe el usuario)
    presion: str = ""       # hPa
    comentario: str = ""


@dataclass
class Sesion:
    puntos: list = field(default_factory=list)
    notas: list = field(default_factory=list)
    inicio: dt.datetime | None = None

    def vaciar(self):
        self.puntos.clear()
        self.notas.clear()
        self.inicio = None


# ----------------------------------------------------------------------
# Escritura
# ----------------------------------------------------------------------
def _limpio(texto: str) -> str:
    """Quita tabuladores y saltos de línea (romperían el formato)."""
    return " ".join(str(texto).split())


def _num(valor: float) -> str:
    return "nan" if valor is None or math.isnan(valor) else f"{valor:.2f}"


def texto_dat(sesion: Sesion, nombre: str, ajustes: dict) -> str:
    """Devuelve el contenido del .dat de la sesión."""
    lineas = [
        "# Evaporadora de moléculas orgánicas - Grupo de Nanofísica (UA)",
        f"# sesion: {_limpio(nombre)}",
        f"# inicio: {sesion.inicio:%Y-%m-%d %H:%M:%S}" if sesion.inicio else "# inicio: -",
        f"# guardado: {dt.datetime.now():%Y-%m-%d %H:%M:%S}",
    ]
    for clave, valor in ajustes.items():
        lineas.append(f"# {clave}: {valor}")
    lineas += [
        "# Las notas manuales van en líneas que empiezan por '# NOTA'.",
        "# Para cargar en Python: numpy.loadtxt(archivo, usecols=(0, 1, 2, 3))",
        "# columnas: t_s\tT_termopar_C\tT_placa_C\tshutter_abierto\tshutter\thora",
    ]

    # Puntos y notas, ordenados por tiempo (cada nota antes del primer punto posterior)
    notas = sorted(sesion.notas, key=lambda n: n.t)
    i_nota = 0
    for p in sesion.puntos:
        while i_nota < len(notas) and notas[i_nota].t <= p.t:
            lineas.append(_linea_nota(notas[i_nota]))
            i_nota += 1
        lineas.append(f"{p.t:.2f}\t{_num(p.termopar)}\t{_num(p.placa)}\t"
                      f"{1 if p.abierto else 0}\t{p.shutter}\t{p.hora}")
    for n in notas[i_nota:]:
        lineas.append(_linea_nota(n))
    return "\n".join(lineas) + "\n"


def _linea_nota(n: Nota) -> str:
    return (f"# NOTA\tt_s={n.t:.2f}\thora={n.hora}\tI_A={_limpio(n.intensidad)}\t"
            f"P_hPa={_limpio(n.presion)}\tcomentario={_limpio(n.comentario)}")


def guardar_dat(ruta: Path, sesion: Sesion, nombre: str, ajustes: dict):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    # Se escribe primero en un temporal y luego se renombra: si algo falla a
    # mitad, el archivo anterior no queda a medias.
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(texto_dat(sesion, nombre, ajustes), encoding="utf-8")
    temporal.replace(ruta)


def nombre_de_archivo(nombre: str) -> str:
    """Convierte lo que escribe el usuario en un nombre de archivo válido."""
    nombre = re.sub(r'[\\/:*?"<>|\t\r\n]+', "_", nombre.strip())
    nombre = nombre.strip(". ")[:100]
    if nombre.lower().endswith(".dat"):
        nombre = nombre[:-4]
    return nombre or "sesion"


# ----------------------------------------------------------------------
# Lectura (para el graficador)
# ----------------------------------------------------------------------
def leer_dat(ruta: Path):
    """Lee un .dat. Devuelve (metadatos: dict, puntos: list[Punto], notas: list[Nota])."""
    meta, puntos, notas = {}, [], []
    for linea in Path(ruta).read_text(encoding="utf-8", errors="replace").splitlines():
        if not linea.strip():
            continue
        if linea.startswith("# NOTA"):
            campos = dict(c.split("=", 1) for c in linea.split("\t")[1:] if "=" in c)
            try:
                notas.append(Nota(float(campos.get("t_s", "nan")), campos.get("hora", ""),
                                  campos.get("I_A", ""), campos.get("P_hPa", ""),
                                  campos.get("comentario", "")))
            except ValueError:
                pass
        elif linea.startswith("#"):
            if ":" in linea:
                clave, valor = linea[1:].split(":", 1)
                meta[clave.strip()] = valor.strip()
        else:
            c = linea.split("\t")
            try:
                shutter = c[4] if len(c) > 4 else ("ABIERTO" if c[3].strip() == "1" else "CERRADO")
                puntos.append(Punto(float(c[0]), float(c[1]), float(c[2]), shutter,
                                    c[5] if len(c) > 5 else ""))
            except (ValueError, IndexError):
                pass  # línea que no se entiende: se ignora
    return meta, puntos, notas
