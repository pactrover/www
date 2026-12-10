import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import link_citations as tool

SAMPLE = (
    "A claim.[1][4]\n\n| Result |\n|---|\n| A finding.[4] |\n\n## Sources\n"
    "[1] https://example.com/a — primary\n[4] https://example.org/b?x=1&y=2 — supporting\n"
)


class LinkCitationsTest(unittest.TestCase):
    def test_public_checksums_cover_both_downloads_and_match_the_converter(self):
        rows = (Path(__file__).with_name("SHA256SUMS")).read_text(encoding="ascii").splitlines()
        self.assertEqual(len(rows), 2)
        checksums = {}
        for row in rows:
            self.assertRegex(row, r"\A[0-9a-f]{64}  crypto-node-source-index\.(?:md|csv)\Z")
            digest, filename = row.split("  ", 1)
            checksums[filename] = digest
        self.assertEqual(set(checksums), {"crypto-node-source-index.md", "crypto-node-source-index.csv"})
        self.assertEqual(checksums["crypto-node-source-index.md"], tool.INPUT_SHA256)

    def test_adjacent_links_table_and_sources(self):
        markdown, citations, sources = tool.link_citations(SAMPLE)
        self.assertEqual((citations, sources), (3, 2))
        self.assertIn(r"A claim.[\[1\]](<https://example.com/a>)[\[4\]](<https://example.org/b?x=1&y=2>)", markdown)
        self.assertIn(r"| A finding.[\[4\]](<https://example.org/b?x=1&y=2>) |", markdown)
        self.assertIn("[1] <https://example.com/a> — primary\n", markdown)

    def test_missing_source_heading(self):
        with self.assertRaisesRegex(ValueError, "Missing Sources"):
            tool.link_citations("A claim.[1]\n")

    def test_unmapped_citation(self):
        with self.assertRaisesRegex(ValueError, r"No source for citation \[99\]"):
            tool.link_citations(SAMPLE.replace("claim.[1]", "claim.[99]"))

    def test_duplicate_source_id(self):
        with self.assertRaisesRegex(ValueError, "duplicate numbered sources"):
            tool.link_citations(SAMPLE + "[1] https://example.net/c — duplicate\n")

    def test_changed_input_creates_no_output(self):
        with tempfile.TemporaryDirectory() as root:
            source, out = Path(root) / "input", Path(root) / "output"
            source.write_bytes(b"not the download")
            with self.assertRaisesRegex(ValueError, "does not match"):
                tool.convert(source, out)
            self.assertFalse(out.exists())

    def test_never_overwrite_an_existing_file_or_the_input(self):
        with tempfile.TemporaryDirectory() as root:
            source, out = Path(root) / "input", Path(root) / "output"
            original = SAMPLE.encode()
            source.write_bytes(original)
            digest = hashlib.sha256(original).hexdigest()
            with patch.object(tool, "INPUT_SHA256", digest):
                self.assertEqual(tool.convert(source, out), (3, 2))
                saved = out.read_bytes()
                for existing in (source, out):
                    with self.assertRaises(FileExistsError):
                        tool.convert(source, existing)
                self.assertEqual(out.read_bytes(), saved)
                self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
