#!/usr/bin/env python3
"""
okf-validator.py — OKF bundle conformance checker.

Validates an OKF (Ontology Knowledge Framework) bundle directory against
the specification (v0.1). Checks directory structure, YAML frontmatter,
required fields per node type, and cross-reference consistency.

Usage:
    python okf-validator.py <bundle-directory>
    python okf-validator.py <bundle-directory> --verbose
    python okf-validator.py <bundle-directory> --strict

Exit codes:
    0 — All checks passed (or warnings only)
    1 — Errors found (structural or frontmatter issues)

Checks performed:
    ✅ Directory structure (entities/, concepts/, summaries/ exist)
    ✅ Required index files (index.md in root and each subdir)
    ✅ Root index frontmatter (okf_version, title, description, created)
    ✅ Entity nodes (type=entity, title, description, created, updated, tags)
    ✅ Concept nodes (type=concept, title, description, created, updated,
       tags, confidence)
    ✅ Summary nodes (type=summary, title, description, created, updated, tags)
    ✅ YAML frontmatter is parseable
    ✅ Log file (log.md) exists
    ✅ Slug consistency (filenames match slugified titles)
    ✅ Cross-references point to existing files
"""

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any

# Ensure book_to_okf.py in the same directory is importable
_script_dir = Path(__file__).resolve().parent
if str(_script_dir) not in sys.path:
    sys.path.insert(0, str(_script_dir))


# ---------------------------------------------------------------------------
# Results collector
# ---------------------------------------------------------------------------


class ValidationResult:
    """Accumulates validation findings."""

    def __init__(self, strict: bool = False):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.info: list[str] = []
        self.strict = strict
        self._files_checked = 0

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)

    def log(self, msg: str) -> None:
        self.info.append(msg)

    def ok(self) -> bool:
        """Returns True if no errors found."""
        if self.strict:
            return len(self.errors) == 0 and len(self.warnings) == 0
        return len(self.errors) == 0

    def report(self) -> str:
        """Generate a human-readable validation report."""
        lines = []
        lines.append("=" * 60)
        lines.append("  OKF Bundle Validation Report")
        lines.append("=" * 60)
        lines.append(f"  Files checked:  {self._files_checked}")
        lines.append(f"  Errors:         {len(self.errors)}")
        lines.append(f"  Warnings:       {len(self.warnings)}")
        lines.append("")

        if self.info:
            lines.append("--- Info ---")
            for msg in self.info:
                lines.append(f"  ℹ {msg}")
            lines.append("")

        if self.warnings:
            lines.append("--- Warnings ---")
            for msg in self.warnings:
                lines.append(f"  ⚠ {msg}")
            lines.append("")

        if self.errors:
            lines.append("--- Errors ---")
            for msg in self.errors:
                lines.append(f"  ✗ {msg}")
            lines.append("")

        if self.ok():
            if self.strict and self.warnings:
                lines.append("  RESULT: WARNINGS (strict mode)")
            else:
                lines.append("  RESULT: PASS ✓")
        else:
            lines.append(f"  RESULT: FAIL ({len(self.errors)} error{'s' if len(self.errors) != 1 else ''})")

        lines.append("=" * 60)
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# YAML frontmatter parser (stdlib only)
# ---------------------------------------------------------------------------


def parse_frontmatter(content: str) -> tuple[dict | None, str | None]:
    """
    Parse YAML frontmatter from a markdown file using stdlib (no PyYAML dep).

    Returns (frontmatter_dict, error_message). On success error_message is None.
    On failure frontmatter is None.
    """
    if not content.startswith("---"):
        return None, "File does not start with '---' (no frontmatter)"

    # Find closing ---
    end_idx = content.find("---", 3)
    if end_idx == -1:
        return None, "Unclosed frontmatter (no closing '---')"

    yaml_text = content[3:end_idx].strip()
    if not yaml_text:
        return {}, None  # empty frontmatter is valid

    # Simple YAML parser for scalar/value frontmatter
    result: dict[str, Any] = {}
    for line in yaml_text.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        # Handle inline lists: tags: [foo, bar, baz]
        list_match = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*\[(.*)\]$", line)
        if list_match:
            key = list_match.group(1)
            raw_items = list_match.group(2)
            items = []
            for item in re.findall(r""""([^"]*)"|'([^']*)'|([^,]+)""", raw_items):
                item_val = next((x for x in item if x.strip()), "")
                items.append(item_val.strip())
            result[key] = items
            continue

        # Handle key: value pairs
        kv_match = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*(.*)$", line)
        if kv_match:
            key = kv_match.group(1)
            val = kv_match.group(2).strip()

            # Parse scalar types
            if val == "null" or val == "~":
                result[key] = None
            elif val == "true":
                result[key] = True
            elif val == "false":
                result[key] = False
            elif val.startswith('"') and val.endswith('"'):
                result[key] = val[1:-1]
            elif val.startswith("'") and val.endswith("'"):
                result[key] = val[1:-1]
            else:
                # Try numeric
                try:
                    if "." in val:
                        result[key] = float(val)
                    else:
                        result[key] = int(val)
                except (ValueError, TypeError):
                    result[key] = val
            continue

        # If we can't parse it, note the issue
        return None, f"Cannot parse YAML line: {line}"

    return result, None


# ---------------------------------------------------------------------------
# Bundle validators
# ---------------------------------------------------------------------------


def get_type(filepath: Path) -> str | None:
    """Read the 'type' field from a file's frontmatter."""
    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    fm, err = parse_frontmatter(content)
    if err or fm is None:
        return None
    return str(fm.get("type", "")).strip() if "type" in fm else None


REQUIRED_ENTITY_FIELDS = ["title", "description", "created", "updated", "tags"]
REQUIRED_CONCEPT_FIELDS = ["title", "description", "created", "updated", "tags", "confidence"]
REQUIRED_SUMMARY_FIELDS = ["title", "description", "created", "updated", "tags"]
REQUIRED_ROOT_FIELDS = ["title", "description", "okf_version", "created"]


def validate_frontmatter(content: str, filepath: Path, result: ValidationResult) -> tuple[dict | None, list[str]]:
    """
    Validate YAML frontmatter in a file.

    Returns (parsed_fm, list_of_field_errors).
    """
    fm, err = parse_frontmatter(content)
    field_errors: list[str] = []

    if err:
        field_errors.append(f"YAML parse error: {err}")
        return None, field_errors

    if fm is None:
        field_errors.append("Could not parse frontmatter")
        return None, field_errors

    return fm, field_errors


def validate_dir_structure(bundle_dir: Path, result: ValidationResult) -> None:
    """Check required directories exist."""
    required_dirs = ["entities", "concepts", "summaries"]
    for d in required_dirs:
        dp = bundle_dir / d
        if dp.is_dir():
            result.log(f"  ✓ Directory found: {d}/")
        else:
            result.error(f"Directory missing: {d}/")

    # Check for unexpected files
    allowed_dirs = {""} | {"entities", "concepts", "summaries", "raw"}
    for item in bundle_dir.iterdir():
        if item.is_dir() and item.name not in allowed_dirs:
            result.warn(f"Unexpected directory: {item.name}/")
        elif item.is_file() and item.name not in ("index.md", "log.md") and not item.name.endswith(".md"):
            result.warn(f"Unexpected file in root: {item.name}")


def validate_index_files(bundle_dir: Path, result: ValidationResult) -> None:
    """Check all required index files exist."""
    required_indices = [
        ("Root index", "index.md", ""),
        ("Entities index", "index.md", "entities"),
        ("Concepts index", "index.md", "concepts"),
        ("Summaries index", "index.md", "summaries"),
    ]
    for label, filename, subdir in required_indices:
        p = bundle_dir / subdir / filename if subdir else bundle_dir / filename
        if p.is_file():
            result.log(f"  ✓ {label}: found")
        else:
            result.error(f"Missing {label}: {p.relative_to(bundle_dir)}")


def validate_log_file(bundle_dir: Path, result: ValidationResult) -> None:
    """Check log.md exists and has minimal content."""
    log_path = bundle_dir / "log.md"
    if not log_path.is_file():
        result.error("Missing log file: log.md")
        return

    content = log_path.read_text(encoding="utf-8", errors="replace")
    if "# Update log" not in content:
        result.error("log.md missing '# Update log' heading")

    # Check for date entries
    date_entries = re.findall(r"## \d{4}-\d{2}-\d{2}", content)
    if not date_entries:
        result.warn("log.md has no dated entries (## YYYY-MM-DD)")


def validate_root_index(bundle_dir: Path, result: ValidationResult) -> None:
    """Validate root index.md frontmatter."""
    root_path = bundle_dir / "index.md"
    if not root_path.is_file():
        result.error("Root index.md missing")
        return

    content = root_path.read_text(encoding="utf-8", errors="replace")
    fm, field_errors = validate_frontmatter(content, root_path, result)

    if fm is None:
        result.error(f"Root index.md: {field_errors[0] if field_errors else 'Invalid frontmatter'}")
        return

    for field in REQUIRED_ROOT_FIELDS:
        if field not in fm or fm[field] is None or (isinstance(fm[field], str) and fm[field] == ""):
            result.error(f"Root index.md: missing required field '{field}'")


def validate_node_type_directory(
    bundle_dir: Path,
    subdir: str,
    expected_type: str,
    required_fields: list[str],
    result: ValidationResult,
) -> None:
    """
    Validate all node files in a subdirectory (entities/, concepts/, summaries/).

    Checks:
    - Each .md file has parseable frontmatter with the correct 'type'
    - Required fields are present
    - Filename slug consistency
    - Cross-references (optional)
    """
    dir_path = bundle_dir / subdir
    if not dir_path.is_dir():
        return

    md_files = sorted(dir_path.glob("*.md"))
    for fp in md_files:
        if fp.name == "index.md":
            continue  # index validated separately

        result._files_checked += 1
        rel_path = fp.relative_to(bundle_dir)
        content = fp.read_text(encoding="utf-8", errors="replace")

        # Check it's actually a node file with content
        if len(content.strip()) < 10:
            result.error(f"{rel_path}: file is empty or too short")
            continue

        # Parse frontmatter
        fm, field_errors = validate_frontmatter(content, fp, result)
        if fm is None:
            result.error(f"{rel_path}: {field_errors[0] if field_errors else 'Invalid frontmatter'}")
            continue

        # Check type field
        node_type = fm.get("type", "").strip()
        if not node_type:
            result.error(f"{rel_path}: missing 'type' field in frontmatter")
        elif node_type != expected_type:
            result.error(f"{rel_path}: expected type='{expected_type}', got '{node_type}'")

        # Check required fields
        for field in required_fields:
            if field not in fm or fm[field] is None or (isinstance(fm[field], str) and fm[field] == ""):
                result.error(f"{rel_path}: missing required field '{field}'")

        # Check created/updated are valid dates if present
        for date_field in ("created", "updated"):
            val = fm.get(date_field)
            if val and isinstance(val, str):
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", val):
                    result.warn(f"{rel_path}: '{date_field}' is not a valid ISO date ({val})")

        # Filename slug check (for entity nodes)
        if subdir == "entities":
            title = str(fm.get("title", ""))
            if title:
                # Compute expected slug from the title
                from book_to_okf import slugify as okf_slugify
                expected_slug = okf_slugify(title) + ".md"
                if fp.name != expected_slug:
                    result.warn(
                        f"{rel_path}: filename should be '{expected_slug}' "
                        f"(slugified from title '{title}')"
                    )


def validate_cross_references(bundle_dir: Path, result: ValidationResult) -> None:
    """
    Check that cross-references in node files point to existing paths.

    Scans all .md files for markdown links like [text](/path/file.md)
    and verifies the referenced file exists.
    """
    all_md_files: set[str] = set()
    bundle_dir_resolved = bundle_dir.resolve()
    for p in bundle_dir_resolved.rglob("*.md"):
        all_md_files.add(str(p.relative_to(bundle_dir_resolved)))

    for p in bundle_dir_resolved.rglob("*.md"):
        content = p.read_text(encoding="utf-8", errors="replace")
        rel_path = str(p.relative_to(bundle_dir_resolved))

        # Find markdown links to other .md files
        links = re.findall(r"\[([^\]]+)\]\(([^)]+\.md)\)", content)
        for link_text, href in links:
            # Skip absolute URLs
            if href.startswith("http://") or href.startswith("https://"):
                continue

            # Resolve relative paths
            if href.startswith("/"):
                # Absolute-style ref — resolve from bundle root
                target = href.lstrip("/")
            else:
                # Relative ref — resolve from the file's directory within the bundle
                base = bundle_dir_resolved / Path(rel_path).parent
                target = str((base / href).resolve().relative_to(bundle_dir_resolved))

            if target not in all_md_files:
                result.warn(f"{rel_path}: broken link '{href}' (to '{link_text}')")


# ---------------------------------------------------------------------------
# Main validator
# ---------------------------------------------------------------------------


def validate_bundle(
    bundle_path: str | Path,
    strict: bool = False,
    verbose: bool = False,
) -> ValidationResult:
    """
    Run all validation checks on an OKF bundle directory.

    Args:
        bundle_path: Path to the OKF bundle directory.
        strict: If True, warnings also count as failures.
        verbose: If True, show informational messages.

    Returns:
        ValidationResult with errors, warnings, and info.
    """
    bundle_dir = Path(bundle_path)
    result = ValidationResult(strict=strict)

    if not bundle_dir.is_dir():
        result.error(f"Path is not a directory: {bundle_path}")
        return result

    result.log(f"Validating OKF bundle at: {bundle_dir.resolve()}")

    # 1. Directory structure
    result.log("")
    result.log("[1/6] Checking directory structure...")
    validate_dir_structure(bundle_dir, result)

    # 2. Index files
    result.log("")
    result.log("[2/6] Checking index files...")
    validate_index_files(bundle_dir, result)

    # 3. Root index
    result.log("")
    result.log("[3/6] Validating root index.md...")
    validate_root_index(bundle_dir, result)

    # 4. Log file
    result.log("")
    result.log("[4/6] Checking log.md...")
    validate_log_file(bundle_dir, result)

    # 5. Node files
    result.log("")
    result.log("[5/6] Validating node files...")

    # Try to import slugify for filename validation
    try:
        from book_to_okf import slugify as _  # noqa: F401 — verify import works
        _has_slugify = True
    except ImportError:
        _has_slugify = False
        if verbose:
            result.log("  (book_to_okf.py not found — skipping filename slug checks)")

    # Entity nodes
    entity_count = len(list((bundle_dir / "entities").glob("*.md"))) - 1 if (bundle_dir / "entities").is_dir() else 0
    if entity_count > 0:
        result.log(f"  Checking {entity_count} entity node(s)...")
    validate_node_type_directory(
        bundle_dir, "entities", "entity", REQUIRED_ENTITY_FIELDS, result,
    )

    # Concept nodes
    concept_count = len(list((bundle_dir / "concepts").glob("*.md"))) - 1 if (bundle_dir / "concepts").is_dir() else 0
    if concept_count > 0:
        result.log(f"  Checking {concept_count} concept node(s)...")
    validate_node_type_directory(
        bundle_dir, "concepts", "concept", REQUIRED_CONCEPT_FIELDS, result,
    )

    # Summary nodes
    summary_count = len(list((bundle_dir / "summaries").glob("*.md"))) - 1 if (bundle_dir / "summaries").is_dir() else 0
    if summary_count > 0:
        result.log(f"  Checking {summary_count} summary node(s)...")
    validate_node_type_directory(
        bundle_dir, "summaries", "summary", REQUIRED_SUMMARY_FIELDS, result,
    )

    # 6. Cross-references
    result.log("")
    result.log("[6/6] Checking cross-references...")
    validate_cross_references(bundle_dir, result)

    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="OKF Bundle Conformance Validator v0.1",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s ./my-bundle
  %(prog)s ./my-bundle --verbose
  %(prog)s ./my-bundle --strict
  %(prog)s ./my-bundle --quiet

Exit codes:
  0 — All checks passed
  1 — Validation errors found
        """,
    )
    parser.add_argument(
        "bundle",
        help="Path to the OKF bundle directory to validate",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Show detailed info messages",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as failures",
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Suppress output (exit code only)",
    )
    args = parser.parse_args()

    bundle_path = Path(args.bundle)

    if not bundle_path.exists():
        print(f"Error: path not found: {args.bundle}", file=sys.stderr)
        sys.exit(1)

    result = validate_bundle(bundle_path, strict=args.strict, verbose=args.verbose)

    if not args.quiet:
        print()
        print(result.report())

    sys.exit(0 if result.ok() else 1)


if __name__ == "__main__":
    main()
