#!/usr/bin/env python3
"""
book_to_okf.py — Book metadata to OKF entity node converter.

Converts book discovery results into OKF-compliant entity concept documents
following the Wu Wei Systems OKF bundle specification (v0.1).

Each book becomes an `entity` node with full YAML frontmatter and
body sections (Overview, Key facts, Relationships, Sources).

Directory structure produced:
    <output_dir>/
        index.md                   # Root index with YAML frontmatter
        log.md                     # Change log
        concepts/
            index.md               # Topic concept
            <topic-slug>.md
        entities/
            index.md               # Book listing
            <book-slug-1>.md
            <book-slug-2>.md

Usage:
    python book_to_okf.py <topic> <books.json> --output ./out
    python book_to_okf.py <topic> <books.json> --output ./out --date 2026-07-07
"""

import argparse
import json
import logging
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Slug helpers
# ---------------------------------------------------------------------------


def slugify(text: str, max_len: int = 60) -> str:
    """Convert text to a URL-safe slug."""
    s = text.lower().strip()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s_]+", "-", s)
    s = re.sub(r"-+", "-", s)
    return s[:max_len].rstrip("-")


# ---------------------------------------------------------------------------
# OKF template builders
# ---------------------------------------------------------------------------


def _yaml_val(v: Any) -> str:
    """Format a value for YAML frontmatter."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        if not v:
            return "[]"
        items = ", ".join(json.dumps(x, ensure_ascii=False) for x in v)
        return f"[{items}]"
    # string
    if "\n" in str(v) or ":" in str(v) or len(str(v)) > 60:
        return json.dumps(str(v), ensure_ascii=False)
    return str(v)


def make_book_entity_node(book: dict, topic: str, date_str: str) -> str:
    """
    Generate an OKF entity node markdown file for a single book.

    Follows the Entity template from okf/TEMPLATES.md.
    """
    title = (book.get("title") or "").strip()
    author = (book.get("author") or "Unknown author").strip()
    year = book.get("year")
    isbn = book.get("isbn") or ""
    publisher = book.get("publisher") or ""
    description = (book.get("description") or f"Book on {topic} by {author}.").strip()
    rating = book.get("rating", 0.0) or 0.0
    source_url = (book.get("source_url") or "").strip()
    tags = [topic.lower().replace(" ", "-"), "book"]

    # Build YAML frontmatter
    fm_lines = ["---"]
    fm_lines.append(f"type: entity")
    fm_lines.append(f"title: {_yaml_val(title)}")
    fm_lines.append(f"description: {_yaml_val(description[:200])}")
    fm_lines.append(f"created: {date_str}")
    fm_lines.append(f"updated: {date_str}")
    fm_lines.append(f"tags: {_yaml_val(tags)}")
    fm_lines.append(f"resource: {_yaml_val(source_url or '')}")

    sources = [f"raw/discovery/{slugify(topic)}-books.json"]
    if isbn:
        sources.append(f"https://www.worldcat.org/isbn/{isbn}")
    fm_lines.append(f"sources: {_yaml_val(sources)}")

    if rating > 0:
        fm_lines.append(f"rating: {rating}")

    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(f"# {title}")
    fm_lines.append("")

    # Overview
    fm_lines.append("## Overview")
    fm_lines.append("")
    fm_lines.append(description or f"A book about {topic}, authored by {author}.")
    fm_lines.append("")

    # Key facts
    fm_lines.append("## Key facts")
    fm_lines.append("")
    fm_lines.append(f"- Author: {author}")
    if year:
        fm_lines.append(f"- Publication year: {year}")
    if publisher:
        fm_lines.append(f"- Publisher: {publisher}")
    if isbn:
        fm_lines.append(f"- ISBN: {isbn}")
    fm_lines.append(f"- Topic: {topic}")
    fm_lines.append("")

    # Relationships
    fm_lines.append("## Relationships")
    fm_lines.append("")
    fm_lines.append(f"- [Related topic: {topic}](/concepts/{slugify(topic)}.md)")
    fm_lines.append("")
    # Cross-link to other books in same bundle
    fm_lines.append("*See also other books in this bundle:*")
    fm_lines.append("- [Back to entity index](/entities/index.md)")
    fm_lines.append("")

    # Sources
    fm_lines.append("## Sources")
    fm_lines.append("")
    if source_url:
        fm_lines.append(f"- [Source link]({source_url})")
    if isbn:
        fm_lines.append(f"- [WorldCat entry](https://www.worldcat.org/isbn/{isbn})")
    fm_lines.append(f"- [Google Books search](https://books.google.com/books?q={slugify(title)})")
    fm_lines.append("")

    return "\n".join(fm_lines)


def make_topic_concept(topic: str, books: list[dict], date_str: str) -> str:
    """
    Generate a concept node for the topic, listing key books.
    Follows the Concept template from okf/TEMPLATES.md.
    """
    book_count = len(books)
    authors = set()
    for b in books:
        a = (b.get("author") or "").strip()
        if a:
            authors.add(a)

    fm_lines = ["---"]
    fm_lines.append("type: concept")
    # Title-case the topic for display
    display_topic = topic[0].upper() + topic[1:] if topic else topic
    fm_lines.append(f"title: {_yaml_val(display_topic)}")
    desc = f"Recommended reading on {topic} — {book_count} book{'s' if book_count != 1 else ''} curated from multiple sources."
    fm_lines.append(f"description: {_yaml_val(desc)}")
    fm_lines.append(f"created: {date_str}")
    fm_lines.append(f"updated: {date_str}")
    fm_lines.append(f"tags: [{topic.lower().replace(' ', '-')}, reading-list, book-discovery]")
    fm_lines.append("confidence: medium")
    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(f"# {topic}")
    fm_lines.append("")
    fm_lines.append("## Definition")
    fm_lines.append("")
    fm_lines.append(desc)
    fm_lines.append("")
    fm_lines.append("## Current state")
    fm_lines.append("")
    fm_lines.append(f"This reading list was compiled by searching Google Books, Wikipedia bibliographies, and Goodreads for books on **{topic}**. Results were deduplicated and ranked by source agreement and metadata completeness.")
    fm_lines.append("")
    fm_lines.append("## Books")
    fm_lines.append("")
    for b in books:
        title = (b.get("title") or "Unknown").strip()
        author = (b.get("author") or "Unknown").strip()
        year = b.get("year")
        year_str = f" ({year})" if year else ""
        slug = slugify(title)
        fm_lines.append(f"- [{title}](/entities/{slug}.md) — {author}{year_str}")
    fm_lines.append("")

    if authors:
        fm_lines.append("## Key authors")
        fm_lines.append("")
        for a in sorted(authors):
            fm_lines.append(f"- {a}")
        fm_lines.append("")

    fm_lines.append("## See also")
    fm_lines.append("")
    fm_lines.append(f"- [All books in this bundle](/entities/index.md)")
    fm_lines.append(f"- [Topic summary](/summaries/{slugify(topic)}-reading-list.md)")
    fm_lines.append("")

    return "\n".join(fm_lines)


def make_topic_summary(topic: str, books: list[dict], date_str: str) -> str:
    """
    Generate a summary node for the reading list.
    Follows the Summary template from okf/TEMPLATES.md.
    """
    book_count = len(books)
    source_counts: dict[str, int] = {}
    for b in books:
        src = b.get("source", "unknown")
        source_counts[src] = source_counts.get(src, 0) + 1

    fm_lines = ["---"]
    fm_lines.append("type: summary")
    fm_lines.append(f"title: {topic} — Reading List")
    fm_lines.append(f"description: Curated reading list on {topic} from {book_count} book{'s' if book_count != 1 else ''}, discovered via multi-source research agent.")
    fm_lines.append(f"created: {date_str}")
    fm_lines.append(f"updated: {date_str}")
    fm_lines.append(f"tags: [{topic.lower().replace(' ', '-')}, reading-list, summary]")
    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(f"# {topic} — Reading List")
    fm_lines.append("")
    fm_lines.append("## Summary")
    fm_lines.append("")
    fm_lines.append(f"A research agent discovered **{book_count} book{'s' if book_count != 1 else ''}** on the topic of **{topic}** by querying Google Books, Wikipedia bibliographies, and Goodreads. Books were deduplicated across sources and ranked by metadata quality and source agreement.")
    fm_lines.append("")

    if source_counts:
        fm_lines.append("## Sources consulted")
        fm_lines.append("")
        for src, count in sorted(source_counts.items()):
            fm_lines.append(f"- **{src}**: {count} book{'s' if count != 1 else ''}")
        fm_lines.append("")

    fm_lines.append("## Books")
    fm_lines.append("")
    for i, b in enumerate(books, 1):
        title = (b.get("title") or "Unknown").strip()
        author = (b.get("author") or "Unknown").strip()
        year = b.get("year")
        year_str = f" ({year})" if year else ""
        rating = b.get("rating", 0.0) or 0.0
        rating_str = f" — rating: {rating:.1f}/5" if rating > 0 else ""
        slug = slugify(title)
        fm_lines.append(f"{i}. **[{title}](/entities/{slug}.md)** — {author}{year_str}{rating_str}")
    fm_lines.append("")

    fm_lines.append("## Conclusions")
    fm_lines.append("")
    fm_lines.append(f"This reading list provides a starting point for exploring {topic}. Books appearing in multiple independent sources are likely to be the most authoritative and relevant. Review individual book entity nodes for more detail on each title.")
    fm_lines.append("")

    return "\n".join(fm_lines)


def make_directory_index(entries: list[tuple[str, str, str]], heading: str) -> str:
    """
    Generate a directory index.md following the Directory index template.

    entries: list of (title, slug, description) tuples.
    """
    lines = [f"# {heading}", ""]
    for title, slug, desc in entries:
        desc_str = f" — {desc}" if desc else ""
        lines.append(f"- [{title}]({slug}){desc_str}")
    return "\n".join(lines) + "\n"


def make_root_index(topic: str, date_str: str, book_count: int) -> str:
    """Generate root index.md with YAML frontmatter per OKF SPEC.md §3."""
    return f"""---
title: {topic} — Reading List
description: Curated OKF knowledge bundle on {topic}, containing {book_count} book entity nodes discovered via multi-source research agent.
okf_version: "0.1"
created: {date_str}
---

# {topic} — Reading List

> An OKF knowledge bundle of recommended books on {topic}, discovered through
Google Books, Wikipedia bibliographies, and Goodreads.

## Contents

- [Concepts](/concepts/index.md) — Topic overview and definitions
- [Entities](/entities/index.md) — Books (entity nodes)
- [Summaries](/summaries/index.md) — Reading list summary

## Bundle metadata

- **Topic:** {topic}
- **Books discovered:** {book_count}
- **OKF version:** 0.1
- **Created:** {date_str}

## About this bundle

This bundle was generated by the KG-02 research agent flow. It searches
multiple sources (Google Books, Wikipedia bibliographies, Goodreads),
deduplicates and ranks results, and converts them into OKF-compliant
entity concept documents.
"""


def make_log_entry(topic: str, date_str: str, book_count: int) -> str:
    """Generate log.md content."""
    return f"""# Update log

## {date_str}

- Created bundle for "{topic}" with {book_count} book entity nodes.
- Books discovered via Google Books, Wikipedia bibliographies, and Goodreads.
"""


# ---------------------------------------------------------------------------
# Bundle generator
# ---------------------------------------------------------------------------


def generate_bundle(
    topic: str,
    books: list[dict],
    output_dir: str,
    date_str: str | None = None,
) -> Path:
    """
    Generate a full OKF bundle directory tree from book discovery results.

    Returns the output directory path.
    """
    if date_str is None:
        date_str = date.today().isoformat()

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Validate and filter books
    valid_books = [b for b in books if (b.get("title") or "").strip()]
    if not valid_books:
        logger.warning("No valid books to convert — bundle will be empty.")
        valid_books = []

    # Sort books by title for consistent output
    valid_books.sort(key=lambda b: (b.get("title") or "").lower())

    # Create subdirectories
    entities_dir = out / "entities"
    concepts_dir = out / "concepts"
    summaries_dir = out / "summaries"
    for d in (entities_dir, concepts_dir, summaries_dir):
        d.mkdir(exist_ok=True)

    # Root index.md
    root_idx = make_root_index(topic, date_str, len(valid_books))
    (out / "index.md").write_text(root_idx, encoding="utf-8")
    logger.info("Wrote %s", out / "index.md")

    # log.md
    log_content = make_log_entry(topic, date_str, len(valid_books))
    (out / "log.md").write_text(log_content, encoding="utf-8")
    logger.info("Wrote %s", out / "log.md")

    # Entity nodes (one per book)
    entity_entries: list[tuple[str, str, str]] = []
    for book in valid_books:
        slug = slugify(book["title"])
        content = make_book_entity_node(book, topic, date_str)
        entity_path = entities_dir / f"{slug}.md"
        entity_path.write_text(content, encoding="utf-8")
        logger.info("Wrote %s", entity_path)
        desc = (book.get("description") or "")[:80]
        entity_entries.append((book["title"], f"{slug}.md", desc))

    # Entities index
    entity_index = make_directory_index(
        entity_entries, "Books",
    )
    (entities_dir / "index.md").write_text(entity_index, encoding="utf-8")
    logger.info("Wrote %s", entities_dir / "index.md")

    # Topic concept node
    topic_slug = slugify(topic)
    concept_content = make_topic_concept(topic, valid_books, date_str)
    (concepts_dir / f"{topic_slug}.md").write_text(concept_content, encoding="utf-8")
    logger.info("Wrote %s", concepts_dir / f"{topic_slug}.md")

    # Concepts index
    concept_entries = [
        (topic, f"{topic_slug}.md", f"Recommended reading on {topic}"),
    ]
    concept_index = make_directory_index(concept_entries, "Concepts")
    (concepts_dir / "index.md").write_text(concept_index, encoding="utf-8")

    # Summary node
    summary_content = make_topic_summary(topic, valid_books, date_str)
    (summaries_dir / f"{topic_slug}-reading-list.md").write_text(summary_content, encoding="utf-8")
    logger.info("Wrote %s", summaries_dir / f"{topic_slug}-reading-list.md")

    # Summaries index
    summary_entries = [
        (f"{topic} — Reading List", f"{topic_slug}-reading-list.md", f"Curated reading list on {topic}"),
    ]
    summary_index = make_directory_index(summary_entries, "Summaries")
    (summaries_dir / "index.md").write_text(summary_index, encoding="utf-8")

    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="Convert book discovery results to OKF bundle.",
    )
    parser.add_argument("topic", help="Topic or subject the books relate to")
    parser.add_argument("input", help="JSON file with book results (from discover_books.py)")
    parser.add_argument("--output", "-o", required=True, help="Output directory for OKF bundle")
    parser.add_argument("--date", "-d", default=None, help="Creation date (YYYY-MM-DD, default: today)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Debug logging")
    args = parser.parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(levelname)s | %(message)s")

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(input_path, encoding="utf-8") as f:
        books = json.load(f)

    if not isinstance(books, list):
        print("Error: input JSON must be an array of book objects", file=sys.stderr)
        sys.exit(1)

    out_dir = generate_bundle(args.topic, books, args.output, args.date)
    print(f"OKF bundle generated at: {out_dir}")
    print(f"  - {len(books)} book entity nodes")
    print(f"  - 1 topic concept node")
    print(f"  - 1 summary node")
    print(f"  - Directory indexes")
    print(f"  - Root index.md + log.md")


if __name__ == "__main__":
    main()
