"""PDF Toolkit Pro - Modern Web GUI Server.

Lightweight, high-performance HTTP server using Python standard library.
Powers the complete visual single-page application (SPA).
Features:
- Live thumbnail generation
- Visual drag-and-drop page reorganization & rotation
- Side-by-side dual-pane merge
- Interactive PDF compression slider
- Password protect & unlock
- Visual watermark & page numbers
- Image-to-PDF canvas
- PDF-to-images converter
- Grayscale converter, blank page inserter, metadata & content extractors
- Automatic saving in output/ folder + Direct browser download + Explorer launcher
"""

from http import HTTPStatus
from http.server import HTTPServer, BaseHTTPRequestHandler
import io
import json
import os
from pathlib import Path
import socketserver
import sys
import tempfile
import time
import urllib.parse
import uuid
import webbrowser
from typing import Any, Dict, List, Optional

from config import CACHE_DIR, OUTPUT_DIR, ROOT_DIR, STATIC_DIR, get_daily_output_dir
from logger import log_exception, log_info
from page_selection import parse_page_selection
from pdf_operations import (
    PDFOperationError,
    add_page_numbers,
    add_watermark,
    compress_pdf,
    convert_images_to_pdf,
    convert_pdf_to_images,
    convert_to_grayscale,
    dual_pane_merge,
    export_pages_as_images_zip,
    extract_embedded_images,
    extract_embedded_images_zip,
    extract_pdf_text,
    get_pdf_metadata,
    insert_blank_page,
    merge_complete_pdfs,
    merge_selective_pages,
    protect_pdf,
    remove_pdf_pages,
    render_page_thumbnail,
    reorder_and_filter_pages,
    split_pdf,
    split_pdf_zip,
    unlock_pdf,
    update_pdf_metadata,
    validate_image,
    validate_pdf,
)
import terminal_ui as ui

# In-memory session registry for uploaded files: doc_id -> Path
DOC_REGISTRY: Dict[str, Path] = {}
UPLOAD_CACHE_DIR = CACHE_DIR
UPLOAD_CACHE_DIR.mkdir(parents=True, exist_ok=True)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    """Multi-threaded HTTP Server for responsive concurrent thumbnail rendering."""
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Suppress noisy tracebacks when browsers/download managers abort connections early."""
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


class PDFWebHandler(BaseHTTPRequestHandler):
    """Request handler implementing REST API and Single-Page Application serving."""

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default stdout access logs to keep terminal display clean."""
        pass

    def _safe_write(self, data: bytes) -> bool:
        """Writes bytes to socket, returning False cleanly if client disconnected."""
        try:
            self.wfile.write(data)
            return True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return False

    def _send_json(self, data: Any, status: int = 200) -> None:
        """Helper to send JSON response."""
        resp = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(resp)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self._safe_write(resp)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _send_error(self, message: str, status: int = 400) -> None:
        """Helper to send JSON error response."""
        self._send_json({"success": False, "error": message}, status=status)

    def _send_file(
        self,
        file_path: Path,
        filename: Optional[str] = None,
        as_attachment: bool = False,
        headers_only: bool = False,
    ) -> None:
        """Helper to stream a file response safely."""
        if not file_path.exists():
            self._send_error("File not found", 404)
            return

        size = file_path.stat().st_size
        fn = filename or file_path.name
        content_type = "application/pdf" if file_path.suffix.lower() == ".pdf" else "application/octet-stream"
        if file_path.suffix.lower() in (".jpg", ".jpeg"):
            content_type = "image/jpeg"
        elif file_path.suffix.lower() == ".png":
            content_type = "image/png"
        elif file_path.suffix.lower() == ".zip":
            content_type = "application/zip"
        elif file_path.suffix.lower() == ".txt":
            content_type = "text/plain; charset=utf-8"

        try:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Accept-Ranges", "none")
            disp = "attachment" if as_attachment else "inline"
            encoded_fn = urllib.parse.quote(fn)
            self.send_header("Content-Disposition", f"{disp}; filename=\"{encoded_fn}\"; filename*=UTF-8''{encoded_fn}")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            if headers_only:
                return

            with open(file_path, "rb") as f:
                while chunk := f.read(64 * 1024):
                    if not self._safe_write(chunk):
                        break
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _read_json_body(self) -> Dict[str, Any]:
        """Parses JSON request body."""
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        body = self.rfile.read(length)
        return json.loads(body.decode("utf-8"))

    def do_OPTIONS(self) -> None:
        """Handles CORS preflight."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_HEAD(self) -> None:
        """Handles HEAD probes from browsers and download managers cleanly."""
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/download":
            query = urllib.parse.parse_qs(parsed.query)
            target_path_str = query.get("path", [""])[0]
            if target_path_str:
                p = Path(target_path_str).resolve()
                if OUTPUT_DIR in p.parents or UPLOAD_CACHE_DIR in p.parents or p.parent == OUTPUT_DIR:
                    self._send_file(p, as_attachment=True, headers_only=True)
                    return
        self.send_response(200)
        self.end_headers()

    def do_GET(self) -> None:
        """Routes GET requests for assets, thumbnails, and downloads."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._serve_spa()
            return

        if path == "/api/thumbnail":
            doc_id = query.get("doc_id", [""])[0]
            page_str = query.get("page", ["1"])[0]
            max_size_str = query.get("size", ["360"])[0]

            if not doc_id or doc_id not in DOC_REGISTRY:
                self._send_error("Document not found in registry", 404)
                return

            try:
                page_num = int(page_str)
                max_size = int(max_size_str)
                doc_path = DOC_REGISTRY[doc_id]
                thumb_bytes = render_page_thumbnail(doc_path, page_num, max_size=max_size)

                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(thumb_bytes)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self._safe_write(thumb_bytes)
            except Exception as exc:
                self._send_error(f"Thumbnail render error: {exc}", 500)
            return

        if path == "/api/image-preview":
            doc_id = query.get("doc_id", [""])[0]
            if not doc_id or doc_id not in DOC_REGISTRY:
                self._send_error("Image not found in registry", 404)
                return
            self._send_file(DOC_REGISTRY[doc_id], as_attachment=False)
            return

        if path == "/api/server-info":
            daily_dir = get_daily_output_dir()
            self._send_json({
                "success": True,
                "daily_folder": daily_dir.name,
                "output_path": str(daily_dir),
            })
            return

        if path == "/api/download":
            target_path_str = query.get("path", [""])[0]
            if not target_path_str:
                self._send_error("No path provided", 400)
                return
            p = Path(target_path_str).resolve()
            # Security verification: only allow files inside output or web_cache
            if not (OUTPUT_DIR in p.parents or UPLOAD_CACHE_DIR in p.parents or p.parent == OUTPUT_DIR):
                self._send_error("Access denied", 403)
                return
            self._send_file(p, as_attachment=True)
            return

        if path == "/api/metadata":
            doc_id = query.get("doc_id", [""])[0]
            if not doc_id or doc_id not in DOC_REGISTRY:
                self._send_error("Document not found", 404)
                return
            try:
                meta = get_pdf_metadata(DOC_REGISTRY[doc_id])
                self._send_json({"success": True, "metadata": meta})
            except Exception as exc:
                self._send_error(str(exc))
            return

        self._send_error("Endpoint not found", 404)

    def do_POST(self) -> None:
        """Routes POST requests for PDF processing APIs."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/upload":
                self._handle_upload()
                return

            if path == "/api/open-folder":
                daily_dir = get_daily_output_dir()
                ui.open_in_explorer(daily_dir)
                self._send_json({
                    "success": True,
                    "folder": str(daily_dir),
                    "message": f"Opened {daily_dir.name} folder in Explorer",
                })
                return

            # All other endpoints expect JSON bodies
            payload = self._read_json_body()
            daily_dir = get_daily_output_dir()

            if path == "/api/reorder":
                # {doc_id, page_order: [1, 2, ...], rotations: {"1": 90}}
                doc_id = payload.get("doc_id")
                page_order = payload.get("page_order", [])
                rotations = {int(k): int(v) for k, v in payload.get("rotations", {}).items()}
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                out_file, count, elapsed = reorder_and_filter_pages(
                    DOC_REGISTRY[doc_id],
                    page_order,
                    rotations=rotations,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "pages": count,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/export-selected-images":
                # {doc_id, page_order: [1, 2, ...], rotations: {"1": 90}, dpi: 150, format: "jpg"}
                doc_id = payload.get("doc_id")
                page_order = payload.get("page_order", [])
                rotations = {int(k): int(v) for k, v in payload.get("rotations", {}).items()}
                dpi = int(payload.get("dpi", 150))
                img_format = payload.get("format", "jpg")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                zip_file, count, elapsed = export_pages_as_images_zip(
                    DOC_REGISTRY[doc_id],
                    page_order_1based=page_order,
                    rotations=rotations,
                    dpi=dpi,
                    image_format=img_format,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "filename": zip_file.name,
                    "path": str(zip_file),
                    "pages": count,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/merge-complete":
                # {doc_ids: [id1, id2, ...]}
                doc_ids = payload.get("doc_ids", [])
                paths = [DOC_REGISTRY[did] for did in doc_ids if did in DOC_REGISTRY]
                if len(paths) < 2:
                    return self._send_error("At least 2 documents are required to merge.")

                out_file, total_pages, elapsed = merge_complete_pdfs(paths, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "pages": total_pages,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/dual-merge":
                # items: [{doc_id, pages: [...], rotations: {...}}, ...]
                items = payload.get("items", [])
                export_format = payload.get("format", "pdf")
                dpi = int(payload.get("dpi", 150))
                selections = []
                for item in items:
                    did = item.get("doc_id")
                    if did in DOC_REGISTRY:
                        pgs = item.get("pages", [])
                        rots = {int(k): int(v) for k, v in item.get("rotations", {}).items()}
                        selections.append((DOC_REGISTRY[did], pgs, rots))

                if export_format in ("jpg", "png", "images"):
                    img_fmt = "png" if export_format == "png" else "jpg"
                    with tempfile.TemporaryDirectory(prefix="dual_img_") as tmp_dir:
                        tmp_pdf, total_pages, _ = dual_pane_merge(selections, output_dir=Path(tmp_dir))
                        zip_file, count, elapsed = export_pages_as_images_zip(
                            tmp_pdf,
                            dpi=dpi,
                            image_format=img_fmt,
                            output_dir=daily_dir,
                        )
                    self._send_json({
                        "success": True,
                        "filename": zip_file.name,
                        "path": str(zip_file),
                        "pages": count,
                        "elapsed": f"{elapsed:.2f}s",
                    })
                    return

                out_file, total_pages, elapsed = dual_pane_merge(selections, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "pages": total_pages,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/remove-pages":
                doc_id = payload.get("doc_id")
                pages_to_remove = payload.get("pages_to_remove", [])
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                out_file, removed_cnt, kept_cnt, elapsed = remove_pdf_pages(
                    DOC_REGISTRY[doc_id],
                    pages_to_remove,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "removed": removed_cnt,
                    "kept": kept_cnt,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/compress":
                doc_id = payload.get("doc_id")
                level = payload.get("level", "medium")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                out_file, orig_sz, new_sz, elapsed = compress_pdf(
                    DOC_REGISTRY[doc_id],
                    level=level,
                    output_dir=daily_dir,
                )
                saved_bytes = max(0, orig_sz - new_sz)
                saved_pct = (saved_bytes / orig_sz * 100) if orig_sz > 0 else 0
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "original_size": ui.format_file_size(orig_sz),
                    "new_size": ui.format_file_size(new_sz),
                    "saved_percent": f"{saved_pct:.1f}%",
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/split":
                doc_id = payload.get("doc_id")
                split_mode = payload.get("split_mode", "all")
                range_str = payload.get("ranges", "")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                ranges = None
                if split_mode == "ranges" and range_str:
                    # e.g. "1-3, 4-5"
                    parsed_ranges = []
                    valid, total_pages, _ = validate_pdf(DOC_REGISTRY[doc_id])
                    for seg in range_str.split(","):
                        if seg.strip():
                            parsed_ranges.append(parse_page_selection(seg.strip(), total_pages))
                    ranges = parsed_ranges

                zip_file, file_count, elapsed = split_pdf_zip(
                    DOC_REGISTRY[doc_id],
                    split_mode=split_mode,
                    ranges=ranges,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "file_count": file_count,
                    "filename": zip_file.name,
                    "path": str(zip_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/protect":
                doc_id = payload.get("doc_id")
                password = payload.get("password", "")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                out_file, elapsed = protect_pdf(DOC_REGISTRY[doc_id], password, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/unlock":
                doc_id = payload.get("doc_id")
                password = payload.get("password", "")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                out_file, elapsed = unlock_pdf(DOC_REGISTRY[doc_id], password, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/watermark":
                doc_id = payload.get("doc_id")
                text = payload.get("text", "CONFIDENTIAL")
                opacity = float(payload.get("opacity", 0.25))
                font_size = int(payload.get("font_size", 42))
                rotation = float(payload.get("rotation", 45))
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                out_file, elapsed = add_watermark(
                    DOC_REGISTRY[doc_id],
                    text=text,
                    opacity=opacity,
                    font_size=font_size,
                    rotation=rotation,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/page-numbers":
                doc_id = payload.get("doc_id")
                position = payload.get("position", "bottom-center")
                format_pattern = payload.get("format_pattern", "Page {n} of {total}")
                start_offset = int(payload.get("start_offset", 1))
                start_page = int(payload.get("start_page", 1))
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")

                out_file, elapsed = add_page_numbers(
                    DOC_REGISTRY[doc_id],
                    position=position,
                    format_pattern=format_pattern,
                    start_offset=start_offset,
                    start_page_1based=start_page,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/grayscale":
                doc_id = payload.get("doc_id")
                dpi = int(payload.get("dpi", 150))
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                out_file, elapsed = convert_to_grayscale(DOC_REGISTRY[doc_id], dpi=dpi, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/blank-page":
                doc_id = payload.get("doc_id")
                after_page = int(payload.get("after_page", 0))
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                out_file, elapsed = insert_blank_page(DOC_REGISTRY[doc_id], after_page_1based=after_page, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/extract-text":
                doc_id = payload.get("doc_id")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                text = extract_pdf_text(DOC_REGISTRY[doc_id])
                self._send_json({"success": True, "text": text})
                return

            if path == "/api/extract-images":
                doc_id = payload.get("doc_id")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                zip_file, img_count, elapsed = extract_embedded_images_zip(
                    DOC_REGISTRY[doc_id],
                    output_dir=daily_dir,
                )
                if zip_file is None or img_count == 0:
                    return self._send_error("No embedded images found inside this PDF.")
                self._send_json({
                    "success": True,
                    "image_count": img_count,
                    "filename": zip_file.name,
                    "path": str(zip_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/pdf-to-images":
                doc_id = payload.get("doc_id")
                dpi = int(payload.get("dpi", 150))
                img_format = payload.get("format", "jpg")
                if not doc_id or doc_id not in DOC_REGISTRY:
                    return self._send_error("Invalid doc_id")
                zip_file, count, elapsed = export_pages_as_images_zip(
                    DOC_REGISTRY[doc_id],
                    dpi=dpi,
                    image_format=img_format,
                    output_dir=daily_dir,
                )
                self._send_json({
                    "success": True,
                    "image_count": count,
                    "filename": zip_file.name,
                    "path": str(zip_file),
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            if path == "/api/images-to-pdf":
                image_ids = payload.get("image_ids", [])
                image_paths = [DOC_REGISTRY[iid] for iid in image_ids if iid in DOC_REGISTRY]
                if not image_paths:
                    return self._send_error("No images provided for PDF conversion.")
                out_file, total_pages, elapsed = convert_images_to_pdf(image_paths, output_dir=daily_dir)
                self._send_json({
                    "success": True,
                    "filename": out_file.name,
                    "path": str(out_file),
                    "pages": total_pages,
                    "elapsed": f"{elapsed:.2f}s",
                })
                return

            self._send_error(f"Unknown POST endpoint '{path}'", 404)

        except PDFOperationError as op_err:
            log_exception(f"PDF operation error on {path}", op_err)
            self._send_error(str(op_err))
        except Exception as unhandled:
            log_exception(f"Unhandled error on {path}", unhandled)
            self._send_error(f"Internal server error: {unhandled}", 500)

    def _handle_upload(self) -> None:
        """Handles single or bulk file upload via binary streaming or multipart."""
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return self._send_error("Empty request body")

        filename = self.headers.get("X-Filename")
        if filename:
            filename = urllib.parse.unquote(filename)
        else:
            filename = f"upload_{uuid.uuid4().hex[:6]}.pdf"

        unique_id = uuid.uuid4().hex[:8]
        upload_subdir = UPLOAD_CACHE_DIR / unique_id
        upload_subdir.mkdir(parents=True, exist_ok=True)
        save_path = upload_subdir / Path(filename).name

        with open(save_path, "wb") as f:
            bytes_left = length
            while bytes_left > 0:
                chunk = self.rfile.read(min(bytes_left, 64 * 1024))
                if not chunk:
                    break
                f.write(chunk)
                bytes_left -= len(chunk)

        doc_id = f"doc_{unique_id}"
        DOC_REGISTRY[doc_id] = save_path

        # Determine type
        ext = save_path.suffix.lower()
        if ext == ".pdf":
            valid, total_pages, err = validate_pdf(save_path)
            if not valid:
                try:
                    save_path.unlink()
                except Exception:
                    pass
                return self._send_error(f"Invalid PDF: {err}")

            self._send_json({
                "success": True,
                "doc_id": doc_id,
                "type": "pdf",
                "filename": filename,
                "pages": total_pages,
                "size": ui.format_file_size(save_path.stat().st_size),
                "bytes": save_path.stat().st_size,
            })
        else:
            valid, w, h, err = validate_image(save_path)
            if not valid:
                try:
                    save_path.unlink()
                except Exception:
                    pass
                return self._send_error(f"Invalid image: {err}")

            self._send_json({
                "success": True,
                "doc_id": doc_id,
                "type": "image",
                "filename": filename,
                "dimensions": f"{w}x{h} px",
                "size": ui.format_file_size(save_path.stat().st_size),
                "bytes": save_path.stat().st_size,
            })

    def _serve_spa(self) -> None:
        """Serves the complete Single-Page Application (HTML/CSS/JS)."""
        html_file = STATIC_DIR / "index.html"
        if not html_file.exists():
            self._send_error("Frontend index.html not found", 404)
            return

        content = html_file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self._safe_write(content)


def start_server(host: str = "127.0.0.1", port: int = 5000, open_browser: bool = True) -> None:
    """Launches the threaded HTTP server and opens browser automatically."""
    actual_port = port
    server = None

    # Try ports in sequence if 5000 is occupied
    for candidate_port in range(port, port + 20):
        try:
            server = ThreadedHTTPServer((host, candidate_port), PDFWebHandler)
            actual_port = candidate_port
            break
        except OSError:
            continue

    if server is None:
        ui.show_error(f"Could not bind server to ports {port}-{port+20}.")
        return

    local_url = f"http://{host}:{actual_port}"
    ui.show_banner()
    ui.console.print(f"\n  [bold green]✔ PDF TOOLKIT PRO WEB GUI STARTED SUCCESSFULLY[/bold green]")
    ui.console.print(f"  [bold cyan]Local Dashboard:[/bold cyan]  [bold underline white]{local_url}[/bold underline white]")
    ui.console.print(f"  [bold]Output Directory:[/bold] [dim cyan]{get_daily_output_dir()}[/dim cyan]")
    ui.console.print(f"  [dim yellow]Press Ctrl+C in terminal anytime to stop the server.[/dim yellow]\n")

    if open_browser:
        try:
            webbrowser.open(local_url)
        except Exception:
            pass

    try:
        server.serve_forever()
    except (KeyboardInterrupt, EOFError):
        ui.console.print("\n[yellow]Shutting down PDF Toolkit Pro server...[/yellow]")
    finally:
        server.server_close()
        ui.console.print("[green]Server stopped cleanly. Goodbye![/green]\n")


if __name__ == "__main__":
    start_server()
