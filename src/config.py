"""Application configuration and directory paths for PDF Toolkit Pro."""

from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
from typing import Optional


def get_documents_dir() -> Path:
    """Resolves the user's Documents directory cleanly across Windows/macOS/Linux."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            hr = ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
            if hr == 0 and buf.value:
                p = Path(buf.value)
                if p.exists():
                    return p
        except Exception:
            pass
    return Path.home() / "Documents"


# Handle both normal Python execution and frozen PyInstaller .exe
if getattr(sys, "frozen", False):
    ROOT_DIR = Path(sys.executable).resolve().parent
    STATIC_DIR = Path(getattr(sys, "_MEIPASS", ROOT_DIR)) / "static"
    _APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "PDFToolkitPro"
    LOG_DIR = _APP_DATA_DIR / "logs"
    CACHE_DIR = _APP_DATA_DIR / "cache"
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent
    STATIC_DIR = Path(__file__).resolve().parent / "static"
    LOG_DIR = ROOT_DIR / "logs"
    CACHE_DIR = ROOT_DIR / ".web_cache"

# Output directory: always in Documents/PDFToolkitPro
OUTPUT_DIR = get_documents_dir() / "PDFToolkitPro"
for _d in (OUTPUT_DIR, LOG_DIR, CACHE_DIR):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


def get_daily_output_dir(
    target_date: Optional[datetime] = None,
    base_dir: Optional[Path] = None,
) -> Path:
    """Returns the date-based output directory (e.g., Documents/PDFToolkitPro/02-12-2026).

    Uses DD-MM-YYYY format since '/' is not valid in Windows folder names.
    """
    dt = target_date or datetime.now()
    root_out = Path(base_dir).resolve() if base_dir else OUTPUT_DIR
    daily_dir = root_out / dt.strftime("%d-%m-%Y")
    daily_dir.mkdir(parents=True, exist_ok=True)
    return daily_dir
