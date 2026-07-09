#!/usr/bin/env python3
"""
generate-knowledge-bundle.py — OKF bundle generator from CSV/JSON input.

Usage:
    python generate-knowledge-bundle.py <topic> <input.csv> --output ./bundle
    python generate-knowledge-bundle.py <topic> <input.json> --output ./bundle
    python generate-knowledge-bundle.py <topic> <input.csv> --output ./bundle --date 2026-07-07
    python generate-knowledge-bundle.py <topic> <input.csv> --output ./bundle --verbose

Input formats:
    CSV — Required columns: title. Optional: author, year, isbn, publisher,
          description, source, source_url, rating, cover_url, language.
    JSON — An array of book objects with the same fields as CSV columns.

Output (OKF bundle directory):
    <output>/
        index.md                   # Root index with YAML frontmatter
        log.md                     # Change log
        concepts/
            index.md
            <topic-slug>.md        # Topic concept node
        entities/
            index.md               # Book listing
            <book-slug>.md         # One entity node per book
        summaries/
            index.md
            <topic-slug>-reading-list.md
"""

import argparse
import csv
import json
import logging
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

# Ensure book_to_okf.py in the same directory is importable
_script_dir = Path(__file__).resolve().parent
if str(_script_dir) not in sys.path:
    sys.path.insert(0, str(_script_dir))

# Import the shared OKF bundle generator from the KG-02 toolkit
try:
    from book_to_okf import generate_bundle, slugify
except ImportError as e:
    print("Error: book_to_okf.py must be in the same directory.", file=sys.stderr)
    sys.exit(1)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

CSV_FIELD_MAP = {
    "title": "title",
    "author": "author",
    "year": "year",
    "isbn": "isbn",
    "publisher": "publisher",
    "description": "description",
    "source": "source",
    "source_url": "source_url",
    "rating": "rating",
    "cover_url": "cover_url",
    "language": "language",
}


def parse_book_csv(path: str | Path) -> list[dict]:
    """
    Parse a CSV file into a list of book dicts.

    Expected columns (case-insensitive header matching):
        title, author, year, isbn, publisher, description, source,
        source_url, rating, cover_url, language

    Returns a list of dicts with the canonical field names.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    books: list[dict] = []

    with open(path, "r", encoding="utf-8-sig") as f:
        # Try to detect dialect
        sample = f.read(4096)
        f.seek(0)

        # Count delimiters to guess
        comma_count = sample.count(",")
        tab_count = sample.count("\t")

        if tab_count > comma_count:
            delimiter = "\t"
        else:
            delimiter = ","
            # Check if semicolon-heavy (European CSV)
            semicolon_count = sample.count(";")
            if semicolon_count > comma_count:
                delimiter = ";"

        reader = csv.DictReader(f, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError("CSV file has no headers")

        # Normalise headers to lowercase
        norm_fieldnames = [h.strip().lower() for h in reader.fieldnames]
        # Build header → canonical field mapping
        header_map: dict[str, str] = {}
        for h in norm_fieldnames:
            if h in CSV_FIELD_MAP:
                header_map[h] = CSV_FIELD_MAP[h]
            elif h.replace(" ", "_") in CSV_FIELD_MAP:
                header_map[h] = CSV_FIELD_MAP[h.replace(" ", "_")]
            else:
                # Keep the original lowercase header as fallback
                header_map[h] = h

        row_count = 0
        for row in reader:
            # Build normalised dict
            book: dict[str, Any] = {}
            for raw_header, value in row.items():
                h = raw_header.strip().lower() if raw_header else ""
                canonical_key = header_map.get(h, h)
                v = value.strip() if value else ""

                if not v:
                    book[canonical_key] = None
                    continue

                # Type conversions
                if canonical_key == "year":
                    try:
                        book[canonical_key] = int(v)
                    except ValueError:
                        book[canonical_key] = None
                elif canonical_key == "rating":
                    try:
                        book[canonical_key] = float(v)
                    except ValueError:
                        book[canonical_key] = 0.0
                elif canonical_key in ("cover_url", "source_url", "isbn", "publisher"):
                    book[canonical_key] = v
                else:
                    book[canonical_key] = v

            # Ensure at minimum a title exists
            title = book.get("title")
            if not title or str(title).strip() == "":
                continue

            book["title"] = str(title).strip()
            row_count += 1
            books.append(book)

    if row_count == 0:
        logger.warning("No book rows found in CSV (check headers match: title, author, ...)")

    return books


def parse_book_json(path: str | Path) -> list[dict]:
    """Parse a JSON file into a list of book dicts."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"JSON file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("JSON input must be an array of book objects")

    # Normalise fields — ensure all required keys exist
    books: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip()
        if not title:
            continue
        book = {
            "title": title,
            "author": (item.get("author") or "").strip() or None,
            "year": item.get("year"),
            "isbn": (item.get("isbn") or "").strip() or None,
            "publisher": (item.get("publisher") or "").strip() or None,
            "description": (item.get("description") or "").strip() or None,
            "source": (item.get("source") or "").strip() or None,
            "source_url": (item.get("source_url") or "").strip() or None,
            "rating": float(item["rating"]) if item.get("rating") else 0.0,
            "cover_url": (item.get("cover_url") or "").strip() or None,
            "language": (item.get("language") or "en").strip(),
        }
        books.append(book)

    return books


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="Generate an OKF knowledge bundle from a CSV or JSON file of books.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "complexity theory" books.csv --output ./bundle
  %(prog)s "behavioral economics" books.json --output ./bundle --date 2026-07-07
  %(prog)s "quantum computing" books.tsv --output ./bundle --verbose

CSV format:
  title,author,year,isbn,publisher,description,source,source_url,rating,cover_url,language
  "Thinking, Fast and Slow","Daniel Kahneman",2011,9780374275631,"Farrar, Straus and Giroux",...
        """,
    )
    parser.add_argument("topic", help="Topic or subject the books relate to")
    parser.add_argument(
        "input",
        help="Input file: CSV (auto-detected by extension) or JSON (.json)",
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output directory for the OKF bundle",
    )
    parser.add_argument(
        "--date", "-d",
        default=None,
        help="Creation date (YYYY-MM-DD, default: today)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--delimiter", "-D",
        default=None,
        help="CSV delimiter override (default: auto-detect). E.g. ',', '\\t', ';'",
    )
    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(levelname)s | %(message)s",
    )

    input_path = Path(args.input)

    # Detect format by extension
    ext = input_path.suffix.lower()
    if ext == ".json":
        logger.info("Detected JSON input format")
        books = parse_book_json(input_path)
    elif ext in (".csv", ".tsv"):
        logger.info("Detected CSV/TSV input format")
        books = parse_book_csv(input_path)
    else:
        # Try JSON first, fall back to CSV
        try:
            books = parse_book_json(input_path)
            logger.info("Parsed as JSON")
        except (json.JSONDecodeError, ValueError):
            books = parse_book_csv(input_path)
            logger.info("Parsed as CSV")

    if not books:
        print("Error: No valid book records found in input.", file=sys.stderr)
        sys.exit(1)

    logger.info("Parsed %d book records from %s", len(books), args.input)

    # Generate the OKF bundle
    try:
        out_dir = generate_bundle(
            topic=args.topic,
            books=books,
            output_dir=args.output,
            date_str=args.date,
        )
    except Exception as e:
        print(f"Error generating bundle: {e}", file=sys.stderr)
        sys.exit(1)

    # Summary output
    print()
    print("=" * 60)
    print("  OKF Bundle Generated Successfully")
    print("=" * 60)
    print(f"  Topic:          {args.topic}")
    print(f"  Books:          {len(books)}")
    print(f"  Output:         {out_dir}")
    print(f"  Date:           {args.date or date.today().isoformat()}")
    print()
    print("  Directory structure:")
    print(f"    {out_dir}/")
    print(f"    ├── index.md")
    print(f"    ├── log.md")
    print(f"    ├── concepts/")
    print(f"    │   ├── index.md")
    print(f"    │   └── {slugify(args.topic)}.md")
    print(f"    ├── entities/")
    print(f"    │   ├── index.md")
    print(f"    │   └── <book-slug>.md  ({len(books)} nodes)")
    print(f"    └── summaries/")
    print(f"        ├── index.md")
    print(f"        └── {slugify(args.topic)}-reading-list.md")
    print("=" * 60)


if __name__ == "__main__":
    main()
