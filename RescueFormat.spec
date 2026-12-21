# -*- mode: python ; coding: utf-8 -*-
"""Configuração do PyInstaller para gerar o executável único RescueFormat.exe.

Uso:
    powershell -ExecutionPolicy Bypass -File build_exe.ps1
"""
import os

ROOT = os.path.abspath(SPECPATH)
FRONTEND_DIST = os.path.join(ROOT, "frontend", "dist")

if not os.path.isfile(os.path.join(FRONTEND_DIST, "index.html")):
    raise SystemExit("frontend/dist não encontrado. Rode 'npm run build' na pasta frontend antes.")

datas = [
    (os.path.join(ROOT, "backend", "scripts"), os.path.join("backend", "scripts")),
    (os.path.join(ROOT, "backend", "cleanup_scripts"), os.path.join("backend", "cleanup_scripts")),
    (FRONTEND_DIST, os.path.join("frontend", "dist")),
]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
]

a = Analysis(
    [os.path.join(ROOT, "backend", "launcher.py")],
    pathex=[os.path.join(ROOT, "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "httpx", "tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="RescueFormat",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
