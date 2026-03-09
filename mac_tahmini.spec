# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec – Maç Tahmini (Futbol maç sonucu tahmin)
# Kullanım: pyinstaller mac_tahmini.spec

import sys
from pathlib import Path
import customtkinter
import pandas
import numpy
import scipy
try:
    import tkinterdnd2
    HAS_DND = True
except ImportError:
    HAS_DND = False

block_cipher = None

CTK_DIR    = str(Path(customtkinter.__file__).parent)
PANDAS_DIR = str(Path(pandas.__file__).parent)
NUMPY_DIR  = str(Path(numpy.__file__).parent)
SCIPY_DIR  = str(Path(scipy.__file__).parent)

datas = [
    (CTK_DIR,    'customtkinter'),
    (PANDAS_DIR, 'pandas'),
    (NUMPY_DIR,  'numpy'),
    (SCIPY_DIR,  'scipy'),
    ('src', 'src'),
]

if HAS_DND:
    import tkinterdnd2 as dnd
    datas.append((str(Path(dnd.__file__).parent), 'tkinterdnd2'))

if Path('.env').exists():
    datas.append(('.env', '.'))

hiddenimports = [
    'customtkinter',
    'tkinterdnd2',
    'PIL', 'PIL.Image', 'PIL.ImageTk',
    'pandas', 'pandas.core', 'pandas.core.arrays', 'pandas.core.indexing',
    'pandas.io', 'pandas.io.parsers', 'pandas.io.parsers.readers',
    'numpy', 'numpy.core', 'numpy.core._multiarray_umath',
    'src', 'src.desktop_ui',
    'src.utils', 'src.utils.logger', 'src.utils.config',
    'src.football', 'src.football.csv_loader', 'src.football.stats_calculator',
    'src.football.predictor', 'src.football.match_fetcher',
    'src.football.csv_loader2', 'src.football.dc_model',
    'scipy', 'scipy.optimize', 'scipy.optimize._minimize', 'scipy.optimize._slsqp_py',
    'scipy.stats', 'scipy.stats._continuous_distns', 'scipy.stats._distn_infrastructure',
    'scipy.special', 'scipy.special._ufuncs',
    'scipy.linalg', 'scipy.sparse',
    'chardet', 'colorlog', 'dotenv', 'httpx',
    'requests', 'urllib3', 'certifi',
]

a = Analysis(
    ['app.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'gradio', 'gradio_client', 'uvicorn', 'fastapi', 'starlette',
        'matplotlib', 'sklearn', 'tensorflow', 'torch',
        'IPython', 'jupyter', 'notebook', 'pytest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MacTahmini',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MacTahmini',
)
