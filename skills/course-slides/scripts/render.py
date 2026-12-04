# /// script
# requires-python = ">=3.10"
# dependencies = ["reportlab==4.4.9"]
# ///
"""Render a slide deck from a JSON file."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from layout import render_lecture
from figures import FIGURES


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def read_deck(source):
    deck = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(deck, dict) or not has_text(deck.get("title")):
        raise ValueError("Give the deck a title.")
    pages = deck.get("slides")
    if not isinstance(pages, list) or not pages:
        raise ValueError("The slides list must contain at least one page.")
    for number, page in enumerate(pages, 1):
        if isinstance(page, dict) and "section" in page:
            continue
        if not isinstance(page, dict) or not has_text(page.get("title")):
            raise ValueError(f"Slide {number} needs a title.")
        unknown = page.keys() - {"title", "body", "table", "code", "figure", "image", "takeaway"}
        if unknown:
            raise ValueError(f"Slide {number} has unsupported fields: {', '.join(sorted(unknown))}")
        for field in ("body", "takeaway", "image"):
            if field in page and not has_text(page[field]):
                raise ValueError(f"Slide {number}: {field} must contain text.")
        if "figure" in page and (not has_text(page["figure"]) or page["figure"] not in FIGURES):
            raise ValueError(f"Slide {number}: choose a registered figure from {', '.join(FIGURES)}.")
        if "table" in page:
            rows = page["table"]
            if not isinstance(rows, list) or not rows or not all(
                isinstance(row, list) and row and all(isinstance(cell, str) for cell in row)
                for row in rows
            ):
                raise ValueError(f"Slide {number}: supply a table as rows of text cells.")
        if "code" in page and not page["code"]:
            raise ValueError(f"Slide {number}: supply at least one line of code.")
    return deck


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="JSON lecture source")
    parser.add_argument("output", type=Path, help="destination PDF")
    parser.add_argument("--label", default="Lecture", help="header shown before the topic")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pdf" or args.source.resolve() == args.output.resolve():
        parser.error("Choose a PDF destination separate from the source.")
    if not args.label.strip():
        parser.error("--label must contain text.")
    try:
        deck = read_deck(args.source)
        content = render_lecture(deck, args.label, args.source.parent)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{args.source}: {error}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as stage:
        path = Path(stage) / "lecture.pdf"
        path.write_bytes(content)
        path.replace(args.output)
    print(f"{args.output} ({len(deck['slides']) + 1} slides)")


if __name__ == "__main__":
    main()
