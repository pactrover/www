from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_readme_section_links import directory_section, inline_links


class SectionLinkTest(unittest.TestCase):
    def test_find_the_two_redirect_forms_and_keep_line_numbers(self):
        text = (
            "# Guide\n"
            "[History](examples/applicant/#history)\n"
            'See [`version`](<examples/applicant#version> "Details").\n'
        )
        self.assertEqual(list(inline_links(text)), [
            (2, "examples/applicant/#history"),
            (3, "examples/applicant#version"),
        ])

    def test_ignore_literal_link_examples(self):
        text = (
            "Use `[example](examples/applicant/#history)` as a bad example.\n"
            "````md\n```\n[backticks](examples/applicant/#history)\n````\n"
            "~~~md\n[tildes](examples/applicant/#history)\n~~~   \n"
            r"\[escaped](examples/applicant/#history)" "\n"
            "[real link](examples/applicant/README.md#history)\n"
        )
        self.assertEqual(list(inline_links(text)), [
            (10, "examples/applicant/README.md#history"),
        ])

    def test_classify_destinations_from_root_and_nested_guides(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            guide = root / "examples" / "applicant"
            guide.mkdir(parents=True)
            for source, prefix in ((root / "README.md", "examples/"),
                                   (guide / "README.md", "../")):
                for destination in (f"{prefix}applicant/#history", f"{prefix}applicant#history"):
                    with self.subTest(source=source, destination=destination):
                        self.assertTrue(directory_section(root, source, destination))
                for destination in (
                    f"{prefix}applicant/README.md#history", f"{prefix}applicant/",
                    "#history", "https://docs.example.org/commands/#blocks_info",
                    "//docs.example.org/commands/#blocks_info", "/tasks/#application",
                ):
                    with self.subTest(source=source, destination=destination):
                        self.assertFalse(directory_section(root, source, destination))


if __name__ == "__main__":
    unittest.main()