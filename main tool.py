"""PDF Toolkit Pro - Main Runner.

Entrypoint script for running PDF Toolkit Pro.
By default, launches the modern Visual Web GUI in your browser.
Pass '--cli' or '-c' to run in terminal mode:
    python "main tool.py"          # Launches Web GUI
    python "main tool.py" --cli    # Runs Terminal Menu Mode
"""

from pathlib import Path
import sys

# Ensure src/ package is in Python search path
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

if __name__ == "__main__":
    try:
        if "--cli" in sys.argv or "-c" in sys.argv:
            from app import main
            main()
        else:
            from web_server import start_server
            start_server(host="127.0.0.1", port=5000, open_browser=True)
    except (KeyboardInterrupt, EOFError):
        print("\nPDF Toolkit Pro exited cleanly.")
        sys.exit(0)
