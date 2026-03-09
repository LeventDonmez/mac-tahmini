"""
Maç Tahmini - Futbol maç sonucu tahmin uygulaması
Çalıştırma: python app.py
"""

import sys
import os
from pathlib import Path

# EXE (frozen) ortamında stdout/stderr None olabilir
if getattr(sys, 'frozen', False):
    _log_path = Path(sys.executable).parent / "mac_tahmini.log"
    _log_file = open(_log_path, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log_file
    if sys.stderr is None:
        sys.stderr = _log_file

sys.path.insert(0, str(Path(__file__).parent))

from src.desktop_ui import launch

if __name__ == "__main__":
    launch()
