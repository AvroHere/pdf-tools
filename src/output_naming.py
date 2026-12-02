"""Collision-safe output naming and atomic file management for PDF Toolkit Pro.

Generates filenames according to:
    {operation}_{HH}_{MM}_{N}.{ext}
e.g.:
    merged_15_24_1.pdf
    merged_15_24_2.pdf
    removed_15_24_1.pdf

Guarantees:
- Never overwrites existing files.
- Atomic file finalization via temporary files.
- Safe cleanup of incomplete files on error.
- Never modifies or deletes original source files.
"""

from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
from typing import Generator, Optional
import uuid

from config import OUTPUT_DIR, get_daily_output_dir
from logger import log_exception, log_info


def generate_unique_output_path(
    output_dir: Optional[Path] = None,
    operation: str = "output",
    extension: str = "pdf",
    timestamp: Optional[datetime] = None,
) -> Path:
    """Finds the next non-colliding output file path in the target directory.

    Pattern: {operation}_{HH}_{MM}_{N}.{ext}
    Sequence N starts at 1 and increments if the target already exists.

    Args:
        output_dir: Target directory (defaults to root/output/DD-MM-YYYY).
        operation: Operation descriptor (e.g., 'merged', 'removed').
        extension: File extension without leading dot (default 'pdf').
        timestamp: Optional datetime; defaults to datetime.now().

    Returns:
        Path object pointing to the unique filename.
    """
    if timestamp is None:
        timestamp = datetime.now()

    if output_dir is None:
        target_dir = get_daily_output_dir(target_date=timestamp)
    else:
        target_dir = Path(output_dir).resolve()

    target_dir.mkdir(parents=True, exist_ok=True)

    time_str = timestamp.strftime("%H_%M")
    ext = extension.lstrip(".")

    seq = 1
    while True:
        candidate_name = f"{operation}_{time_str}_{seq}.{ext}"
        candidate_path = target_dir / candidate_name
        if not candidate_path.exists():
            return candidate_path
        seq += 1


@contextmanager
def atomic_output_saver(
    target_path: Path,
) -> Generator[Path, None, None]:
    """Context manager for safe, atomic file writing.

    Yields a temporary file path located in the same directory as target_path.
    If the context block exits without error, atomically renames the temp file
    to target_path.
    If an error occurs, cleanly deletes the temp file without touching any
    other file.
    """
    target_path = Path(target_path).resolve()
    target_dir = target_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    if target_path.exists():
        raise FileExistsError(f"Target file already exists: {target_path}")

    unique_id = uuid.uuid4().hex[:8]
    temp_name = f".{target_path.stem}.{unique_id}.tmp"
    temp_path = target_dir / temp_name

    try:
        log_info(f"Writing to temporary file: {temp_path}")
        yield temp_path

        if temp_path.exists():
            os.replace(temp_path, target_path)
            log_info(f"Atomically finalized output: {target_path}")
        else:
            raise FileNotFoundError(
                f"Temporary file was not created: {temp_path}"
            )

    except Exception as exc:
        log_exception(f"Operation failed while writing to {temp_path}", exc)
        if temp_path.exists():
            try:
                temp_path.unlink()
                log_info(f"Cleaned up temporary file: {temp_path}")
            except OSError as cleanup_err:
                log_exception(f"Failed to cleanup temp file {temp_path}", cleanup_err)
        raise
