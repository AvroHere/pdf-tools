<div align="center">

# PDF Toolkit Pro

**Local PDF editor and converter with a browser workspace and terminal CLI.**

[![Release](https://img.shields.io/github/v/release/AvroHere/pdf-tools?label=Release&color=10b981)](https://github.com/AvroHere/pdf-tools/releases/latest)
[![Build Windows EXE](https://github.com/AvroHere/pdf-tools/actions/workflows/release.yml/badge.svg)](https://github.com/AvroHere/pdf-tools/actions/workflows/release.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3b82f6)](https://www.python.org/downloads/)
[![PyMuPDF](https://img.shields.io/badge/Engine-PyMuPDF-06b6d4)](https://pymupdf.readthedocs.io/)

[Download Windows EXE](https://github.com/AvroHere/pdf-tools/releases/latest) · [Run from Source](#run-from-source) · [Feature Overview](#features)

</div>

---

PDF Toolkit Pro runs locally on your machine using PyMuPDF (`fitz`). Running `main.py` starts a local HTTP server at `http://127.0.0.1:5000` and opens the visual workspace in your browser, while `main tool.py --cli` provides a menu-driven terminal workflow.

Files stay on your computer—nothing is uploaded to an external server.

---

## Quick Start

### Option 1: Windows Executable (No Python Required)

1. Download **`PDFToolkitPro.exe`** from the [Latest Release](https://github.com/AvroHere/pdf-tools/releases/latest).
2. Double-click the executable to launch the web dashboard in your default browser.

### Option 2: Run from Source

```bash
git clone https://github.com/AvroHere/pdf-tools.git
cd pdf-tools
pip install -r requirements.txt
python main.py
```

For the terminal menu mode with native Windows file dialogs:

```bash
python "main tool.py" --cli
```

---

## Features

| Tool | Capabilities | Output Format |
| :--- | :--- | :--- |
| **Page Studio** | Live page thumbnails, click-to-select, `All` / `None` / `Odd` / `Even` / `Invert` selection, drag-handle reordering, per-page 90° rotation, zoom lightbox, blank page insertion | Selected pages as **PDF** or **JPG/PNG ZIP** |
| **Side-by-Side Merge** | Load two PDFs in split panes, toggle pages from each document, and combine selections | **PDF** or **JPG/PNG ZIP** |
| **Multi-PDF Merge** | Queue multiple full PDF files and merge them in exact sequence | **PDF** |
| **Image Studio** | Convert JPG, PNG, WEBP, BMP, TIFF, or GIF images into a PDF; render PDF pages at `150` or `300` DPI | **PDF** or **JPG/PNG ZIP** |
| **Compressor** | Low (lossless), Medium (object deduplication), and High (image/font stream deflation) modes with before/after size comparison | **PDF** |
| **Security** | Encrypt PDFs with AES-256 passwords or remove passwords from locked documents | **PDF** |
| **Watermark & Numbers** | Stamp custom text watermarks (opacity `0.05–0.8`, `0°`/`45°`/`90°` angle) and formatted page numbers (`Page {n} of {total}`) | **PDF** |
| **Utilities** | Convert documents to grayscale, split all pages or custom ranges (`1-3, 4-6`), extract plain text, or extract embedded images | **PDF**, **TXT**, or **ZIP** |

---

## Output & File Handling

- **Date-Organized Storage:** Exports are saved automatically inside `Documents/PDFToolkitPro/<DD-MM-YYYY>/` (for example, `Documents/PDFToolkitPro/02-12-2026/`).
- **Direct Browser Downloads:** Every finished export triggers an automatic browser download, and the header shortcut opens today's output folder in Windows File Explorer.
- **Clean ZIP Packaging:** Multi-file operations (page image exports, PDF splits, and embedded image extractions) are packed into a single `.zip` archive with temporary files removed automatically.
- **Non-Destructive Writes:** Source files are opened read-only and never modified. Outputs use timestamped collision-safe names (`{operation}_{HH}_{MM}_{N}.{ext}`) written atomically via temporary files.

---

## Project Structure

```text
pdf-tools/
├── .github/workflows/
│   └── release.yml          # GitHub Actions CI & Windows EXE release builder
├── main.py                  # Launches the Web GUI server and opens browser
├── main tool.py             # Dual launcher (Web GUI by default, or '--cli' for terminal)
├── requirements.txt         # Runtime & test dependencies (pymupdf, rich, pytest)
├── src/
│   ├── web_server.py        # Multi-threaded stdlib HTTP server and REST API
│   ├── static/index.html    # Single-page browser interface
│   ├── app.py               # Interactive terminal CLI workflows
│   ├── config.py            # Documents/PDFToolkitPro, PyInstaller, and daily folder paths
│   ├── pdf_operations.py    # PyMuPDF document, image, ZIP, and encryption operations
│   ├── page_selection.py    # 1-based page range parser and formatter
│   ├── output_naming.py     # Collision-safe naming and atomic file saver
│   ├── file_dialogs.py      # Tkinter native file picker dialogs (CLI mode)
│   ├── terminal_ui.py       # Rich console tables, panels, and prompts
│   └── logger.py            # File logger (logs/pdf_toolkit.log)
└── tests/
    └── test_pdf_toolkit.py  # Automated pytest suite
```

---

## Automated Tests

Run the test suite with:

```bash
python -m pytest tests/ -v
```

The test suite (`31` tests) validates merging, selective page extraction, rotation, compression, splitting, AES-256 encryption/decryption, watermarking, grayscale conversion, date-organized folders, ZIP exports, and atomic failure cleanup against synthetic PDFs and images.
