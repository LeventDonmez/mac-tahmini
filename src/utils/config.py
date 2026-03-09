"""
Maç Tahmini - Yapılandırma
"""

import os
import sys
import json
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _resolve_root() -> Path:
    """Proje kök dizini."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent.parent


def _resolve_data_dir() -> Path:
    """
    Kalıcı uygulama verisi dizini.
    EXE: %APPDATA%\\MacTahmini\\
    Dev: proje_kökü/data/
    """
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA", "")
        base = Path(appdata) / "MacTahmini" if appdata else Path(sys.executable).parent / "data"
    else:
        base = Path(__file__).parent.parent.parent / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base


_DATA_DIR = _resolve_data_dir()


class Config:
    """Merkezi yapılandırma."""

    PROJECT_ROOT = _resolve_root()
    DATA_DIR = _DATA_DIR
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    SETTINGS_FILE          = _DATA_DIR / "app_settings.json"
    SAVED_PREDICTIONS_FILE = _DATA_DIR / "saved_predictions.json"
    DC_CACHE_FILE          = _DATA_DIR / "dc_model_cache.json"

    @classmethod
    def ensure_directories(cls):
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load_settings(cls) -> dict:
        try:
            if cls.SETTINGS_FILE.exists():
                return json.loads(cls.SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    @classmethod
    def save_settings(cls, settings: dict):
        try:
            cls.ensure_directories()
            cls.SETTINGS_FILE.write_text(
                json.dumps(settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            import traceback
            traceback.print_exc()

    @classmethod
    def load_saved_predictions(cls) -> list:
        try:
            if cls.SAVED_PREDICTIONS_FILE.exists():
                return json.loads(
                    cls.SAVED_PREDICTIONS_FILE.read_text(encoding="utf-8")
                )
        except Exception:
            pass
        return []

    @classmethod
    def save_predictions(cls, predictions: list):
        try:
            cls.ensure_directories()
            cls.SAVED_PREDICTIONS_FILE.write_text(
                json.dumps(predictions, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            import traceback
            traceback.print_exc()
