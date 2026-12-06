"""Catch directory targets on ordinary inline README section links.

This checks single-line inline links in the root and example READMEs.
It is not a Markdown parser, anchor validator, or crawler: reference links,
raw HTML, and multi-line destinations are outside its scope.
"""

import argparse
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")
LINK = re.compile(
    r"(?<!\\)\[[^\[\]]*\]\(\s*(?:<([^>]+)>|([^\s)]+))"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)


def inline_links(markdown):
    fence = None
    for number, line in enumerate(markdown.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            if marker:
                run, rest = marker.groups()
                if run[0] == fence[0] and len(run) >= len(fence) and not rest.strip():
                    fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        for match in LINK.finditer(INLINE_CODE.sub("code", line)):
            yield number, match[1] or match[2]


def directory_section(root, source, destination):
    try:
        url = urlsplit(destination)
    except ValueError:
        return False  # Not an ordinary relative Markdown link.
    path = unquote(url.path)
    if url.scheme or url.netloc or not url.fragment or not path or path.startswith("/"):
        return False
    target = (source.parent / path).resolve()
    return target.is_relative_to(root) and (path.endswith("/") or target.is_dir())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    root = parser.parse_args().root.resolve()
    paths = [root / "README.md", *sorted((root / "examples").rglob("README.md"))]
    failures = 0
    for source in paths:
        for number, destination in inline_links(source.read_text(encoding="utf-8")):
            if directory_section(root, source, destination):
                failures += 1
                print(f"{source.relative_to(root)}:{number}: {destination}: "
                      "link to a file such as README.md before the #section")
    print(f"Checked {len(paths)} README files: {failures} directory section link(s).")
    return int(failures != 0)


if __name__ == "__main__":
    raise SystemExit(main())