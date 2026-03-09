"""
Logger Configuration for Persistent AI
Renkli ve okunabilir log sistemi
"""

import logging
import sys
from pathlib import Path

try:
    import colorlog
    HAS_COLORLOG = True
except ImportError:
    HAS_COLORLOG = False


def setup_logger(name: str = "persistent-ai", level: str = "INFO") -> logging.Logger:
    """
    Proje için logger oluşturur.
    
    Args:
        name: Logger ismi
        level: Log seviyesi (DEBUG, INFO, WARNING, ERROR)
    
    Returns:
        Yapılandırılmış logger
    """
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper()))
    
    if logger.handlers:
        return logger
    
    if HAS_COLORLOG:
        handler = colorlog.StreamHandler(sys.stdout)
        handler.setFormatter(colorlog.ColoredFormatter(
            '%(log_color)s%(levelname)-8s%(reset)s %(blue)s[%(name)s]%(reset)s %(message)s',
            log_colors={
                'DEBUG': 'cyan',
                'INFO': 'green',
                'WARNING': 'yellow',
                'ERROR': 'red',
                'CRITICAL': 'red,bg_white',
            }
        ))
    else:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(
            '%(levelname)-8s [%(name)s] %(message)s'
        ))
    
    logger.addHandler(handler)
    
    return logger


def get_logger(name: str = "persistent-ai") -> logging.Logger:
    """
    Mevcut logger'ı döndürür veya yenisini oluşturur.
    """
    return logging.getLogger(name)
