"""Core PDF operations: complete merge, selective merge, page removal, and rendering.

Uses PyMuPDF (fitz) for reading, extracting, rendering, and writing.
All write operations utilize atomic saving via output_naming.py to ensure original
PDFs are never touched and incomplete files are never left behind.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import zipfile

try:
    import pymupdf as fitz
except ImportError:
    import fitz

from config import OUTPUT_DIR, get_daily_output_dir
from logger import log_exception, log_info
from output_naming import atomic_output_saver, generate_unique_output_path


class PDFOperationError(Exception):
    """Custom exception raised when a PDF operation cannot proceed."""
    pass


def _resolve_out_dir(output_dir: Optional[Path] = None) -> Path:
    """Resolves explicit output_dir or falls back to today's date folder."""
    return Path(output_dir).resolve() if output_dir else get_daily_output_dir()


def validate_pdf(pdf_path: Path) -> Tuple[bool, int, str]:
    """Validates that a file is a readable, uncorrupted, unencrypted PDF."""
    path = Path(pdf_path).resolve()
    if not path.exists():
        return False, 0, f"File does not exist: {path.name}"
    if not path.is_file():
        return False, 0, f"Path is not a regular file: {path.name}"
    if path.stat().st_size == 0:
        return False, 0, f"File is completely empty (0 bytes): {path.name}"

    doc = None
    try:
        doc = fitz.open(str(path))
        if doc.is_encrypted and doc.needs_pass:
            return False, 0, f"File is password-protected or encrypted: {path.name}"

        page_count = len(doc)
        if page_count == 0:
            return False, 0, f"Document contains zero pages: {path.name}"

        return True, page_count, ""
    except Exception as exc:
        log_exception(f"PDF validation failed for {path}", exc)
        return False, 0, f"Unable to read or parse PDF ({type(exc).__name__}): {exc}"
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def merge_complete_pdfs(
    pdf_paths: List[Path],
    output_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Tuple[Path, int, float]:
    """Merges multiple complete PDF files in the given sequence."""
    if not pdf_paths:
        raise PDFOperationError("No PDF files provided to merge.")

    total_expected_pages = 0
    for p in pdf_paths:
        valid, count, err = validate_pdf(p)
        if not valid:
            raise PDFOperationError(f"Cannot merge: '{p.name}' is invalid - {err}")
        total_expected_pages += count

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "merged", "pdf")

    start_time = time.time()
    total_files = len(pdf_paths)

    try:
        with atomic_output_saver(target_path) as temp_dest:
            dest_doc = fitz.open()
            try:
                for idx, src_path in enumerate(pdf_paths, start=1):
                    if progress_callback:
                        progress_callback(idx, total_files, src_path.name)

                    src_doc = fitz.open(str(src_path))
                    try:
                        dest_doc.insert_pdf(src_doc)
                    finally:
                        src_doc.close()

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                dest_doc.close()

        elapsed = time.time() - start_time
        log_info(
            f"Successfully merged {total_files} PDFs into {target_path.name} "
            f"({total_expected_pages} pages, {elapsed:.2f}s)"
        )
        return target_path, total_expected_pages, elapsed

    except Exception as exc:
        log_exception(f"Complete merge failed into {target_path}", exc)
        raise PDFOperationError(f"Complete merge failed: {exc}") from exc


def merge_selective_pages(
    file_selections: List[Tuple[Path, List[int]]],
    output_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Tuple[Path, int, float]:
    """Extracts specific pages from multiple PDFs and merges them in exact order."""
    if not file_selections:
        raise PDFOperationError("No files or pages selected for merge.")

    total_pages_to_write = sum(len(pages) for _, pages in file_selections)
    if total_pages_to_write == 0:
        raise PDFOperationError("Total selected pages across all documents is 0.")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "merged", "pdf")

    start_time = time.time()
    total_files = len(file_selections)

    try:
        with atomic_output_saver(target_path) as temp_dest:
            dest_doc = fitz.open()
            try:
                for idx, (src_path, pages) in enumerate(file_selections, start=1):
                    if progress_callback:
                        progress_callback(idx, total_files, f"{src_path.name} ({len(pages)} pages)")

                    src_doc = fitz.open(str(src_path))
                    try:
                        doc_len = len(src_doc)
                        for p in pages:
                            p_idx = p - 1  # 0-based
                            if 0 <= p_idx < doc_len:
                                dest_doc.insert_pdf(src_doc, from_page=p_idx, to_page=p_idx)
                            else:
                                raise PDFOperationError(
                                    f"Page {p} out of bounds for '{src_path.name}' (1-{doc_len})"
                                )
                    finally:
                        src_doc.close()

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                dest_doc.close()

        elapsed = time.time() - start_time
        log_info(
            f"Successfully merged selective pages into {target_path.name} "
            f"({total_pages_to_write} pages from {total_files} files, {elapsed:.2f}s)"
        )
        return target_path, total_pages_to_write, elapsed

    except Exception as exc:
        log_exception(f"Selective merge failed into {target_path}", exc)
        raise PDFOperationError(f"Selective merge failed: {exc}") from exc


def remove_pdf_pages(
    pdf_path: Path,
    pages_to_remove: List[int],
    output_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[Path, int, int, float]:
    """Removes specified 1-based pages from a PDF and saves remaining pages to a new PDF."""
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot process '{pdf_path.name}': {err}")

    remove_set = {p - 1 for p in pages_to_remove if 1 <= p <= total_pages}
    keep_indices = [i for i in range(total_pages) if i not in remove_set]

    if not keep_indices:
        raise PDFOperationError(
            f"Cannot remove all {total_pages} pages: resulting PDF would be empty."
        )

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "removed", "pdf")

    start_time = time.time()
    remaining_count = len(keep_indices)
    removed_count = total_pages - remaining_count

    try:
        with atomic_output_saver(target_path) as temp_dest:
            src_doc = fitz.open(str(pdf_path))
            dest_doc = fitz.open()
            try:
                for idx, p_idx in enumerate(keep_indices, start=1):
                    dest_doc.insert_pdf(src_doc, from_page=p_idx, to_page=p_idx)
                    if progress_callback:
                        progress_callback(idx, remaining_count)

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                dest_doc.close()
                src_doc.close()

        elapsed = time.time() - start_time
        log_info(
            f"Removed {removed_count} pages from {pdf_path.name}; "
            f"saved {remaining_count} remaining pages to {target_path.name} ({elapsed:.2f}s)"
        )
        return target_path, removed_count, remaining_count, elapsed

    except Exception as exc:
        log_exception(f"Page removal failed on {pdf_path}", exc)
        raise PDFOperationError(f"Page removal failed: {exc}") from exc


def _render_single_page(
    pdf_path: str,
    page_1based: int,
    output_dir: Path,
    matrix: fitz.Matrix,
) -> Tuple[int, Path]:
    """Helper worker to render one PDF page to JPG."""
    doc = fitz.open(pdf_path)
    try:
        page = doc.load_page(page_1based - 1)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        out_file = output_dir / f"{page_1based}.jpg"
        pix.save(str(out_file))
        return page_1based, out_file
    finally:
        doc.close()


def convert_pdf_to_images(
    pdf_path: Path,
    output_dir: Optional[Path] = None,
    selected_pages: Optional[List[int]] = None,
    dpi: int = 150,
    max_workers: Optional[int] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[Path, int, float]:
    """Converts selected PDF pages to JPG images in parallel."""
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot convert '{pdf_path.name}': {err}")

    if selected_pages is None:
        pages_to_render = list(range(1, total_pages + 1))
    else:
        pages_to_render = sorted(list(set(selected_pages)))
        pages_to_render = [p for p in pages_to_render if 1 <= p <= total_pages]

    if not pages_to_render:
        raise PDFOperationError("No valid pages selected for conversion.")

    if output_dir is None:
        target_dir = get_daily_output_dir() / f"{pdf_path.stem}_images"
    else:
        target_dir = Path(output_dir).resolve()

    target_dir.mkdir(parents=True, exist_ok=True)

    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)

    if max_workers is None:
        cpu_threads = os.cpu_count() or 4
        max_workers = min(32, cpu_threads + 4)

    start_time = time.time()
    total_pages_count = len(pages_to_render)
    completed_count = 0

    log_info(
        f"Starting rendering {total_pages_count} pages from {pdf_path.name} at {dpi} DPI "
        f"with {max_workers} worker threads"
    )

    try:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_page = {
                executor.submit(
                    _render_single_page,
                    str(pdf_path),
                    p,
                    target_dir,
                    matrix,
                ): p
                for p in pages_to_render
            }

            for future in as_completed(future_to_page):
                page_num = future_to_page[future]
                try:
                    future.result()
                    completed_count += 1
                    if progress_callback:
                        progress_callback(completed_count, total_pages_count)
                except Exception as page_exc:
                    log_exception(f"Failed rendering page {page_num} of {pdf_path.name}", page_exc)
                    raise PDFOperationError(f"Failed rendering page {page_num}: {page_exc}") from page_exc

        elapsed = time.time() - start_time
        log_info(
            f"Successfully rendered {total_pages_count} images to {target_dir} in {elapsed:.2f}s"
        )
        return target_dir, total_pages_count, elapsed

    except Exception as exc:
        log_exception(f"Image conversion failed for {pdf_path.name}", exc)
        raise PDFOperationError(f"Image conversion failed: {exc}") from exc


def validate_image(image_path: Path) -> Tuple[bool, int, int, str]:
    """Validates that a file is a readable, uncorrupted image.

    Returns:
        Tuple of (is_valid, width, height, error_message).
    """
    path = Path(image_path).resolve()
    if not path.exists():
        return False, 0, 0, f"File does not exist: {path.name}"
    if not path.is_file():
        return False, 0, 0, f"Path is not a regular file: {path.name}"
    if path.stat().st_size == 0:
        return False, 0, 0, f"File is completely empty (0 bytes): {path.name}"

    doc = None
    try:
        doc = fitz.open(str(path))
        if len(doc) == 0:
            return False, 0, 0, f"Image contains no readable frames: {path.name}"
        rect = doc[0].rect
        width = int(round(rect.width))
        height = int(round(rect.height))
        _ = doc.convert_to_pdf()
        return True, width, height, ""
    except Exception as exc:
        log_exception(f"Image validation failed for {path}", exc)
        return False, 0, 0, f"Unable to read or parse image ({type(exc).__name__}): {exc}"
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def convert_images_to_pdf(
    image_paths: List[Path],
    output_dir: Optional[Path] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Tuple[Path, int, float]:
    """Converts a sequence of images into a single PDF document in exact order.

    Args:
        image_paths: List of image Paths in desired page sequence.
        output_dir: Destination folder (defaults to root OUTPUT_DIR).
        progress_callback: Optional callback func(current_idx, total_count, filename).

    Returns:
        Tuple of (target_path, total_pages_written, elapsed_seconds).

    Raises:
        PDFOperationError: If conversion fails or images are invalid.
    """
    if not image_paths:
        raise PDFOperationError("No images provided to convert.")

    for p in image_paths:
        valid, _, _, err = validate_image(p)
        if not valid:
            raise PDFOperationError(f"Cannot convert: '{p.name}' is invalid - {err}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "images_to_pdf", "pdf")

    start_time = time.time()
    total_images = len(image_paths)

    try:
        with atomic_output_saver(target_path) as temp_dest:
            dest_doc = fitz.open()
            try:
                for idx, src_path in enumerate(image_paths, start=1):
                    if progress_callback:
                        progress_callback(idx, total_images, src_path.name)

                    img_doc = fitz.open(str(src_path))
                    try:
                        pdf_bytes = img_doc.convert_to_pdf()
                    finally:
                        img_doc.close()

                    img_pdf = fitz.open("pdf", pdf_bytes)
                    try:
                        dest_doc.insert_pdf(img_pdf)
                    finally:
                        img_pdf.close()

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
                total_pages = len(dest_doc)
            finally:
                dest_doc.close()

        elapsed = time.time() - start_time
        log_info(
            f"Successfully converted {total_images} images into {target_path.name} "
            f"({total_pages} pages, {elapsed:.2f}s)"
        )
        return target_path, total_pages, elapsed

    except Exception as exc:
        log_exception(f"Images to PDF conversion failed into {target_path}", exc)
        raise PDFOperationError(f"Images to PDF conversion failed: {exc}") from exc


def render_page_thumbnail(
    pdf_path: Path,
    page_1based: int,
    max_size: int = 360,
) -> bytes:
    """Renders a single PDF page into JPEG bytes for real-time web UI thumbnails."""
    path = Path(pdf_path).resolve()
    doc = None
    try:
        doc = fitz.open(str(path))
        if page_1based < 1 or page_1based > len(doc):
            raise PDFOperationError(f"Page {page_1based} out of range (1-{len(doc)})")

        page = doc.load_page(page_1based - 1)
        rect = page.rect
        scale = min(max_size / max(rect.width, 1), max_size / max(rect.height, 1))
        scale = max(0.2, min(scale, 2.5))
        matrix = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("jpeg")
    except Exception as exc:
        log_exception(f"Failed to render thumbnail for {path.name} page {page_1based}", exc)
        raise PDFOperationError(f"Could not render thumbnail: {exc}") from exc
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def reorder_and_filter_pages(
    pdf_path: Path,
    page_order_1based: List[int],
    rotations: Optional[Dict[int, int]] = None,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, int, float]:
    """Reorders, selectively keeps, and optionally rotates pages of a PDF.

    Args:
        pdf_path: Path to the source PDF.
        page_order_1based: List of 1-based page numbers in desired final order.
        rotations: Optional dict mapping final position index (1-based) to degrees (90, 180, 270).
        output_dir: Target output folder.

    Returns:
        Tuple of (target_path, total_pages_written, elapsed_seconds).
    """
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot process '{pdf_path.name}': {err}")

    if not page_order_1based:
        raise PDFOperationError("No pages selected in reorder operation.")

    for p in page_order_1based:
        if p < 1 or p > total_pages:
            raise PDFOperationError(f"Page {p} is out of bounds for {pdf_path.name} (1-{total_pages})")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "reordered", "pdf")

    start_time = time.time()
    rot_map = rotations or {}

    try:
        with atomic_output_saver(target_path) as temp_dest:
            src_doc = fitz.open(str(pdf_path))
            dest_doc = fitz.open()
            try:
                for idx, page_num in enumerate(page_order_1based, start=1):
                    p_idx = page_num - 1
                    dest_doc.insert_pdf(src_doc, from_page=p_idx, to_page=p_idx)
                    # Apply rotation if specified for this final position
                    rot = rot_map.get(idx) or rot_map.get(str(idx)) or 0
                    if rot % 360 != 0:
                        dest_page = dest_doc[-1]
                        dest_page.set_rotation((dest_page.rotation + rot) % 360)

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
                total_written = len(dest_doc)
            finally:
                dest_doc.close()
                src_doc.close()

        elapsed = time.time() - start_time
        log_info(
            f"Successfully reordered {total_written} pages for {pdf_path.name} into {target_path.name} ({elapsed:.2f}s)"
        )
        return target_path, total_written, elapsed

    except Exception as exc:
        log_exception(f"Reorder/filter failed on {pdf_path}", exc)
        raise PDFOperationError(f"Reorder failed: {exc}") from exc


def dual_pane_merge(
    selections: List[Tuple[Path, List[int], Optional[Dict[int, int]]]],
    output_dir: Optional[Path] = None,
) -> Tuple[Path, int, float]:
    """Merges selected pages from multiple PDFs (e.g. side-by-side view) in exact sequence.

    Each item in selections is: (pdf_path, [page_1based, ...], {page_order_idx: rotation_degrees})
    """
    if not selections:
        raise PDFOperationError("No document selections provided for dual-pane merge.")

    total_expected = sum(len(pages) for _, pages, _ in selections)
    if total_expected == 0:
        raise PDFOperationError("Zero pages selected across documents.")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "dual_merged", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            dest_doc = fitz.open()
            try:
                for src_path, pages, rots in selections:
                    if not pages:
                        continue
                    valid, total_pg, err = validate_pdf(src_path)
                    if not valid:
                        raise PDFOperationError(f"Invalid PDF '{src_path.name}': {err}")

                    src_doc = fitz.open(str(src_path))
                    rot_map = rots or {}
                    try:
                        for idx, p in enumerate(pages, start=1):
                            if p < 1 or p > total_pg:
                                raise PDFOperationError(f"Page {p} out of bounds in '{src_path.name}'")
                            dest_doc.insert_pdf(src_doc, from_page=p - 1, to_page=p - 1)
                            rot = rot_map.get(idx) or rot_map.get(str(idx)) or 0
                            if rot % 360 != 0:
                                dest_doc[-1].set_rotation((dest_doc[-1].rotation + rot) % 360)
                    finally:
                        src_doc.close()

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
                total_written = len(dest_doc)
            finally:
                dest_doc.close()

        elapsed = time.time() - start_time
        log_info(f"Dual-pane merge completed: {target_path.name} ({total_written} pages, {elapsed:.2f}s)")
        return target_path, total_written, elapsed

    except Exception as exc:
        log_exception(f"Dual pane merge failed into {target_path}", exc)
        raise PDFOperationError(f"Dual merge failed: {exc}") from exc


def compress_pdf(
    pdf_path: Path,
    level: str = "medium",
    output_dir: Optional[Path] = None,
) -> Tuple[Path, int, int, float]:
    """Compresses a PDF document to reduce file size.

    Levels:
        'low': Deflate streams and garbage collect (safe, lossless).
        'medium': Maximum deflation, deduplication, and cleanup.
        'high': Aggressive stream cleaning, image downsampling/deflation.

    Returns:
        Tuple of (output_path, original_size, new_size, elapsed_seconds).
    """
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot compress '{pdf_path.name}': {err}")

    original_size = pdf_path.stat().st_size
    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "compressed", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                garbage_level = 4 if level in ("medium", "high") else 3
                deflate_images = True if level == "high" else False
                deflate_fonts = True if level == "high" else False

                doc.save(
                    str(temp_dest),
                    garbage=garbage_level,
                    deflate=True,
                    deflate_images=deflate_images,
                    deflate_fonts=deflate_fonts,
                    clean=True,
                )
            finally:
                doc.close()

        new_size = target_path.stat().st_size
        elapsed = time.time() - start_time
        saved_bytes = max(0, original_size - new_size)
        saved_pct = (saved_bytes / original_size * 100) if original_size > 0 else 0
        log_info(
            f"Compressed {pdf_path.name} ({original_size} -> {new_size} bytes, "
            f"{saved_pct:.1f}% reduction in {elapsed:.2f}s)"
        )
        return target_path, original_size, new_size, elapsed

    except Exception as exc:
        log_exception(f"Compression failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Compression failed: {exc}") from exc


def split_pdf(
    pdf_path: Path,
    split_mode: str = "all",
    ranges: Optional[List[List[int]]] = None,
    output_dir: Optional[Path] = None,
) -> Tuple[List[Path], float]:
    """Splits a PDF into separate files.

    Args:
        pdf_path: Target PDF.
        split_mode: 'all' (every page separate) or 'ranges' (grouped by page lists).
        ranges: List of 1-based page lists if split_mode == 'ranges'.
        output_dir: Output folder.

    Returns:
        Tuple of (list_of_created_paths, elapsed_seconds).
    """
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot split '{pdf_path.name}': {err}")

    out_folder = _resolve_out_dir(output_dir)
    out_folder.mkdir(parents=True, exist_ok=True)

    start_time = time.time()
    output_files: List[Path] = []

    try:
        src_doc = fitz.open(str(pdf_path))
        try:
            if split_mode == "all":
                for p in range(1, total_pages + 1):
                    dest_path = generate_unique_output_path(
                        out_folder, f"{pdf_path.stem}_page_{p}", "pdf"
                    )
                    with atomic_output_saver(dest_path) as temp_dest:
                        dest_doc = fitz.open()
                        try:
                            dest_doc.insert_pdf(src_doc, from_page=p - 1, to_page=p - 1)
                            dest_doc.save(str(temp_dest), garbage=3, deflate=True)
                        finally:
                            dest_doc.close()
                    output_files.append(dest_path)

            elif split_mode == "ranges":
                if not ranges:
                    raise PDFOperationError("No ranges provided for split_mode='ranges'.")
                for r_idx, r_pages in enumerate(ranges, start=1):
                    if not r_pages:
                        continue
                    dest_path = generate_unique_output_path(
                        out_folder, f"{pdf_path.stem}_part_{r_idx}", "pdf"
                    )
                    with atomic_output_saver(dest_path) as temp_dest:
                        dest_doc = fitz.open()
                        try:
                            for p in r_pages:
                                if 1 <= p <= total_pages:
                                    dest_doc.insert_pdf(src_doc, from_page=p - 1, to_page=p - 1)
                            dest_doc.save(str(temp_dest), garbage=3, deflate=True)
                        finally:
                            dest_doc.close()
                    output_files.append(dest_path)
            else:
                raise PDFOperationError(f"Unknown split_mode '{split_mode}'")

        finally:
            src_doc.close()

        elapsed = time.time() - start_time
        log_info(f"Split {pdf_path.name} into {len(output_files)} files in {elapsed:.2f}s")
        return output_files, elapsed

    except Exception as exc:
        log_exception(f"Split failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Split failed: {exc}") from exc


def protect_pdf(
    pdf_path: Path,
    password: str,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Protects a PDF by encrypting it with a user password (AES-256)."""
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot protect '{pdf_path.name}': {err}")

    if not password:
        raise PDFOperationError("Password cannot be empty.")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "protected", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                doc.save(
                    str(temp_dest),
                    encryption=fitz.PDF_ENCRYPT_AES_256,
                    user_pw=password,
                    owner_pw=password,
                    permissions=fitz.PDF_PERM_PRINT | fitz.PDF_PERM_COPY,
                )
            finally:
                doc.close()

        elapsed = time.time() - start_time
        log_info(f"Protected {pdf_path.name} with password into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Encryption failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Protection failed: {exc}") from exc


def unlock_pdf(
    pdf_path: Path,
    password: str,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Removes password protection from a PDF."""
    path = Path(pdf_path).resolve()
    if not path.exists():
        raise PDFOperationError(f"File not found: {path.name}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "unlocked", "pdf")

    start_time = time.time()
    doc = None
    try:
        doc = fitz.open(str(path))
        if doc.is_encrypted:
            rc = doc.authenticate(password)
            if rc <= 0:
                raise PDFOperationError("Invalid password. Could not unlock document.")

        with atomic_output_saver(target_path) as temp_dest:
            dest_doc = fitz.open()
            try:
                dest_doc.insert_pdf(doc)
                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                dest_doc.close()

        elapsed = time.time() - start_time
        log_info(f"Unlocked {pdf_path.name} into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Unlock failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Unlock failed: {exc}") from exc
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass


def add_watermark(
    pdf_path: Path,
    text: str,
    opacity: float = 0.25,
    font_size: int = 42,
    color: Tuple[float, float, float] = (0.5, 0.5, 0.5),
    rotation: float = 45.0,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Stamps a diagonal text watermark across pages."""
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot watermark '{pdf_path.name}': {err}")

    if not text.strip():
        raise PDFOperationError("Watermark text cannot be empty.")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "watermarked", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                for page in doc:
                    rect = page.rect
                    center_point = fitz.Point(rect.width / 2, rect.height / 2)
                    # Use morph for arbitrary diagonal rotation angles
                    morph = (center_point, fitz.Matrix(rotation)) if rotation % 360 != 0 else None
                    page.insert_text(
                        center_point,
                        text,
                        fontsize=font_size,
                        color=color,
                        morph=morph,
                        fill_opacity=opacity,
                        overlay=True,
                    )
                doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                doc.close()

        elapsed = time.time() - start_time
        log_info(f"Added watermark '{text}' to {pdf_path.name} into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Watermark failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Watermark failed: {exc}") from exc


def add_page_numbers(
    pdf_path: Path,
    position: str = "bottom-center",
    format_pattern: str = "Page {n} of {total}",
    start_offset: int = 1,
    start_page_1based: int = 1,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Stamps page numbers onto pages.

    Supported positions: 'bottom-center', 'bottom-right', 'bottom-left', 'top-right'.
    Format pattern: e.g. '{n}', 'Page {n}', 'Page {n} of {total}'.
    """
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot number pages for '{pdf_path.name}': {err}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "numbered", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                for idx, page in enumerate(doc, start=1):
                    if idx < start_page_1based:
                        continue
                    cur_num = idx - start_page_1based + start_offset
                    tot_num = total_pages - start_page_1based + start_offset
                    label = format_pattern.replace("{n}", str(cur_num)).replace("{total}", str(tot_num))

                    rect = page.rect
                    margin_x = 40
                    margin_y = 25

                    if position == "bottom-right":
                        pt = fitz.Point(rect.width - 120, rect.height - margin_y)
                    elif position == "bottom-left":
                        pt = fitz.Point(margin_x, rect.height - margin_y)
                    elif position == "top-right":
                        pt = fitz.Point(rect.width - 120, margin_y + 10)
                    else:  # bottom-center default
                        pt = fitz.Point(rect.width / 2 - 35, rect.height - margin_y)

                    page.insert_text(
                        pt,
                        label,
                        fontsize=10,
                        color=(0.2, 0.2, 0.2),
                        overlay=True,
                    )

                doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                doc.close()

        elapsed = time.time() - start_time
        log_info(f"Numbered pages for {pdf_path.name} into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Page numbering failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Page numbering failed: {exc}") from exc


def convert_to_grayscale(
    pdf_path: Path,
    dpi: int = 150,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Converts a colored PDF document into Black & White / Grayscale."""
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot convert '{pdf_path.name}' to grayscale: {err}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "grayscale", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            src_doc = fitz.open(str(pdf_path))
            dest_doc = fitz.open()
            try:
                scale = dpi / 72.0
                mat = fitz.Matrix(scale, scale)

                for page in src_doc:
                    rect = page.rect
                    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY, alpha=False)
                    new_pg = dest_doc.new_page(width=rect.width, height=rect.height)
                    new_pg.insert_image(rect, pixmap=pix)

                dest_doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                dest_doc.close()
                src_doc.close()

        elapsed = time.time() - start_time
        log_info(f"Converted {pdf_path.name} to grayscale into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Grayscale conversion failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Grayscale conversion failed: {exc}") from exc


def insert_blank_page(
    pdf_path: Path,
    after_page_1based: int = 0,
    width: float = 595.0,
    height: float = 842.0,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Inserts a blank page after the specified 1-based page number (0 inserts at beginning)."""
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot insert page into '{pdf_path.name}': {err}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "page_inserted", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                insert_idx = max(0, min(after_page_1based, total_pages))
                doc.new_page(pno=insert_idx, width=width, height=height)
                doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                doc.close()

        elapsed = time.time() - start_time
        log_info(f"Inserted blank page into {pdf_path.name} ({target_path.name}, {elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Blank page insertion failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Blank page insertion failed: {exc}") from exc


def extract_pdf_text(pdf_path: Path) -> str:
    """Extracts all text content from a PDF document."""
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot extract text from '{pdf_path.name}': {err}")

    doc = fitz.open(str(pdf_path))
    extracted = []
    try:
        for idx, page in enumerate(doc, start=1):
            txt = page.get_text()
            extracted.append(f"--- Page {idx} ---\n{txt}")
        return "\n\n".join(extracted)
    finally:
        doc.close()


def extract_embedded_images(
    pdf_path: Path,
    output_dir: Optional[Path] = None,
) -> Tuple[List[Path], float]:
    """Extracts all embedded image streams from a PDF into individual files."""
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot extract images from '{pdf_path.name}': {err}")

    out_folder = (
        Path(output_dir).resolve()
        if output_dir
        else get_daily_output_dir() / f"{pdf_path.stem}_extracted_images"
    )
    out_folder.mkdir(parents=True, exist_ok=True)

    start_time = time.time()
    extracted_images: List[Path] = []
    seen_xrefs = set()

    try:
        doc = fitz.open(str(pdf_path))
        try:
            img_count = 0
            for page_idx, page in enumerate(doc, start=1):
                image_list = page.get_images(full=True)
                for img_info in image_list:
                    xref = img_info[0]
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)

                    base_img = doc.extract_image(xref)
                    if not base_img:
                        continue

                    img_bytes = base_img["image"]
                    ext = base_img["ext"]
                    img_count += 1
                    out_name = f"image_{img_count}_p{page_idx}.{ext}"
                    out_path = out_folder / out_name
                    out_path.write_bytes(img_bytes)
                    extracted_images.append(out_path)

        finally:
            doc.close()

        elapsed = time.time() - start_time
        log_info(f"Extracted {len(extracted_images)} images from {pdf_path.name} in {elapsed:.2f}s")
        return extracted_images, elapsed

    except Exception as exc:
        log_exception(f"Image extraction failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Image extraction failed: {exc}") from exc


def get_pdf_metadata(pdf_path: Path) -> Dict[str, Any]:
    """Retrieves document metadata, dimensions, and statistics."""
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot read '{pdf_path.name}': {err}")

    doc = fitz.open(str(pdf_path))
    try:
        meta = doc.metadata or {}
        first_page = doc[0] if len(doc) > 0 else None
        return {
            "filename": pdf_path.name,
            "path": str(pdf_path),
            "size": pdf_path.stat().st_size,
            "pages": total_pages,
            "title": meta.get("title", ""),
            "author": meta.get("author", ""),
            "subject": meta.get("subject", ""),
            "keywords": meta.get("keywords", ""),
            "creator": meta.get("creator", ""),
            "producer": meta.get("producer", ""),
            "width": int(first_page.rect.width) if first_page else 0,
            "height": int(first_page.rect.height) if first_page else 0,
            "is_encrypted": doc.is_encrypted,
        }
    finally:
        doc.close()


def update_pdf_metadata(
    pdf_path: Path,
    metadata: Dict[str, str],
    output_dir: Optional[Path] = None,
) -> Tuple[Path, float]:
    """Updates document metadata fields (title, author, subject, keywords)."""
    valid, _, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot update metadata for '{pdf_path.name}': {err}")

    out_folder = _resolve_out_dir(output_dir)
    target_path = generate_unique_output_path(out_folder, "metadata_updated", "pdf")

    start_time = time.time()
    try:
        with atomic_output_saver(target_path) as temp_dest:
            doc = fitz.open(str(pdf_path))
            try:
                curr_meta = doc.metadata or {}
                for k, v in metadata.items():
                    if k in curr_meta:
                        curr_meta[k] = v
                doc.set_metadata(curr_meta)
                doc.save(str(temp_dest), garbage=3, deflate=True)
            finally:
                doc.close()

        elapsed = time.time() - start_time
        log_info(f"Updated metadata for {pdf_path.name} into {target_path.name} ({elapsed:.2f}s)")
        return target_path, elapsed

    except Exception as exc:
        log_exception(f"Metadata update failed on {pdf_path.name}", exc)
        raise PDFOperationError(f"Metadata update failed: {exc}") from exc


def _write_zip_from_files(file_paths: List[Path], target_zip: Path) -> None:
    """Packs the given files into target_zip atomically without storing parent folders."""
    with atomic_output_saver(target_zip) as temp_zip:
        with zipfile.ZipFile(str(temp_zip), "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp in file_paths:
                zf.write(str(fp), arcname=fp.name)


def export_pages_as_images_zip(
    pdf_path: Path,
    page_order_1based: Optional[List[int]] = None,
    rotations: Optional[Dict[int, int]] = None,
    dpi: int = 150,
    image_format: str = "jpg",
    output_dir: Optional[Path] = None,
) -> Tuple[Path, int, float]:
    """Renders selected pages (with optional order & rotations) into images and packs them into a ZIP.

    Intermediate rendered images live only in a temporary directory and are removed automatically
    after the ZIP archive is finalized inside the date-based output directory.

    Args:
        pdf_path: Path to the source PDF.
        page_order_1based: Ordered list of 1-based page numbers to export. If None, exports all pages.
        rotations: Optional dict mapping 1-based output position index to degrees (90, 180, 270).
        dpi: Rendering resolution (default 150).
        image_format: 'jpg' (default) or 'png'.
        output_dir: Target output directory (defaults to output/DD-MM-YYYY).

    Returns:
        Tuple of (zip_path, rendered_count, elapsed_seconds).
    """
    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        raise PDFOperationError(f"Cannot export images from '{pdf_path.name}': {err}")

    pages_to_render = (
        list(range(1, total_pages + 1))
        if page_order_1based is None
        else list(page_order_1based)
    )
    if not pages_to_render:
        raise PDFOperationError("No pages selected to export as images.")

    for p in pages_to_render:
        if p < 1 or p > total_pages:
            raise PDFOperationError(f"Page {p} is out of bounds for '{pdf_path.name}' (1-{total_pages})")

    fmt = image_format.lower().lstrip(".")
    if fmt in ("jpeg", "jpg"):
        ext = "jpg"
        pix_fmt = "jpeg"
    elif fmt == "png":
        ext = "png"
        pix_fmt = "png"
    else:
        raise PDFOperationError(f"Unsupported image format '{image_format}'. Use 'jpg' or 'png'.")

    out_folder = _resolve_out_dir(output_dir)
    target_zip = generate_unique_output_path(out_folder, f"{pdf_path.stem}_images", "zip")

    start_time = time.time()
    rot_map = rotations or {}
    zoom = dpi / 72.0
    pad_width = max(2, len(str(len(pages_to_render))))

    try:
        with tempfile.TemporaryDirectory(prefix="pdf_img_export_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            rendered_files: List[Path] = []
            doc = fitz.open(str(pdf_path))
            try:
                for idx, page_num in enumerate(pages_to_render, start=1):
                    page = doc.load_page(page_num - 1)
                    rot = rot_map.get(idx) or rot_map.get(str(idx)) or 0
                    mat = fitz.Matrix(zoom, zoom)
                    if rot % 360 != 0:
                        mat = mat.prerotate(rot % 360)
                    pix = page.get_pixmap(matrix=mat, alpha=False)
                    img_name = f"{idx:0{pad_width}d}_page_{page_num}.{ext}"
                    img_file = tmp_path / img_name
                    pix.save(str(img_file), output=pix_fmt)
                    rendered_files.append(img_file)
            finally:
                doc.close()

            _write_zip_from_files(rendered_files, target_zip)

        elapsed = time.time() - start_time
        log_info(
            f"Exported {len(rendered_files)} pages as {ext.upper()} ZIP to {target_zip} ({elapsed:.2f}s)"
        )
        return target_zip, len(rendered_files), elapsed

    except Exception as exc:
        log_exception(f"ZIP image export failed for {pdf_path.name}", exc)
        raise PDFOperationError(f"Image ZIP export failed: {exc}") from exc


def split_pdf_zip(
    pdf_path: Path,
    split_mode: str = "all",
    ranges: Optional[List[List[int]]] = None,
    output_dir: Optional[Path] = None,
) -> Tuple[Path, int, float]:
    """Splits a PDF into separate files inside a temp folder and returns a clean ZIP archive."""
    out_folder = _resolve_out_dir(output_dir)
    target_zip = generate_unique_output_path(out_folder, f"{pdf_path.stem}_split", "zip")

    start_time = time.time()
    try:
        with tempfile.TemporaryDirectory(prefix="pdf_split_") as tmp_dir:
            split_files, _ = split_pdf(
                pdf_path,
                split_mode=split_mode,
                ranges=ranges,
                output_dir=Path(tmp_dir),
            )
            if not split_files:
                raise PDFOperationError("No split PDF files were generated.")
            _write_zip_from_files(split_files, target_zip)

        elapsed = time.time() - start_time
        log_info(f"Split {pdf_path.name} into {len(split_files)} files packed in {target_zip.name} ({elapsed:.2f}s)")
        return target_zip, len(split_files), elapsed

    except Exception as exc:
        log_exception(f"Split ZIP failed for {pdf_path.name}", exc)
        raise PDFOperationError(f"Split ZIP failed: {exc}") from exc


def extract_embedded_images_zip(
    pdf_path: Path,
    output_dir: Optional[Path] = None,
) -> Tuple[Optional[Path], int, float]:
    """Extracts embedded images into a temp folder and packs them into a clean ZIP archive."""
    out_folder = _resolve_out_dir(output_dir)

    start_time = time.time()
    try:
        with tempfile.TemporaryDirectory(prefix="pdf_extract_img_") as tmp_dir:
            extracted_files, _ = extract_embedded_images(pdf_path, output_dir=Path(tmp_dir))
            if not extracted_files:
                return None, 0, time.time() - start_time
            target_zip = generate_unique_output_path(out_folder, f"{pdf_path.stem}_extracted_images", "zip")
            _write_zip_from_files(extracted_files, target_zip)

        elapsed = time.time() - start_time
        log_info(f"Extracted {len(extracted_files)} images into {target_zip.name} ({elapsed:.2f}s)")
        return target_zip, len(extracted_files), elapsed

    except Exception as exc:
        log_exception(f"Extract images ZIP failed for {pdf_path.name}", exc)
        raise PDFOperationError(f"Extract images ZIP failed: {exc}") from exc


