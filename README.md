# PDF Toolkit Pro — Modern Visual Web GUI & CLI PDF Suite

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyMuPDF](https://img.shields.io/badge/PyMuPDF-1.24+-green.svg)](https://pymupdf.readthedocs.io/)
[![Rich](https://img.shields.io/badge/Rich-13.0+-magenta.svg)](https://rich.readthedocs.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**PDF Toolkit Pro** is an all-in-one, high-performance visual PDF management suite. When you run `python main.py`, it automatically launches a sleek, dark-themed Single-Page Application (SPA) in your default web browser with live page thumbnails, drag-and-drop reordering, split-screen dual-pane merging, compression slider, password encryption/decryption, watermarking, and much more.

A terminal CLI mode is also included via `python "main tool.py" --cli`.

---

## 🌟 Highlights & Features

### 1. 📑 Interactive Page Studio (Organizer)
- **Live Thumbnail Grid:** Displays real-time visual previews for every single page.
- **Mouse Selection:** Click any card to select or deselect.
- **Batch Selection Buttons:** Select All, Deselect All, Invert, Odd Pages, Even Pages.
- **Drag-and-Drop Reordering:** Drag thumbnails with your mouse to rearrange page order instantly.
- **Per-Page Quick Action Tools:**
  - `↻ Rotate 90° Clockwise`: Rotate individual pages visually.
  - `🗑️ Delete Page`: Exclude specific pages from the final export.
  - `🔍 Full-Resolution Zoom`: Double-click or click zoom to view pages in high resolution.
- **Blank Page Inserter:** Add an empty page at any position.
- **Flexible Export (PDF or Images ZIP):** Export only your selected pages directly as a combined `.pdf` or rendered `.jpg`/`.png` images packaged in a `.zip` archive.

### 2. ⚖️ Side-by-Side Dual-Pane Merge (Split Screen)
- Compare two PDFs side-by-side in separate panes (Left vs Right).
- Check the exact pages you want from Document 1 and Document 2.
- Click **Export Selected Pages from Both** to export as a combined `.pdf` or `.zip` of images.

### 3. 🔗 Multi-PDF Merge
- Drag & drop multiple PDF files to combine them in exact sequence into one document.

### 4. 🖼️ Image Studio
- **Images to PDF:** Convert multiple JPG, PNG, WEBP, or BMP images into a clean PDF.
- **PDF to Images (ZIP):** Export all pages into crisp JPG or PNG images (150 DPI or 300 DPI) delivered as a clean `.zip` download.

### 5. ⚡ Visual PDF Compressor
- Interactive intensity selector (Low, Medium, High).
- Optimizes streams, deflates images, and cleans garbage objects to save file size.
- Shows live size reduction comparison (e.g. `12 MB ➔ 2.4 MB (80% Saved)`).

### 6. 🔒 Security & Privacy (Lock / Unlock)
- **Password Protect (Encrypt):** Secure confidential documents with AES-256 bit encryption.
- **Remove Password (Decrypt):** Decrypt and save a clean, password-free PDF.

### 7. 💧 Watermark & Page Numbers
- **Text Watermark:** Custom text, opacity slider (0.05 to 0.8), font size, and diagonal (45°) or horizontal rotation.
- **Page Numbers:** Dynamic formats (`Page {n} of {total}`), customizable position (Bottom-Center, Bottom-Right, Top-Right, etc.).

### 8. 🛠️ Utilities
- **Grayscale Converter:** Transform colored PDFs into Black & White to save printer ink and reduce file size.
- **Split PDF:** Split every page into separate files or by custom page ranges (e.g. `1-3, 4-6`).
- **Text Extractor:** Extract all text content to `.txt` with one click.
- **Embedded Image Extractor:** Extract original embedded photos from PDF documents.

### 9. 🛡️ Data Safety & Output Handling
- **Zero Source Modification:** Original source files are opened read-only and **NEVER** modified.
- **Date-Organized Output Folders:** Outputs are automatically organized inside `Documents/PDFToolkitPro/DD-MM-YYYY/` (e.g., `Documents/PDFToolkitPro/02-12-2026/`).
- **Clean ZIP Exports:** Image exports, PDF splits, and embedded image extractions are packed into `.zip` archives for direct download with temporary files cleaned automatically.
- **Collision-Safe Naming:** Every export uses timestamped sequence naming (`{op}_{HH}_{MM}_{N}.{ext}`).
- **Direct Download & Explorer Integration:** Download directly in the browser or open today's output folder in Windows File Explorer.

---

## 📁 Project Architecture

```text
pdf_tools/
│
├── main.py                  # Primary runner: Launches the Visual Web GUI in browser
├── main tool.py             # Dual runner: Web GUI or Terminal CLI ('--cli')
├── requirements.txt         # Core dependencies (pymupdf, rich, pytest)
├── README.md                # Comprehensive documentation
│
├── output/                  # Legacy placeholder (outputs save to Documents/PDFToolkitPro/<DD-MM-YYYY>/)
├── logs/                    # Diagnostic logs (logs/pdf_toolkit.log)
│
├── src/                     # All application modules & engines
│   ├── web_server.py        # Lightweight multi-threaded HTTP server & REST API
│   ├── static/
│   │   └── index.html       # Single-Page Application (SPA) Web Dashboard
│   ├── app.py               # Terminal CLI menu application
│   ├── config.py            # Central paths (ROOT_DIR, OUTPUT_DIR, LOG_DIR)
│   ├── pdf_operations.py    # Core PyMuPDF logic & operations engine
│   ├── page_selection.py    # 1-based page range parser and validator
│   ├── output_naming.py     # Atomic output saver & collision-safe naming
│   ├── file_dialogs.py      # Native Windows Explorer dialogs
│   ├── terminal_ui.py       # Rich terminal UI components
│   └── logger.py            # Diagnostic logging
│
└── tests/
    └── test_pdf_toolkit.py  # Automated test suite (30 comprehensive unit tests)
```

---

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Launch Visual Web GUI

Run:
```bash
python main.py
```
*Your browser will automatically open to `http://127.0.0.1:5000` with the complete visual interface ready.*

### 3. Launch Terminal CLI (Optional)

If you prefer terminal-only mode:
```bash
python "main tool.py" --cli
```

---

## 🧪 Automated Testing

To run the full automated test suite:

```bash
python -m pytest tests/ -v
```

All 30 tests run against synthetic multi-page PDFs and images with embedded markers to verify exact page ordering, rotation, compression, encryption, watermarking, date-based folders, ZIP exports, and failure recovery.
