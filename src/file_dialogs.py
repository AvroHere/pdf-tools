"""Native Windows File Explorer integration for PDF Toolkit Pro."""

import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
from typing import List, Optional

from logger import log_exception, log_info

SUPPORTED_IMAGE_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tiff",
    ".tif",
    ".gif",
}


def _get_tk_root() -> tk.Tk:
    """Creates a hidden, topmost Tkinter root window."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    root.focus_force()
    return root


def select_single_pdf(
    title: str = "Select a PDF File",
    initial_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Opens native Windows File Explorer to choose a single PDF file."""
    root = None
    try:
        root = _get_tk_root()
        init_dir_str = str(initial_dir) if initial_dir else os.getcwd()
        path_str = filedialog.askopenfilename(
            parent=root,
            title=title,
            initialdir=init_dir_str,
            filetypes=[("PDF Documents", "*.pdf"), ("All Files", "*.*")],
        )
        if path_str:
            chosen = Path(path_str).resolve()
            if chosen.is_file() and chosen.suffix.lower() == ".pdf":
                log_info(f"Selected single PDF: {chosen}")
                return chosen
        return None
    except Exception as exc:
        log_exception("Failed to open single PDF dialog", exc)
        return None
    finally:
        if root:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass


def select_multiple_pdfs(
    title: str = "Select PDF Files",
    initial_dir: Optional[Path] = None,
) -> List[Path]:
    """Opens native Windows File Explorer to select multiple PDF files."""
    root = None
    try:
        root = _get_tk_root()
        init_dir_str = str(initial_dir) if initial_dir else os.getcwd()
        selected_files = filedialog.askopenfilenames(
            parent=root,
            title=title,
            initialdir=init_dir_str,
            filetypes=[("PDF Documents", "*.pdf"), ("All Files", "*.*")],
        )
        if not selected_files:
            return []

        results: List[Path] = []
        for f in selected_files:
            p = Path(f).resolve()
            if p.is_file() and p.suffix.lower() == ".pdf":
                results.append(p)

        log_info(f"Selected {len(results)} PDFs via multi-file dialog")
        return results
    except Exception as exc:
        log_exception("Failed to open multiple PDF dialog", exc)
        return []
    finally:
        if root:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass


def list_pdfs_in_directory(directory: Path = Path(".")) -> List[Path]:
    """Finds all valid .pdf files in the specified directory."""
    try:
        d = Path(directory).resolve()
        if not d.exists() or not d.is_dir():
            return []
        return sorted(
            [f for f in d.iterdir() if f.is_file() and f.suffix.lower() == ".pdf"],
            key=lambda p: p.name.lower(),
        )
    except Exception as exc:
        log_exception(f"Failed to scan PDFs in {directory}", exc)
        return []


def select_multiple_images(
    title: str = "Select Image Files",
    initial_dir: Optional[Path] = None,
) -> List[Path]:
    """Opens native Windows File Explorer to select multiple image files."""
    root = None
    try:
        root = _get_tk_root()
        init_dir_str = str(initial_dir) if initial_dir else os.getcwd()
        selected_files = filedialog.askopenfilenames(
            parent=root,
            title=title,
            initialdir=init_dir_str,
            filetypes=[
                (
                    "Image Files (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.tiff;*.gif)",
                    "*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.tiff;*.tif;*.gif",
                ),
                ("JPEG Images (*.jpg;*.jpeg)", "*.jpg;*.jpeg"),
                ("PNG Images (*.png)", "*.png"),
                ("Bitmap Images (*.bmp)", "*.bmp"),
                ("All Files (*.*)", "*.*"),
            ],
        )
        if not selected_files:
            return []

        results: List[Path] = []
        for f in selected_files:
            p = Path(f).resolve()
            if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTS:
                results.append(p)

        log_info(f"Selected {len(results)} images via multi-file dialog")
        return results
    except Exception as exc:
        log_exception("Failed to open multiple image dialog", exc)
        return []
    finally:
        if root:
            try:
                root.update()
                root.destroy()
            except Exception:
                pass


def list_images_in_directory(directory: Path = Path(".")) -> List[Path]:
    """Finds all supported image files in the specified directory."""
    try:
        d = Path(directory).resolve()
        if not d.exists() or not d.is_dir():
            return []
        return sorted(
            [
                f
                for f in d.iterdir()
                if f.is_file() and f.suffix.lower() in SUPPORTED_IMAGE_EXTS
            ],
            key=lambda p: p.name.lower(),
        )
    except Exception as exc:
        log_exception(f"Failed to scan images in {directory}", exc)
        return []

