"""Reproduce the Gate 5 report without changing the paper or its mappings.

The review lists the first 30 of 33 unused entries. Reading-order extraction
with hyphens preserved reproduces those exact locations; the default adds six
hyphenation findings. Layout extraction preserves the table cells.
This comparison is diagnostic. CI runs unmodified osaudit separately first.
"""
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from osaudit import _config, _numbers, _pdf


ROOT = Path(__file__).resolve().parents[3]
REPORTED_LINES = [
    2508, 3677, 3691, 3705, 3719, 3733, 3747, 3754, 4566, 4573,
    4580, 4657, 4671, 4685, 4706, 4727, 4755, 4783, 4804, 4811,
    4839, 4867, 4888, 4895, 4902, 4916, 4923, 4951, 4965, 4972,
]
# These three findings complete the locally reproduced set; the review displays
# only its first 30 entries. The exact PDF and configuration are immutable here.
REMAINING_LINES = [4979, 4986, 5021]
DEHYPHENATED_ALLOW_LINES = [842, 1577, 1640, 1717, 2648]


class PdfExtractionCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = _config.load(ROOT)
        exe = shutil.which("pdftotext")
        if exe is None:
            raise RuntimeError("Install Poppler's pdftotext before running this test")
        help_run = subprocess.run([exe, "-h"], capture_output=True, text=True)
        help_text = help_run.stdout + help_run.stderr
        cls.texts = {
            "layout": _pdf.text_of(cls.cfg.pdf),
            "reading_order": subprocess.check_output(
                [exe, str(cls.cfg.pdf), "-"], text=True),
        }
        # Older Poppler versions do not expose the hyphen-preservation option.
        # Their default reading-order output has five additional unused entries
        # and one joined identifier (0409). Check that exact variant as well.
        if "-remove-hyphens" in help_text:
            cls.texts["reading_order_keep_hyphens"] = subprocess.check_output(
                [exe, "-remove-hyphens", "none", str(cls.cfg.pdf), "-"], text=True)
        cls.findings = {}
        for name, text in cls.texts.items():
            # Only the PDF text is substituted for this controlled comparison.
            # The checker, configuration, published PDF, and results stay intact.
            with patch.object(_pdf, "text_of", return_value=text):
                cls.findings[name] = _numbers.check(cls.cfg)
        version = subprocess.run([exe, "-v"], capture_output=True, text=True)
        print((version.stdout + version.stderr).splitlines()[0], flush=True)
        print("Numeric findings: " + ", ".join(
            f"{name}={len(found)}" for name, found in cls.findings.items()), flush=True)

    def test_layout_has_no_numeric_findings(self):
        self.assertEqual([], self.findings["layout"])

    def test_reading_order_findings_match_each_extraction_mode(self):
        reported = {("osaudit.toml", line, "numbers/unused")
                    for line in REPORTED_LINES + REMAINING_LINES}
        extra = {("osaudit.toml", line, "numbers/unused")
                 for line in DEHYPHENATED_ALLOW_LINES}
        extra.add(("paper/published.pdf", 13, "numbers/untraced"))
        for name, findings in self.findings.items():
            if name == "layout":
                continue
            with self.subTest(extraction=name):
                expected = reported | extra if name == "reading_order" else reported
                actual = [(f.file, f.line, f.rule) for f in findings]
                self.assertCountEqual(expected, actual)

    def test_layout_keeps_the_repeated_table_value(self):
        counts = {}
        for name, text in self.texts.items():
            counts[name] = sum(
                n.line == 20 and n.text == "0.84"
                for n in _pdf.numbers("paper/published.pdf", text))
        self.assertEqual({name: 2 if name == "layout" else 1
                          for name in self.texts}, counts)


if __name__ == "__main__":
    unittest.main()
