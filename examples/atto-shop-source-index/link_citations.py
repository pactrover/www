#!/usr/bin/env python3
"""Make citations clickable in your copy of one immutable Shop download."""

import argparse
import hashlib
from pathlib import Path
import re

INPUT_SHA256 = "b9355d69f8209800303ec0cbcb9951dca45d290558b227572e51e1c6dbafdba9"
SOURCES = "\n## Sources\n"
ROW = re.compile(r"^\[(\d+)\] (https://[^\s<>|\\\[\]]+) (— .+)$", re.MULTILINE)
CITE = re.compile(r"\[(\d+)\]")


def link_citations(text):
    body, separator, sources = text.partition(SOURCES)
    if not separator:
        raise ValueError("Missing Sources heading.")
    rows = list(ROW.finditer(sources))
    urls = {row[1]: row[2] for row in rows}
    if not rows or len(rows) != len(urls):
        raise ValueError("Missing or duplicate numbered sources.")

    def to_link(match):
        number = match[1]
        if number not in urls:
            raise ValueError(f"No source for citation [{number}].")
        return rf"[\[{number}\]](<{urls[number]}>)"

    body, count = CITE.subn(to_link, body)
    sources = ROW.sub(lambda row: f"[{row[1]}] <{row[2]}> {row[3]}", sources)
    return body + separator + sources, count, len(urls)


def convert(source, output):
    original = source.read_bytes()
    if hashlib.sha256(original).hexdigest() != INPUT_SHA256:
        raise ValueError("Input does not match the original November 18 Markdown download. Use an unedited copy of that file, not the CSV or another revision.")
    markdown, count, sources = link_citations(original.decode("utf-8"))
    with output.open("xb") as file:
        file.write(markdown.encode("utf-8"))
    return count, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("download", type=Path, help="original crypto-node-source-index.md")
    parser.add_argument("output", type=Path, help="new Markdown file; must not exist")
    args = parser.parse_args()
    try:
        count, sources = convert(args.download, args.output)
    except (OSError, ValueError) as err:
        parser.exit(1, f"Could not write linked copy: {err}\n")
    print(f"Linked {count} citations to {sources} sources in {args.output}.")


if __name__ == "__main__":
    main()
