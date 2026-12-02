"""Centralized logging for PDF Toolkit Pro.

Ensures exceptions and diagnostic details are recorded in logs/pdf_toolkit.log
without cluttering the user-facing terminal interface.
"""

import logging
from pathlib import Path
import traceback

from config import LOG_DIR

LOG_FILE = LOG_DIR / "pdf_toolkit.log"


def setup_logger() -> logging.Logger:
    """Configures and returns the application logger."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("pdf_toolkit")
    logger.setLevel(logging.DEBUG)

    if not logger.handlers:
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


logger = setup_logger()


def log_exception(context: str, exc: Exception) -> None:
    """Logs an exception with its full traceback and context string."""
    tb = traceback.format_exc()
    logger.error(f"{context}: {str(exc)}\n{tb}")


def log_info(message: str) -> None:
    """Logs an informational message to the log file."""
    logger.info(message)


def log_warning(message: str) -> None:
    """Logs a warning message to the log file."""
    logger.warning(message)
