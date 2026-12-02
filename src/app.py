"""PDF Toolkit Pro - Core Application & Workflows.

Streamlined, menu-driven PDF management:
- Direct File Explorer file selection (no intermediate prompt)
- Automatic saving to root 'output/' folder (never asks for destination)
- Dedicated single-click menu items for Complete Merge and Selective Merge
- Safe parallel processing and collision-safe naming
"""

from datetime import datetime
import os
from pathlib import Path
import sys
import time
from typing import List, Optional, Tuple

from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from config import OUTPUT_DIR, ROOT_DIR, get_daily_output_dir
from file_dialogs import (
    list_images_in_directory,
    list_pdfs_in_directory,
    select_multiple_images,
    select_multiple_pdfs,
    select_single_pdf,
)
from logger import log_exception, log_info
from page_selection import (
    PageParseError,
    format_ordered_pages,
    format_page_ranges,
    parse_page_selection,
)
from pdf_operations import (
    PDFOperationError,
    convert_images_to_pdf,
    convert_pdf_to_images,
    merge_complete_pdfs,
    merge_selective_pages,
    remove_pdf_pages,
    validate_image,
    validate_pdf,
)
import terminal_ui as ui
from terminal_ui import console


# -----------------------------------------------------------------------------
# Direct File Selection (Opens Explorer directly; fallback only on cancel)
# -----------------------------------------------------------------------------

def pick_single_pdf(title: str = "Select a PDF File") -> Optional[Path]:
    """Opens File Explorer directly; offers paste fallback if cancelled."""
    ui.console.print(f"  [dim]Opening Windows File Explorer to select PDF...[/dim]")
    chosen = select_single_pdf(title=title, initial_dir=ROOT_DIR)
    if chosen:
        return chosen

    # Graceful fallback if user cancelled or dialog failed
    ui.show_warning("No file selected via Explorer dialog.")
    fallback = ui.prompt_text(
        "Paste PDF file path or drag & drop (or press Enter to cancel)",
        allow_empty=True,
    )
    if fallback:
        p = Path(fallback.strip().strip('"').strip("'")).resolve()
        if p.is_file() and p.suffix.lower() == ".pdf":
            return p
        ui.show_error(f"Invalid path: '{fallback}' is not a valid .pdf file.")
    return None


def pick_multiple_pdfs(title: str = "Select PDF Files") -> List[Path]:
    """Opens File Explorer directly to pick multiple PDFs (Hold Ctrl/Shift)."""
    ui.console.print(f"  [dim]Opening Windows File Explorer (Hold Ctrl or Shift to select multiple)...[/dim]")
    files = select_multiple_pdfs(title=title, initial_dir=ROOT_DIR)
    if files:
        return files

    # Graceful fallback
    ui.show_warning("No files selected via Explorer dialog.")
    local_pdfs = list_pdfs_in_directory(ROOT_DIR)
    if local_pdfs:
        if ui.prompt_confirm(f"Use all {len(local_pdfs)} PDFs found in root folder?", default=False):
            return local_pdfs

    return []


def pick_multiple_images(title: str = "Select Images to Convert (In Order)") -> List[Path]:
    """Opens File Explorer directly to pick multiple images (Hold Ctrl/Shift)."""
    ui.console.print(f"  [dim]Opening Windows File Explorer (Hold Ctrl or Shift to select multiple images)...[/dim]")
    files = select_multiple_images(title=title, initial_dir=ROOT_DIR)
    if files:
        return files

    # Graceful fallback
    ui.show_warning("No files selected via Explorer dialog.")
    local_images = list_images_in_directory(ROOT_DIR)
    if local_images:
        if ui.prompt_confirm(f"Use all {len(local_images)} images found in root folder?", default=False):
            return local_images

    return []



# -----------------------------------------------------------------------------
# 1. Merge Complete PDF Files
# -----------------------------------------------------------------------------

def workflow_merge_complete() -> None:
    """Merges multiple complete PDF files directly into root output folder."""
    ui.show_section_header("Merge Complete PDF Files", "Combine multiple PDF documents into one")

    files = pick_multiple_pdfs(title="Select PDF Files to Merge (In Order)")
    if not files:
        ui.show_info("Operation cancelled. Returning to main menu.")
        return

    # Validate each file and gather page counts
    files_info = []
    total_pages = 0
    has_error = False

    for p in files:
        valid, count, err = validate_pdf(p)
        if not valid:
            ui.show_error(f"Cannot process '{p.name}'", err)
            has_error = True
        else:
            total_pages += count
            files_info.append({
                "name": p.name,
                "pages": count,
                "size": p.stat().st_size if p.exists() else 0,
                "dir": str(p.parent),
                "path": p,
            })

    if has_error:
        if not ui.prompt_confirm("Proceed without problematic files?", default=False):
            ui.show_info("Merge cancelled.")
            return

    if len(files_info) < 2:
        ui.show_warning("At least 2 valid PDF files are required to perform a merge.")
        return

    daily_dir = get_daily_output_dir()
    # Display confirmed order and statistics
    ui.console.print()
    ui.show_file_table(files_info, title="Merge Order & Document Summary")
    ui.console.print(f"  [bold]Total files to merge:[/bold] [cyan]{len(files_info)}[/cyan]")
    ui.console.print(f"  [bold]Total output pages:[/bold]   [green]{total_pages}[/green]")
    ui.console.print(f"  [bold]Saving directly to:[/bold]   [cyan]{daily_dir}[/cyan]\n")

    valid_paths = [item["path"] for item in files_info]

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Merging files...", total=len(valid_paths))

        def on_step(idx, total, fname):
            progress.update(task, completed=idx, description=f"[cyan]Adding [bold]{fname}[/bold]...")

        try:
            out_file, total_written, elapsed = merge_complete_pdfs(
                valid_paths,
                output_dir=daily_dir,
                progress_callback=on_step,
            )
        except PDFOperationError as err:
            ui.show_error("Merge operation failed.", str(err))
            return

    # Completion Report
    ui.console.print()
    ui.show_summary_panel(
        "MERGE COMPLETED SUCCESSFULLY",
        [
            ("Output File", f"[bold green]{out_file.name}[/bold green]"),
            ("Source Files", str(len(valid_paths))),
            ("Total Output Pages", str(total_written)),
            ("Elapsed Time", f"{elapsed:.2f} seconds"),
            ("Original Files", "[green]Preserved untouched[/green]"),
            ("Saved In", str(out_file)),
        ],
        border_style="green",
    )

    if ui.prompt_confirm("Open output folder in Windows File Explorer?", default=True):
        ui.open_in_explorer(daily_dir)


# -----------------------------------------------------------------------------
# 2. Merge Specific Pages from Multiple PDFs
# -----------------------------------------------------------------------------

def workflow_merge_selective() -> None:
    """Extracts specific pages from multiple PDFs and merges them in exact sequence."""
    ui.show_section_header(
        "Merge Specific Pages from Multiple PDFs",
        "Extract chosen pages and merge them into one PDF in your exact order",
    )

    files = pick_multiple_pdfs(title="Select Source PDFs in Desired Order")
    if not files:
        ui.show_info("Operation cancelled. Returning to main menu.")
        return

    valid_files: List[Tuple[Path, int]] = []
    for p in files:
        valid, count, err = validate_pdf(p)
        if valid:
            valid_files.append((p, count))
        else:
            ui.show_error(f"Skipping invalid file '{p.name}'", err)

    if not valid_files:
        ui.show_warning("No readable PDF files selected.")
        return

    # Page selection for each file
    file_selections: List[Tuple[Path, List[int]]] = []

    for idx, (p, total_pg) in enumerate(valid_files, start=1):
        while True:
            ui.console.print(f"\n[bold magenta]SOURCE FILE {idx} OF {len(valid_files)}[/bold magenta]")
            ui.console.print(f"  [bold]Filename:[/bold]    [white]{p.name}[/white]")
            ui.console.print(f"  [bold]Total Pages:[/bold] [green]{total_pg}[/green]")
            ui.console.print("  [dim]Examples: '4' (single), '5-9' (range), '1, 4, 6-9, 12' (mixed)[/dim]")

            page_str = ui.prompt_text(f"Enter pages to extract from '{p.name}' (or '0' to cancel)")
            if page_str == "0":
                ui.show_info("Operation cancelled.")
                return

            try:
                selected_pages = parse_page_selection(
                    page_str,
                    total_pages=total_pg,
                    preserve_order=True,
                    allow_empty=False,
                )
                formatted = format_ordered_pages(selected_pages)
                ui.show_success(f"Selected {len(selected_pages)} pages from '{p.name}': {formatted}")
                file_selections.append((p, selected_pages))
                break
            except PageParseError as parse_err:
                ui.show_error(f"Invalid page input for '{p.name}'", str(parse_err))

    # Review Plan
    total_extracted = sum(len(pgs) for _, pgs in file_selections)
    ui.console.print("\n[bold bright_white]MERGE PLAN PREVIEW[/bold bright_white]")
    for i, (p, pgs) in enumerate(file_selections, start=1):
        ui.console.print(
            f"  [bold cyan][{i}][/bold cyan] {p.name:<25} →  [green]{format_ordered_pages(pgs)}[/green] "
            f"([dim]{len(pgs)} pages[/dim])"
        )
    daily_dir = get_daily_output_dir()
    ui.console.print(f"\n  [bold]Total source documents:[/bold] [cyan]{len(file_selections)}[/cyan]")
    ui.console.print(f"  [bold]Total output pages:[/bold]     [bold green]{total_extracted}[/bold green]")
    ui.console.print(f"  [bold]Saving directly to:[/bold]     [cyan]{daily_dir}[/cyan]\n")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Extracting pages...", total=len(file_selections))

        def on_step(idx, total, details):
            progress.update(task, completed=idx, description=f"[cyan]Processing [bold]{details}[/bold]...")

        try:
            out_file, total_written, elapsed = merge_selective_pages(
                file_selections,
                output_dir=daily_dir,
                progress_callback=on_step,
            )
        except PDFOperationError as err:
            ui.show_error("Selective merge failed.", str(err))
            return

    # Completion Report
    ui.console.print()
    ui.show_summary_panel(
        "SELECTIVE MERGE COMPLETED SUCCESSFULLY",
        [
            ("Output File", f"[bold green]{out_file.name}[/bold green]"),
            ("Source Documents", str(len(file_selections))),
            ("Extracted Pages", str(total_written)),
            ("Elapsed Time", f"{elapsed:.2f} seconds"),
            ("Original Files", "[green]Preserved untouched[/green]"),
            ("Saved In", str(out_file)),
        ],
        border_style="green",
    )

    if ui.prompt_confirm("Open output folder in Windows File Explorer?", default=True):
        ui.open_in_explorer(daily_dir)


# -----------------------------------------------------------------------------
# 3. Remove Specific Pages from a PDF
# -----------------------------------------------------------------------------

def workflow_remove_pages() -> None:
    """Removes selected pages from a PDF and saves remaining pages directly to root output."""
    ui.show_section_header(
        "Remove Specific Pages from a PDF",
        "Create a clean copy with unwanted pages excluded, keeping all others in order",
    )

    pdf_path = pick_single_pdf(title="Select PDF Document to Remove Pages From")
    if not pdf_path:
        ui.show_info("Operation cancelled. Returning to main menu.")
        return

    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        ui.show_error(f"Cannot read '{pdf_path.name}'", err)
        return

    file_size = pdf_path.stat().st_size
    ui.console.print(f"\n[bold]Selected Document:[/bold] [cyan]{pdf_path.name}[/cyan]")
    ui.console.print(f"  [bold]Total Pages:[/bold] [green]{total_pages}[/green]")
    ui.console.print(f"  [bold]File Size:[/bold]   [cyan]{ui.format_file_size(file_size)}[/cyan]\n")

    pages_to_remove: List[int] = []
    while True:
        ui.console.print("[bold]Enter the pages you want to remove.[/bold]")
        ui.console.print("  [dim]Examples: '5' (single), '5-7' (range), '5-7, 10, 11-12' (multiple)[/dim]")

        remove_str = ui.prompt_text("Page selection (or '0' to cancel)")
        if remove_str == "0":
            ui.show_info("Removal cancelled.")
            return

        try:
            pages_to_remove = parse_page_selection(
                remove_str,
                total_pages=total_pages,
                preserve_order=False,
                allow_empty=False,
            )

            if len(pages_to_remove) >= total_pages:
                ui.show_warning(
                    f"You selected all {total_pages} pages for removal. The resulting PDF would be empty!"
                )
                continue

            break
        except PageParseError as err:
            ui.show_error("Invalid page range specified.", str(err))

    daily_dir = get_daily_output_dir()
    remaining_count = total_pages - len(pages_to_remove)
    formatted_removal = format_page_ranges(pages_to_remove)

    ui.console.print()
    ui.show_summary_panel(
        "REMOVAL SUMMARY",
        [
            ("Original Document", pdf_path.name),
            ("Original Pages", str(total_pages)),
            ("Pages to Remove", f"[bold red]{len(pages_to_remove)}[/bold red] ({formatted_removal})"),
            ("Remaining Pages", f"[bold green]{remaining_count}[/bold green]"),
            ("Saving Directly To", str(daily_dir)),
        ],
        border_style="yellow",
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Writing remaining pages...", total=remaining_count)

        def on_step(written, total):
            progress.update(task, completed=written)

        try:
            out_file, removed_cnt, kept_cnt, elapsed = remove_pdf_pages(
                pdf_path,
                pages_to_remove,
                output_dir=daily_dir,
                progress_callback=on_step,
            )
        except PDFOperationError as err:
            ui.show_error("Page removal failed.", str(err))
            return

    # Completion Report
    ui.console.print()
    ui.show_summary_panel(
        "PAGE REMOVAL COMPLETED SUCCESSFULLY",
        [
            ("Original Document", pdf_path.name),
            ("New Output File", f"[bold green]{out_file.name}[/bold green]"),
            ("Original Page Count", str(total_pages)),
            ("Pages Removed", str(removed_cnt)),
            ("Pages Preserved", str(kept_cnt)),
            ("Elapsed Time", f"{elapsed:.2f} seconds"),
            ("Original File", "[green]Preserved untouched[/green]"),
            ("Saved In", str(out_file)),
        ],
        border_style="green",
    )

    if ui.prompt_confirm("Open output folder in Windows File Explorer?", default=True):
        ui.open_in_explorer(daily_dir)


# -----------------------------------------------------------------------------
# 4. Convert PDF Pages to JPG Images
# -----------------------------------------------------------------------------

def workflow_convert_images() -> None:
    """Converts PDF pages to JPG images directly into root output folder."""
    ui.show_section_header(
        "Convert PDF Pages to JPG Images",
        "Render PDF pages into high-quality JPEG images with multithreaded acceleration",
    )

    pdf_path = pick_single_pdf(title="Select PDF File to Convert to Images")
    if not pdf_path:
        ui.show_info("Operation cancelled. Returning to main menu.")
        return

    valid, total_pages, err = validate_pdf(pdf_path)
    if not valid:
        ui.show_error(f"Cannot read '{pdf_path.name}'", err)
        return

    ui.console.print(f"\n  [bold]File:[/bold]        [cyan]{pdf_path.name}[/cyan]")
    ui.console.print(f"  [bold]Total Pages:[/bold] [green]{total_pages}[/green]")

    # Page range input
    pages_to_render = None
    while True:
        range_input = ui.prompt_text(
            "Enter page range (e.g. '1-5' or '1,3,5-8' or Press Enter for ALL)",
            allow_empty=True,
        )
        if not range_input:
            pages_to_render = list(range(1, total_pages + 1))
            break
        try:
            pages_to_render = parse_page_selection(
                range_input,
                total_pages=total_pages,
                preserve_order=False,
                allow_empty=True,
            )
            break
        except PageParseError as err:
            ui.show_error("Invalid page range.", str(err))

    # Automatic image folder in today's output/DD-MM-YYYY/
    image_out_dir = get_daily_output_dir() / f"{pdf_path.stem}_images"

    # Quick DPI Selection (default 150)
    ui.console.print("\n[bold]Select Rendering Resolution (DPI):[/bold]")
    ui.console.print("  [bold cyan][1][/bold cyan] 150 DPI (Standard - Fast & clear)")
    ui.console.print("  [bold cyan][2][/bold cyan] 300 DPI (High Resolution - Print quality)")

    dpi_choice = ui.prompt_choice("Select resolution", ["1", "2"], default="1")
    dpi = 150 if dpi_choice == "1" else 300

    cpu_threads = os.cpu_count() or 4
    workers = min(32, cpu_threads + 4)

    ui.console.print(
        f"\n[bold green]⚡ Rendering {len(pages_to_render)} pages directly to {image_out_dir}...[/bold green]"
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Rendering pages...", total=len(pages_to_render))

        def on_step(completed, total):
            progress.update(task, completed=completed)

        try:
            saved_dir, exported_count, elapsed = convert_pdf_to_images(
                pdf_path,
                output_dir=image_out_dir,
                selected_pages=pages_to_render,
                dpi=dpi,
                max_workers=workers,
                progress_callback=on_step,
            )
        except PDFOperationError as err:
            ui.show_error("Image conversion failed.", str(err))
            return

    rate = exported_count / elapsed if elapsed > 0 else 0

    # Completion Report
    ui.console.print()
    ui.show_summary_panel(
        "IMAGE CONVERSION COMPLETED SUCCESSFULLY",
        [
            ("Source Document", pdf_path.name),
            ("Images Generated", f"[bold green]{exported_count}[/bold green] pages (.jpg)"),
            ("Resolution", f"{dpi} DPI"),
            ("Elapsed Time", f"{elapsed:.2f} seconds ({rate:.1f} pages/sec)"),
            ("Saved In Folder", str(saved_dir)),
        ],
        border_style="green",
    )

    if ui.prompt_confirm("Open output folder in Windows File Explorer?", default=True):
        ui.open_in_explorer(saved_dir)


# -----------------------------------------------------------------------------
# 5. Convert Images to PDF
# -----------------------------------------------------------------------------

def workflow_convert_images_to_pdf() -> None:
    """Converts selected images into a single PDF directly into root output folder."""
    ui.show_section_header(
        "Convert Images to PDF",
        "Combine one or more images into a single PDF document in your exact order",
    )

    files = pick_multiple_images(title="Select Images to Convert (In Order)")
    if not files:
        ui.show_info("Operation cancelled. Returning to main menu.")
        return

    images_info = []
    has_error = False

    for p in files:
        valid, width, height, err = validate_image(p)
        if not valid:
            ui.show_error(f"Cannot process '{p.name}'", err)
            has_error = True
        else:
            images_info.append({
                "name": p.name,
                "dimensions": f"{width}x{height} pt",
                "size": p.stat().st_size if p.exists() else 0,
                "dir": str(p.parent),
                "path": p,
            })

    if has_error:
        if not ui.prompt_confirm("Proceed without problematic files?", default=False):
            ui.show_info("Conversion cancelled.")
            return

    if not images_info:
        ui.show_warning("No valid image files selected.")
        return

    daily_dir = get_daily_output_dir()
    ui.console.print()
    ui.show_image_table(images_info, title="Image Sequence & File Summary")
    ui.console.print(f"  [bold]Total images to convert:[/bold] [cyan]{len(images_info)}[/cyan]")
    ui.console.print(f"  [bold]Saving directly to:[/bold]      [cyan]{daily_dir}[/cyan]\n")

    if not ui.prompt_confirm("Proceed with conversion?", default=True):
        ui.show_info("Conversion cancelled by user.")
        return

    valid_paths = [item["path"] for item in images_info]

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("[cyan]Converting images...", total=len(valid_paths))

        def on_step(idx, total, fname):
            progress.update(task, completed=idx, description=f"[cyan]Adding [bold]{fname}[/bold]...")

        try:
            out_file, total_written, elapsed = convert_images_to_pdf(
                valid_paths,
                output_dir=daily_dir,
                progress_callback=on_step,
            )
        except PDFOperationError as err:
            ui.show_error("Image to PDF conversion failed.", str(err))
            return

    # Completion Report
    ui.console.print()
    ui.show_summary_panel(
        "IMAGES TO PDF COMPLETED SUCCESSFULLY",
        [
            ("Output File", f"[bold green]{out_file.name}[/bold green]"),
            ("Images Converted", str(len(valid_paths))),
            ("Total PDF Pages", str(total_written)),
            ("Elapsed Time", f"{elapsed:.2f} seconds"),
            ("Original Images", "[green]Preserved untouched[/green]"),
            ("Saved In", str(out_file)),
        ],
        border_style="green",
    )

    if ui.prompt_confirm("Open output folder in Windows File Explorer?", default=True):
        ui.open_in_explorer(daily_dir)


# -----------------------------------------------------------------------------
# Main Application Loop
# -----------------------------------------------------------------------------

def main() -> None:
    """Streamlined Main Menu with single-click options."""
    while True:
        ui.clear_screen()
        ui.show_banner()

        menu_options = [
            ("1", "Merge Complete PDF Files"),
            ("2", "Merge Specific Pages from Multiple PDFs"),
            ("3", "Remove Specific Pages from a PDF"),
            ("4", "Convert PDF Pages to JPG Images"),
            ("5", "Convert Images to PDF"),
            ("0", "Exit Application"),
        ]

        daily_dir = get_daily_output_dir()
        ui.show_menu("Main Menu", menu_options, subtitle=f"Outputs saved to: {daily_dir}")

        choice = ui.prompt_choice("Select an option", ["1", "2", "3", "4", "5", "0"], default="1")

        if choice == "1":
            workflow_merge_complete()
        elif choice == "2":
            workflow_merge_selective()
        elif choice == "3":
            workflow_remove_pages()
        elif choice == "4":
            workflow_convert_images()
        elif choice == "5":
            workflow_convert_images_to_pdf()
        elif choice == "0":
            ui.console.print("\n[bold cyan]Thank you for using PDF Toolkit Pro. Goodbye![/bold cyan]\n")
            sys.exit(0)



if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        ui.console.print("\n\n[yellow]Program exited cleanly.[/yellow]\n")
        sys.exit(0)
    except Exception as unhandled_err:
        log_exception("Unhandled top-level exception in app.py", unhandled_err)
        ui.show_error(
            "An unexpected error occurred.",
            f"{unhandled_err}\nDetailed traceback has been written to logs/pdf_toolkit.log",
        )
        sys.exit(1)
