"""Comprehensive Automated Test Suite for PDF Toolkit Pro.

Generates synthetic test PDFs with explicit page content markers
(e.g., "Doc A - Page 1") and verifies:
1. Complete PDF merging & page text ordering
2. Selective page extraction and custom order preservation
3. Page removal and relative ordering of remaining pages
4. Output naming and sequence number collision prevention
5. Atomic temporary file handling and failure cleanup
6. Page selection parser validation and edge cases
7. Multi-threaded PDF-to-image rendering
"""

from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile
import sys
from typing import List
import pytest
try:
    import pymupdf as fitz
except ImportError:
    import fitz

# Ensure src/ is in python path
src_dir = Path(__file__).resolve().parent.parent / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from config import OUTPUT_DIR, get_daily_output_dir
from output_naming import atomic_output_saver, generate_unique_output_path
from page_selection import (
    PageParseError,
    format_ordered_pages,
    format_page_ranges,
    parse_page_selection,
)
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


def create_test_pdf(file_path: Path, doc_name: str, page_count: int) -> Path:
    """Helper to generate a test PDF with distinct text on each page."""
    doc = fitz.open()
    for i in range(1, page_count + 1):
        page = doc.new_page(width=595, height=842)  # A4 standard
        text = f"{doc_name} - Page {i}"
        # Insert clearly readable text marker
        page.insert_text(
            fitz.Point(100, 150),
            text,
            fontsize=28,
            color=(0, 0, 0),
        )
    file_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(file_path))
    doc.close()
    return file_path


def extract_page_texts(pdf_path: Path) -> List[str]:
    """Helper to extract text from all pages of a PDF."""
    doc = fitz.open(str(pdf_path))
    texts = [page.get_text().strip() for page in doc]
    doc.close()
    return texts


@pytest.fixture
def temp_workspace():
    """Creates an isolated temporary test directory."""
    temp_dir = Path(tempfile.mkdtemp(prefix="pdf_toolkit_test_"))
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


# =============================================================================
# 1. Complete PDF Merging Tests
# =============================================================================

def test_merge_complete_pdfs(temp_workspace):
    """Test merging multiple complete PDFs into one."""
    pdf_a = create_test_pdf(temp_workspace / "doc_a.pdf", "Doc A", 3)
    pdf_b = create_test_pdf(temp_workspace / "doc_b.pdf", "Doc B", 2)
    pdf_c = create_test_pdf(temp_workspace / "doc_c.pdf", "Doc C", 4)

    out_dir = temp_workspace / "output"
    out_file, total_written, elapsed = merge_complete_pdfs([pdf_a, pdf_b, pdf_c], out_dir)

    assert out_file.exists()
    assert total_written == 9

    texts = extract_page_texts(out_file)
    assert len(texts) == 9
    assert texts[0] == "Doc A - Page 1"
    assert texts[1] == "Doc A - Page 2"
    assert texts[2] == "Doc A - Page 3"
    assert texts[3] == "Doc B - Page 1"
    assert texts[4] == "Doc B - Page 2"
    assert texts[5] == "Doc C - Page 1"
    assert texts[8] == "Doc C - Page 4"

    # Verify source files are completely unchanged
    assert len(extract_page_texts(pdf_a)) == 3
    assert len(extract_page_texts(pdf_b)) == 2
    assert len(extract_page_texts(pdf_c)) == 4


# =============================================================================
# 2. Selective Page Merging Tests
# =============================================================================

def test_merge_selective_pages(temp_workspace):
    """Test extracting exact pages in exact user order from multiple PDFs."""
    # Doc 1: 5 pages, Doc 2: 6 pages, Doc 3: 4 pages
    doc1 = create_test_pdf(temp_workspace / "intro.pdf", "Intro", 5)
    doc2 = create_test_pdf(temp_workspace / "chapter1.pdf", "Ch1", 6)
    doc3 = create_test_pdf(temp_workspace / "conclusion.pdf", "Conc", 4)

    # User specification:
    # From intro: page 4
    # From chapter1: pages 5, 6
    # From conclusion: page 2, page 1 (custom order)
    selections = [
        (doc1, [4]),
        (doc2, [5, 6]),
        (doc3, [2, 1]),
    ]

    out_dir = temp_workspace / "output"
    out_file, total_written, elapsed = merge_selective_pages(selections, out_dir)

    assert out_file.exists()
    assert total_written == 5

    texts = extract_page_texts(out_file)
    assert texts == [
        "Intro - Page 4",
        "Ch1 - Page 5",
        "Ch1 - Page 6",
        "Conc - Page 2",
        "Conc - Page 1",
    ]

    # Verify original source documents remain untouched
    assert len(extract_page_texts(doc1)) == 5
    assert len(extract_page_texts(doc2)) == 6
    assert len(extract_page_texts(doc3)) == 4


# =============================================================================
# 3. Page Removal Tests
# =============================================================================

def test_remove_pdf_pages_single_and_ranges(temp_workspace):
    """Test removing pages from a PDF and verifying remaining page ordering."""
    source_pdf = create_test_pdf(temp_workspace / "textbook.pdf", "Textbook", 10)

    # Remove pages 2, 5, 6, 7, 9
    pages_to_remove = [2, 5, 6, 7, 9]
    out_dir = temp_workspace / "output"

    out_file, removed_cnt, kept_cnt, elapsed = remove_pdf_pages(
        source_pdf, pages_to_remove, out_dir
    )

    assert out_file.exists()
    assert removed_cnt == 5
    assert kept_cnt == 5

    texts = extract_page_texts(out_file)
    expected_texts = [
        "Textbook - Page 1",
        "Textbook - Page 3",
        "Textbook - Page 4",
        "Textbook - Page 8",
        "Textbook - Page 10",
    ]
    assert texts == expected_texts

    # Verify source PDF remains untouched
    assert len(extract_page_texts(source_pdf)) == 10


def test_remove_all_pages_fails_safely(temp_workspace):
    """Test that attempting to remove all pages raises PDFOperationError safely."""
    source_pdf = create_test_pdf(temp_workspace / "small.pdf", "Small", 3)
    out_dir = temp_workspace / "output"

    with pytest.raises(PDFOperationError) as exc_info:
        remove_pdf_pages(source_pdf, [1, 2, 3], out_dir)

    assert "Cannot remove all" in str(exc_info.value)


# =============================================================================
# 4. Output Naming & Collision Safety Tests
# =============================================================================

def test_output_naming_sequence(temp_workspace):
    """Test that output filenames increment sequence within the same minute."""
    fixed_time = datetime(2026, 10, 16, 15, 24, 0)
    out_dir = temp_workspace / "naming_test"

    path1 = generate_unique_output_path(out_dir, "merged", "pdf", timestamp=fixed_time)
    assert path1.name == "merged_15_24_1.pdf"
    path1.touch()

    path2 = generate_unique_output_path(out_dir, "merged", "pdf", timestamp=fixed_time)
    assert path2.name == "merged_15_24_2.pdf"
    path2.touch()

    path3 = generate_unique_output_path(out_dir, "merged", "pdf", timestamp=fixed_time)
    assert path3.name == "merged_15_24_3.pdf"
    path3.touch()

    # Next minute
    next_minute = datetime(2026, 10, 16, 15, 25, 0)
    path_next = generate_unique_output_path(out_dir, "merged", "pdf", timestamp=next_minute)
    assert path_next.name == "merged_15_25_1.pdf"


def test_atomic_output_saver_cleans_up_on_failure(temp_workspace):
    """Test that failure inside atomic_output_saver leaves no partial output file."""
    target_path = temp_workspace / "output" / "test_doc.pdf"

    with pytest.raises(RuntimeError):
        with atomic_output_saver(target_path) as temp_file:
            # Write partial dummy data
            temp_file.write_text("partial corrupted data")
            # Simulate unexpected crash
            raise RuntimeError("Simulated crash during write")

    # Target path must not exist
    assert not target_path.exists()
    # Temp file must also be cleaned up
    remaining_files = list((temp_workspace / "output").glob("*"))
    assert len(remaining_files) == 0


# =============================================================================
# 5. Page Selection Parsing & Validation Tests
# =============================================================================

def test_page_selection_valid_inputs():
    """Test standard valid page selection strings."""
    # Single page
    assert parse_page_selection("4", 10) == [4]

    # Contiguous range
    assert parse_page_selection("5-9", 10) == [5, 6, 7, 8, 9]

    # Mixed commas and ranges
    assert parse_page_selection("1, 4, 6-9, 12", 15) == [1, 4, 6, 7, 8, 9, 12]

    # Empty string allowed returns all
    assert parse_page_selection("", 5, allow_empty=True) == [1, 2, 3, 4, 5]


def test_page_selection_preserve_order():
    """Test that preserve_order retains exact user sequence and removes duplicates."""
    result = parse_page_selection("12, 4, 6-8, 2", 15, preserve_order=True)
    assert result == [12, 4, 6, 7, 8, 2]


def test_page_selection_invalid_inputs():
    """Test that malformed inputs raise PageParseError with clear messages."""
    # Reversed range
    with pytest.raises(PageParseError) as exc:
        parse_page_selection("9-4", 10)
    assert "start page (9) cannot be greater than end page (4)" in str(exc.value)

    # Out of bounds
    with pytest.raises(PageParseError) as exc:
        parse_page_selection("12", 10)
    assert "exceeds total pages (10)" in str(exc.value)

    with pytest.raises(PageParseError) as exc:
        parse_page_selection("0", 10)
    assert "Minimum page is 1" in str(exc.value)

    # Non-numeric
    with pytest.raises(PageParseError) as exc:
        parse_page_selection("abc", 10)
    assert "Invalid page token" in str(exc.value)


def test_format_page_ranges():
    """Test formatting page numbers into human-readable ranges."""
    assert format_page_ranges([1, 2, 3, 5, 7, 8, 9]) == "1-3, 5, 7-9"
    assert format_page_ranges([4]) == "4"
    assert format_ordered_pages([4, 5, 6, 12]) == "Pages 4-6, Page 12"


# =============================================================================
# 6. PDF to Image Conversion Tests
# =============================================================================

def test_convert_pdf_to_images(temp_workspace):
    """Test parallel PDF-to-image conversion."""
    source_pdf = create_test_pdf(temp_workspace / "render_test.pdf", "RenderDoc", 4)
    out_dir = temp_workspace / "images"

    saved_dir, count, elapsed = convert_pdf_to_images(
        source_pdf,
        out_dir,
        selected_pages=[1, 3],
        dpi=100,
        max_workers=2,
    )

    assert count == 2
    assert (out_dir / "1.jpg").exists()
    assert (out_dir / "3.jpg").exists()
    assert not (out_dir / "2.jpg").exists()
    assert not (out_dir / "4.jpg").exists()

    # Check that image files are non-empty
    assert (out_dir / "1.jpg").stat().st_size > 1000
    assert (out_dir / "3.jpg").stat().st_size > 1000


# =============================================================================
# 7. Edge Cases & Robustness Tests
# =============================================================================

def test_validate_corrupt_or_empty_pdf(temp_workspace):
    """Test validation handles 0-byte, corrupt, or non-existent files gracefully."""
    # 0-byte file
    empty_file = temp_workspace / "empty.pdf"
    empty_file.touch()
    valid, count, err = validate_pdf(empty_file)
    assert not valid
    assert "empty" in err.lower()

    # Corrupt file
    corrupt_file = temp_workspace / "corrupt.pdf"
    corrupt_file.write_bytes(b"NOT A REAL PDF FILE CONTENT 123456")
    valid, count, err = validate_pdf(corrupt_file)
    assert not valid
    assert "unable to read" in err.lower()

    # Non-existent file
    ghost_file = temp_workspace / "non_existent.pdf"
    valid, count, err = validate_pdf(ghost_file)
    assert not valid
    assert "does not exist" in err.lower()


def test_merge_same_basename_different_directories(temp_workspace):
    """Test merging files with identical basenames residing in separate folders."""
    dir1 = temp_workspace / "folder1"
    dir2 = temp_workspace / "folder2"
    dir1.mkdir()
    dir2.mkdir()

    pdf1 = create_test_pdf(dir1 / "document.pdf", "Doc 1", 2)
    pdf2 = create_test_pdf(dir2 / "document.pdf", "Doc 2", 3)

    out_dir = temp_workspace / "output"
    out_file, total_written, elapsed = merge_complete_pdfs([pdf1, pdf2], out_dir)

    assert out_file.exists()
    assert total_written == 5
    texts = extract_page_texts(out_file)
    assert texts == [
        "Doc 1 - Page 1",
        "Doc 1 - Page 2",
        "Doc 2 - Page 1",
        "Doc 2 - Page 2",
        "Doc 2 - Page 3",
    ]


def test_selective_extract_single_page(temp_workspace):
    """Test that extracting a single page (e.g., page 4) extracts only that page."""
    source_pdf = create_test_pdf(temp_workspace / "doc.pdf", "Doc", 10)
    out_dir = temp_workspace / "output"

    out_file, total_written, elapsed = merge_selective_pages([(source_pdf, [4])], out_dir)
    assert total_written == 1
    texts = extract_page_texts(out_file)
    assert texts == ["Doc - Page 4"]


# =============================================================================
# 8. Convert Images to PDF Tests
# =============================================================================

def create_test_image(file_path: Path, width: int = 120, height: int = 80) -> Path:
    """Helper to generate a valid test image file."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    pix = fitz.Pixmap(fitz.csRGB, (0, 0, width, height), False)
    # Fill with a dummy byte pattern
    pix.clear_with(0xAA)
    pix.save(str(file_path))
    return file_path


def test_convert_images_to_pdf_success(temp_workspace):
    """Test converting multiple images into a single PDF."""
    img1 = create_test_image(temp_workspace / "img1.png", 100, 150)
    img2 = create_test_image(temp_workspace / "img2.jpg", 200, 100)
    img3 = create_test_image(temp_workspace / "img3.png", 80, 80)

    out_dir = temp_workspace / "output"
    out_file, total_written, elapsed = convert_images_to_pdf(
        [img1, img2, img3],
        output_dir=out_dir,
    )

    assert out_file.exists()
    assert total_written == 3

    # Inspect resulting PDF
    doc = fitz.open(str(out_file))
    assert len(doc) == 3
    doc.close()

    # Verify original source images are untouched
    assert img1.exists()
    assert img2.exists()
    assert img3.exists()


def test_convert_images_to_pdf_invalid_image(temp_workspace):
    """Test that attempting to convert an empty or corrupt image fails safely."""
    img1 = create_test_image(temp_workspace / "valid.png", 100, 100)
    corrupt = temp_workspace / "corrupt.png"
    corrupt.write_bytes(b"NOT A REAL IMAGE DATA")

    out_dir = temp_workspace / "output"
    with pytest.raises(PDFOperationError) as exc_info:
        convert_images_to_pdf([img1, corrupt], output_dir=out_dir)

    assert "is invalid" in str(exc_info.value)
    # Verify no partial output remains
    assert len(list(out_dir.glob("*.pdf"))) == 0


def test_convert_images_to_pdf_empty_list(temp_workspace):
    """Test converting with an empty image list raises PDFOperationError."""
    out_dir = temp_workspace / "output"
    with pytest.raises(PDFOperationError) as exc_info:
        convert_images_to_pdf([], output_dir=out_dir)
    assert "No images provided" in str(exc_info.value)


# =============================================================================
# 9. Extended Modern GUI Operations Tests
# =============================================================================

def test_reorder_and_filter_pages(temp_workspace):
    """Test reordering pages and applying rotation."""
    doc = create_test_pdf(temp_workspace / "sample.pdf", "Sample", 5)
    out_dir = temp_workspace / "output"

    out_file, count, elapsed = reorder_and_filter_pages(
        doc,
        page_order_1based=[4, 2, 5],
        rotations={1: 90},  # first output page (originally pg 4) rotated 90 deg
        output_dir=out_dir,
    )

    assert out_file.exists()
    assert count == 3
    texts = extract_page_texts(out_file)
    assert texts == ["Sample - Page 4", "Sample - Page 2", "Sample - Page 5"]

    doc_res = fitz.open(str(out_file))
    assert doc_res[0].rotation == 90
    assert doc_res[1].rotation == 0
    doc_res.close()


def test_dual_pane_merge(temp_workspace):
    """Test merging selected pages from two distinct PDFs side-by-side."""
    doc_left = create_test_pdf(temp_workspace / "left.pdf", "Left", 4)
    doc_right = create_test_pdf(temp_workspace / "right.pdf", "Right", 4)
    out_dir = temp_workspace / "output"

    selections = [
        (doc_left, [1, 3], None),
        (doc_right, [2, 4], None),
    ]

    out_file, count, elapsed = dual_pane_merge(selections, output_dir=out_dir)
    assert out_file.exists()
    assert count == 4
    texts = extract_page_texts(out_file)
    assert texts == [
        "Left - Page 1",
        "Left - Page 3",
        "Right - Page 2",
        "Right - Page 4",
    ]


def test_compress_pdf(temp_workspace):
    """Test compressing a PDF document."""
    doc = create_test_pdf(temp_workspace / "doc_compress.pdf", "CompressDoc", 8)
    out_dir = temp_workspace / "output"

    out_file, orig_sz, new_sz, elapsed = compress_pdf(doc, level="medium", output_dir=out_dir)
    assert out_file.exists()
    assert new_sz > 0


def test_split_pdf_all_and_ranges(temp_workspace):
    """Test splitting PDF into separate files."""
    doc = create_test_pdf(temp_workspace / "doc_split.pdf", "SplitDoc", 4)
    out_dir = temp_workspace / "output"

    # Split all
    files_all, _ = split_pdf(doc, split_mode="all", output_dir=out_dir / "all")
    assert len(files_all) == 4
    for idx, f in enumerate(files_all, start=1):
        texts = extract_page_texts(f)
        assert texts == [f"SplitDoc - Page {idx}"]

    # Split ranges: [[1, 2], [3, 4]]
    files_rng, _ = split_pdf(doc, split_mode="ranges", ranges=[[1, 2], [3, 4]], output_dir=out_dir / "ranges")
    assert len(files_rng) == 2
    assert len(extract_page_texts(files_rng[0])) == 2
    assert len(extract_page_texts(files_rng[1])) == 2


def test_protect_and_unlock_pdf(temp_workspace):
    """Test AES-256 encryption and subsequent unlocking."""
    doc = create_test_pdf(temp_workspace / "doc_secret.pdf", "Secret", 3)
    out_dir = temp_workspace / "output"
    password = "MySecurePassword123!"

    # Protect
    protected_file, _ = protect_pdf(doc, password, output_dir=out_dir)
    assert protected_file.exists()

    # Verify protected file is encrypted
    chk_doc = fitz.open(str(protected_file))
    assert chk_doc.is_encrypted
    assert chk_doc.needs_pass
    chk_doc.close()

    # Unlock
    unlocked_file, _ = unlock_pdf(protected_file, password, output_dir=out_dir)
    assert unlocked_file.exists()

    # Verify unlocked file can be read freely
    texts = extract_page_texts(unlocked_file)
    assert len(texts) == 3
    assert texts[0] == "Secret - Page 1"


def test_add_watermark_and_page_numbers(temp_workspace):
    """Test stamping watermark and page numbers onto PDF pages."""
    doc = create_test_pdf(temp_workspace / "doc_stamp.pdf", "StampDoc", 3)
    out_dir = temp_workspace / "output"

    # Watermark
    wm_file, _ = add_watermark(doc, text="CONFIDENTIAL", output_dir=out_dir)
    assert wm_file.exists()

    # Page Numbers
    pn_file, _ = add_page_numbers(
        wm_file,
        position="bottom-center",
        format_pattern="Page {n} of {total}",
        output_dir=out_dir,
    )
    assert pn_file.exists()

    res_doc = fitz.open(str(pn_file))
    assert len(res_doc) == 3
    res_doc.close()


def test_convert_to_grayscale(temp_workspace):
    """Test converting a PDF to grayscale."""
    doc = create_test_pdf(temp_workspace / "doc_color.pdf", "ColorDoc", 2)
    out_dir = temp_workspace / "output"

    gray_file, _ = convert_to_grayscale(doc, dpi=100, output_dir=out_dir)
    assert gray_file.exists()
    res_doc = fitz.open(str(gray_file))
    assert len(res_doc) == 2
    res_doc.close()


def test_insert_blank_page(temp_workspace):
    """Test inserting a blank page into a document."""
    doc = create_test_pdf(temp_workspace / "doc_blank.pdf", "Doc", 2)
    out_dir = temp_workspace / "output"

    out_file, _ = insert_blank_page(doc, after_page_1based=1, output_dir=out_dir)
    assert out_file.exists()
    texts = extract_page_texts(out_file)
    assert len(texts) == 3
    assert texts[0] == "Doc - Page 1"
    assert texts[1] == ""  # Blank page
    assert texts[2] == "Doc - Page 2"


def test_extract_text_and_embedded_images(temp_workspace):
    """Test text and image extraction."""
    doc = create_test_pdf(temp_workspace / "doc_extract.pdf", "ExtractMe", 2)
    out_dir = temp_workspace / "output"

    # Extract text
    text = extract_pdf_text(doc)
    assert "ExtractMe - Page 1" in text
    assert "ExtractMe - Page 2" in text

    # Extract images
    images, _ = extract_embedded_images(doc, output_dir=out_dir)
    assert isinstance(images, list)


def test_render_page_thumbnail(temp_workspace):
    """Test real-time JPEG thumbnail rendering."""
    doc = create_test_pdf(temp_workspace / "doc_thumb.pdf", "ThumbDoc", 2)
    thumb_bytes = render_page_thumbnail(doc, page_1based=1, max_size=200)
    assert isinstance(thumb_bytes, bytes)
    assert len(thumb_bytes) > 200
    # Verify JPEG header bytes (0xFF, 0xD8)
    assert thumb_bytes[:2] == b"\xff\xd8"


# =============================================================================
# 10. Daily Date-Folder & Direct Image/ZIP Export Tests
# =============================================================================

def test_daily_output_dir_structure(temp_workspace):
    """Test that outputs are grouped into DD-MM-YYYY folders per date."""
    day2 = datetime(2026, 12, 2, 10, 0, 0)
    day3 = datetime(2026, 12, 3, 14, 30, 0)

    dir_day2 = get_daily_output_dir(target_date=day2, base_dir=temp_workspace)
    dir_day3 = get_daily_output_dir(target_date=day3, base_dir=temp_workspace)

    assert dir_day2.exists() and dir_day2.name == "02-12-2026"
    assert dir_day3.exists() and dir_day3.name == "03-12-2026"


def test_export_selected_pages_as_images_zip(temp_workspace):
    """Test exporting only selected pages directly as JPG/PNG images inside a ZIP."""
    import zipfile

    doc = create_test_pdf(temp_workspace / "selective_img.pdf", "ImgDoc", 5)
    out_dir = get_daily_output_dir(target_date=datetime(2026, 12, 2), base_dir=temp_workspace)

    # Select pages 4 and 2 in custom order with rotation on first selected page
    zip_path, count, _ = export_pages_as_images_zip(
        doc,
        page_order_1based=[4, 2],
        rotations={1: 90},
        dpi=120,
        image_format="jpg",
        output_dir=out_dir,
    )

    assert zip_path.exists()
    assert zip_path.parent == out_dir
    assert zip_path.suffix == ".zip"
    assert count == 2

    # Ensure no leftover uncompressed folders or extra files exist in out_dir
    entries = list(out_dir.iterdir())
    assert entries == [zip_path]

    with zipfile.ZipFile(str(zip_path), "r") as zf:
        names = zf.namelist()
        assert names == ["01_page_4.jpg", "02_page_2.jpg"]
        for name in names:
            assert len(zf.read(name)) > 500


def test_split_pdf_zip_and_extract_images_zip(temp_workspace):
    """Test split_pdf_zip and extract_embedded_images_zip leave only clean ZIPs."""
    import zipfile

    # Create a PDF containing an embedded image
    img = create_test_image(temp_workspace / "embed.png", 100, 100)
    pdf_with_img, _, _ = convert_images_to_pdf([img], output_dir=temp_workspace)

    out_dir = temp_workspace / "zip_out"
    split_zip, split_count, _ = split_pdf_zip(
        create_test_pdf(temp_workspace / "multi.pdf", "Multi", 3),
        split_mode="all",
        output_dir=out_dir,
    )
    assert split_zip.exists() and split_count == 3
    with zipfile.ZipFile(str(split_zip), "r") as zf:
        assert len(zf.namelist()) == 3

    img_zip, img_count, _ = extract_embedded_images_zip(pdf_with_img, output_dir=out_dir)
    assert img_zip is not None and img_zip.exists() and img_count >= 1
    with zipfile.ZipFile(str(img_zip), "r") as zf:
        assert len(zf.namelist()) == img_count

    # Verify only the 2 zip files exist in out_dir (no loose temp folders)
    assert {p.name for p in out_dir.iterdir()} == {split_zip.name, img_zip.name}


def test_default_output_dir_is_documents_pdftoolkitpro():
    """Verify default OUTPUT_DIR points to Documents/PDFToolkitPro."""
    assert OUTPUT_DIR.name == "PDFToolkitPro"
    assert OUTPUT_DIR.parent.name == "Documents"




