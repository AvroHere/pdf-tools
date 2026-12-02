"""PDF Toolkit Pro - Main Web GUI Runner.

Run this script to launch the modern Visual Web GUI:
    python main.py

Opens directly in your default web browser (Chrome, Edge, Firefox).
"""

from pathlib import Path
import sys

# Ensure src/ package is in Python search path when running from source
if not getattr(sys, "frozen", False):
    SRC_DIR = Path(__file__).resolve().parent / "src"
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))

from web_server import start_server

if __name__ == "__main__":
    try:
        start_server(host="127.0.0.1", port=5000, open_browser=True)
    except (KeyboardInterrupt, EOFError):
        print("\nPDF Toolkit Pro exited cleanly.")
        sys.exit(0)
