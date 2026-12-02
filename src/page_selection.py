"""Page selection parsing, validation, and formatting for PDF Toolkit Pro.

Handles 1-based page numbers and ranges (e.g., '4', '5-9', '1,4,6-9,12')
matching human-readable PDF viewer numbering.
"""

from typing import List


class PageParseError(Exception):
    """Exception raised when page input string fails validation."""
    pass


def parse_page_selection(
    input_str: str,
    total_pages: int,
    preserve_order: bool = False,
    allow_empty: bool = False,
) -> List[int]:
    """Parses a user input string into a list of 1-based page numbers.

    Args:
        input_str: Raw user string, e.g. "4", "5-9", "1,4,6-9,12".
        total_pages: Total number of pages in the target document.
        preserve_order: If True, preserves exact user-specified order without sorting.
                        Duplicates are deduplicated while keeping first appearance.
        allow_empty: If True, an empty string returns all pages [1, 2, ..., total_pages].
                     If False, an empty string raises PageParseError.

    Returns:
        List of valid 1-based page numbers (e.g. [1, 4, 6, 7, 8, 9, 12]).

    Raises:
        PageParseError: If input contains invalid syntax, reversed ranges,
                        or out-of-range page numbers.
    """
    cleaned = input_str.strip()
    if not cleaned:
        if allow_empty:
            return list(range(1, total_pages + 1))
        raise PageParseError("Page selection cannot be empty.")

    if total_pages < 1:
        raise PageParseError("Document has 0 pages.")

    selected_pages: List[int] = []
    seen = set()

    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if not parts:
        raise PageParseError("Invalid format: No page numbers provided.")

    for part in parts:
        if "-" in part:
            range_bounds = part.split("-")
            if len(range_bounds) != 2 or not range_bounds[0].strip() or not range_bounds[1].strip():
                raise PageParseError(
                    f"Invalid range syntax '{part}'. Format must be 'start-end' (e.g., '5-9')."
                )

            start_str, end_str = range_bounds[0].strip(), range_bounds[1].strip()
            try:
                start = int(start_str)
                end = int(end_str)
            except ValueError:
                raise PageParseError(
                    f"Range '{part}' contains non-numeric characters."
                )

            if start > end:
                raise PageParseError(
                    f"Reversed range '{part}': start page ({start}) cannot be greater than end page ({end})."
                )

            if start < 1:
                raise PageParseError(
                    f"Page number {start} in range '{part}' is invalid. Minimum page is 1."
                )

            if end > total_pages:
                raise PageParseError(
                    f"End page {end} in range '{part}' exceeds total pages ({total_pages})."
                )

            for p in range(start, end + 1):
                if preserve_order:
                    if p not in seen:
                        seen.add(p)
                        selected_pages.append(p)
                else:
                    selected_pages.append(p)

        else:
            try:
                p = int(part)
            except ValueError:
                raise PageParseError(
                    f"Invalid page token '{part}': must be a valid integer or range."
                )

            if p < 1:
                raise PageParseError(
                    f"Page number {p} is invalid. Minimum page is 1."
                )
            if p > total_pages:
                raise PageParseError(
                    f"Page number {p} exceeds total pages ({total_pages})."
                )

            if preserve_order:
                if p not in seen:
                    seen.add(p)
                    selected_pages.append(p)
            else:
                selected_pages.append(p)

    if not preserve_order:
        selected_pages = sorted(list(set(selected_pages)))

    if not selected_pages:
        raise PageParseError("No valid pages were selected.")

    return selected_pages


def format_page_ranges(pages: List[int]) -> str:
    """Converts a list of page numbers into a concise, readable range string.

    Example: [1, 2, 3, 5, 7, 8, 9] -> '1-3, 5, 7-9'
    """
    if not pages:
        return "None"

    sorted_pages = sorted(list(set(pages)))
    ranges = []
    start = sorted_pages[0]
    prev = sorted_pages[0]

    for p in sorted_pages[1:]:
        if p == prev + 1:
            prev = p
        else:
            if start == prev:
                ranges.append(str(start))
            elif prev == start + 1:
                ranges.append(f"{start}, {prev}")
            else:
                ranges.append(f"{start}-{prev}")
            start = p
            prev = p

    if start == prev:
        ranges.append(str(start))
    elif prev == start + 1:
        ranges.append(f"{start}, {prev}")
    else:
        ranges.append(f"{start}-{prev}")

    return ", ".join(ranges)


def format_ordered_pages(pages: List[int]) -> str:
    """Formats pages preserving the user's specific extraction order.

    Detects contiguous sub-ranges in sequence where possible.
    Example: [4, 5, 6, 2, 9, 10] -> 'Pages 4-6, Page 2, Pages 9-10'
    """
    if not pages:
        return "None"

    chunks = []
    i = 0
    n = len(pages)
    while i < n:
        j = i
        while j + 1 < n and pages[j + 1] == pages[j] + 1:
            j += 1
        if i == j:
            chunks.append(f"Page {pages[i]}")
        else:
            chunks.append(f"Pages {pages[i]}-{pages[j]}")
        i = j + 1

    return ", ".join(chunks)
