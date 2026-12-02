# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller para generar Evaporadora.exe.
# No se ejecuta directamente: usar  empaquetado\generar_exe.ps1  (ver LEEME.md).
#
# Modo "carpeta" (onedir): sale dist\Evaporadora\ con Evaporadora.exe y una
# subcarpeta _internal con Python y Qt. Arranca más rápido que un .exe único y
# los antivirus lo confunden menos con un virus.
from pathlib import Path

RAIZ = Path(SPECPATH).parent          # carpeta del proyecto
APP = RAIZ / "app"

a = Analysis(
    [str(APP / "evaporadora_app.py")],
    pathex=[str(APP)],
    datas=[(str(APP / "recursos"), "recursos")],
    hiddenimports=[],
    excludes=[
        # Cosas que no usamos y que PyInstaller metería si las encuentra
        "tkinter", "matplotlib", "scipy", "pandas", "IPython", "PyQt5", "PyQt6",
        "pyqtgraph.opengl", "OpenGL",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Evaporadora",
    icon=str(APP / "recursos" / "icono.ico"),
    console=False,                    # sin ventana negra de consola
    upx=False,                        # sin comprimir: menos falsos positivos de antivirus
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="Evaporadora",
    upx=False,
)
