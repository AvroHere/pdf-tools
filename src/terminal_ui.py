"""Rich-based terminal user interface components for PDF Toolkit Pro."""

import os
from pathlib import Path
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from rich.align import Align
from rich.box import DOUBLE, ROUNDED
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

console = Console()


def clear_screen() -> None:
    """Clears the terminal screen across Windows, macOS, and Linux."""
    os.system("cls" if os.name == "nt" else "clear")


def format_file_size(size_bytes: int) -> str:
    """Formats raw bytes into a human-readable size string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def show_banner() -> None:
    """Displays the high-polish application banner."""
    banner_text = Text()
    banner_text.append("PDF TOOLKIT PRO\n", style="bold magenta")
    banner_text.append("Professional PDF Management Suite", style="cyan")

    panel = Panel(
        Align.center(banner_text),
        box=DOUBLE,
        border_style="bright_blue",
        padding=(1, 4),
        title="[bold yellow]v2.0[/bold yellow]",
        title_align="right",
    )
    console.print(panel)


def show_section_header(title: str, subtitle: Optional[str] = None) -> None:
    """Displays a stylized section or menu header."""
    header_text = Text(title.upper(), style="bold bright_cyan")
    if subtitle:
        header_text.append(f"\n{subtitle}", style="dim white")

    panel = Panel(
        header_text,
        box=ROUNDED,
        border_style="cyan",
        padding=(0, 2),
    )
    console.print(panel)


def show_menu(
    title: str,
    options: List[Tuple[str, str]],
    subtitle: Optional[str] = None,
) -> None:
    """Renders a styled menu with numbered options."""
    show_section_header(title, subtitle)
    for key, label in options:
        if key == "0":
            console.print(f"  [bold yellow][{key}][/bold yellow] [dim white]{label}[/dim white]")
        else:
            console.print(f"  [bold cyan][{key}][/bold cyan] {label}")
    console.print()


def show_error(message: str, details: Optional[str] = None) -> None:
    """Displays an error message box."""
    content = Text()
    content.append("✖ ERROR: ", style="bold red")
    content.append(message, style="white")
    if details:
        content.append(f"\nDetails: {details}", style="dim red")
    panel = Panel(content, box=ROUNDED, border_style="red", padding=(0, 2))
    console.print(panel)


def show_warning(message: str) -> None:
    """Displays a warning alert."""
    console.print(f"  [bold yellow]⚠ WARNING:[/bold yellow] [yellow]{message}[/yellow]")


def show_success(message: str) -> None:
    """Displays a success alert."""
    console.print(f"  [bold green]✔ SUCCESS:[/bold green] [green]{message}[/green]")


def show_info(message: str) -> None:
    """Displays an informational message."""
    console.print(f"  [bold cyan]ℹ INFO:[/bold cyan] [white]{message}[/white]")


def show_file_table(
    files_info: List[Dict[str, Any]],
    title: str = "Selected PDF Documents",
) -> None:
    """Displays a rich table of selected PDF files with stats."""
    table = Table(
        title=title,
        box=ROUNDED,
        title_style="bold bright_white",
        header_style="bold cyan",
        show_lines=True,
    )
    table.add_column("#", justify="center", style="bold yellow", width=4)
    table.add_column("Filename", style="bold white")
    table.add_column("Pages", justify="right", style="green", width=8)
    table.add_column("File Size", justify="right", style="cyan", width=10)
    table.add_column("Directory", style="dim", overflow="ellipsis")

    for idx, item in enumerate(files_info, start=1):
        table.add_row(
            str(idx),
            item.get("name", "Unknown"),
            str(item.get("pages", "-")),
            format_file_size(item.get("size", 0)),
            str(item.get("dir", "-")),
        )

    console.print(table)


def show_image_table(
    images_info: List[Dict[str, Any]],
    title: str = "Selected Images to Convert",
) -> None:
    """Displays a rich table of selected image files with stats."""
    table = Table(
        title=title,
        box=ROUNDED,
        title_style="bold bright_white",
        header_style="bold cyan",
        show_lines=True,
    )
    table.add_column("#", justify="center", style="bold yellow", width=4)
    table.add_column("Filename", style="bold white")
    table.add_column("Dimensions", justify="right", style="green", width=14)
    table.add_column("File Size", justify="right", style="cyan", width=10)
    table.add_column("Directory", style="dim", overflow="ellipsis")

    for idx, item in enumerate(images_info, start=1):
        table.add_row(
            str(idx),
            item.get("name", "Unknown"),
            str(item.get("dimensions", "-")),
            format_file_size(item.get("size", 0)),
            str(item.get("dir", "-")),
        )

    console.print(table)


def show_summary_panel(
    title: str,
    key_values: List[Tuple[str, str]],
    border_style: str = "green",
) -> None:
    """Displays a formatted key-value summary box."""
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan", justify="right")
    table.add_column(style="white")

    for key, value in key_values:
        table.add_row(f"{key}:", value)

    panel = Panel(
        table,
        title=f"[bold {border_style}]{title}[/bold {border_style}]",
        box=ROUNDED,
        border_style=border_style,
        padding=(1, 2),
    )
    console.print(panel)


def prompt_choice(
    prompt_str: str,
    valid_choices: Sequence[str],
    default: Optional[str] = None,
) -> str:
    """Safely prompts user for one choice out of valid choices."""
    valid_set = set(str(c).lower() for c in valid_choices)
    while True:
        try:
            choice = Prompt.ask(
                f"[bold cyan]{prompt_str}[/bold cyan]",
                default=default,
                show_default=bool(default),
            ).strip().lower()
            if choice in valid_set:
                return choice
            console.print(
                f"  [yellow]Invalid selection '{choice}'. Valid choices: {', '.join(valid_choices)}[/yellow]"
            )
        except (KeyboardInterrupt, EOFError):
            console.print("\n  [yellow]Input cancelled by user.[/yellow]")
            return "0" if "0" in valid_set else valid_choices[0]


def prompt_text(
    prompt_str: str,
    default: Optional[str] = None,
    allow_empty: bool = False,
) -> str:
    """Prompts user for free-form string input with optional default."""
    while True:
        try:
            val = Prompt.ask(
                f"[bold cyan]{prompt_str}[/bold cyan]",
                default=default if default is not None else "",
                show_default=bool(default),
            ).strip()
            if val or allow_empty:
                return val
            console.print("  [yellow]Input cannot be empty. Please enter a value.[/yellow]")
        except (KeyboardInterrupt, EOFError):
            console.print("\n  [yellow]Input cancelled.[/yellow]")
            return ""


def prompt_confirm(prompt_str: str, default: bool = True) -> bool:
    """Prompts user for a yes/no confirmation."""
    try:
        return Confirm.ask(
            f"[bold yellow]{prompt_str}[/bold yellow]",
            default=default,
        )
    except (KeyboardInterrupt, EOFError):
        return False


def open_in_explorer(folder_path: Union[str, Path]) -> None:
    """Opens a directory in native Windows File Explorer."""
    path = Path(folder_path).resolve()
    if not path.exists():
        show_error(f"Cannot open folder: path does not exist '{path}'")
        return

    try:
        if os.name == "nt":
            os.startfile(str(path))
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
        show_success(f"Opened in Windows Explorer: {path}")
    except Exception as exc:
        show_warning(f"Could not open File Explorer automatically: {exc}")
