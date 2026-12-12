"""Run with: python -m unittest"""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf
from PIL import Image, ImageFilter

from pdf_compressor import cli, compressor, settings
from pdf_compressor.compressor import CompressionError, compress_pdf
from pdf_compressor.safety_checks import find_problems


def photo(mode: str = "RGB", size=(1600, 1200)) -> bytes:
    """A noisy but photo-like picture, stored losslessly."""
    noise = Image.frombytes("RGB", (160, 120), os.urandom(160 * 120 * 3))
    picture = noise.resize(size).filter(ImageFilter.GaussianBlur(3)).convert(mode)
    buffer = io.BytesIO()
    picture.save(buffer, "PNG")
    return buffer.getvalue()


def rich_document() -> pymupdf.Document:
    """A PDF using every feature the compressor promises to keep."""
    doc = pymupdf.open()
    for number in (1, 2):
        page = doc.new_page()
        page.insert_text((72, 60), f"Page {number}: the quick brown fox")
        page.insert_image(pymupdf.Rect(72, 100, 372, 325), stream=photo())
    page = doc[0]
    page.insert_link(
        {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(72, 50, 200, 70), "uri": "https://example.com"}
    )
    page.add_text_annot((400, 60), "a reviewer comment")
    doc.set_toc([[1, "First", 1], [1, "Second", 2]])
    doc.set_metadata({"title": "Quarterly report", "author": "Someone"})
    doc.embfile_add("data.csv", b"a,b\n1,2\n")
    return doc


class CompressorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.source = self.folder / "in.pdf"
        self.output = self.folder / "out" / "in_compressed.pdf"

    def assert_contents_kept(self, password=None):
        with pymupdf.open(self.source) as before, pymupdf.open(self.output) as after:
            if password:
                before.authenticate(password)
                self.assertTrue(after.needs_pass)
                after.authenticate(password)
            self.assertEqual(find_problems(before, after), [])

    def test_every_level_shrinks_and_keeps_contents(self):
        rich_document().save(self.source)
        original = self.source.read_bytes()
        sizes = {}
        for level in settings.LEVELS:
            with self.subTest(level=level):
                result = compress_pdf(self.source, self.output, level)
                sizes[level] = result.compressed_size
                self.assertEqual(result.compressed_size, self.output.stat().st_size)
                self.assertLess(result.compressed_size, len(original))
                self.assert_contents_kept()
        self.assertLess(sizes["maximum"], sizes["balanced"])
        self.assertLess(sizes["balanced"], sizes["lossless"])
        self.assertEqual(self.source.read_bytes(), original)

    def test_lossless_keeps_image_pixels(self):
        rich_document().save(self.source)
        compress_pdf(self.source, self.output, "lossless")
        with pymupdf.open(self.source) as before, pymupdf.open(self.output) as after:
            pixels = [
                pymupdf.Pixmap(doc, doc[0].get_images()[0][0]).samples for doc in (before, after)
            ]
        self.assertEqual(*pixels)

    def test_black_and_white_scan(self):
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(page.rect, stream=photo("1", (2550, 3300)))
        doc.save(self.source)
        result = compress_pdf(self.source, self.output)
        self.assertLessEqual(result.compressed_size, result.original_size)
        self.assert_contents_kept()

    def test_form_fields_are_kept(self):
        doc = rich_document()
        widget = pymupdf.Widget()
        widget.field_name = "name"
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        widget.field_value = "Ada"
        widget.rect = pymupdf.Rect(72, 400, 300, 420)
        doc[0].add_widget(widget)
        doc.save(self.source)
        self.assertGreater(compress_pdf(self.source, self.output).percent_saved, 0)
        self.assert_contents_kept()
        with pymupdf.open(self.output) as after:
            self.assertEqual([w.field_value for w in after[0].widgets()], ["Ada"])

    def test_password_protection_is_kept(self):
        rich_document().save(
            self.source, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="open", owner_pw="own"
        )
        for wrong in (None, "nope"):
            with self.assertRaises(CompressionError):
                compress_pdf(self.source, self.output, password=wrong)
        self.assertFalse(self.output.exists())
        self.assertGreater(compress_pdf(self.source, self.output, password="open").percent_saved, 0)
        self.assert_contents_kept("open")

    def test_signed_pdf_is_copied_unchanged(self):
        rich_document().save(self.source)
        with mock.patch.object(compressor, "is_signed", return_value=True):
            compress_pdf(self.source, self.output)
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_unsafe_versions_are_never_used(self):
        rich_document().save(self.source)
        with mock.patch.object(compressor, "find_problems", return_value=["text changed"]):
            compress_pdf(self.source, self.output)
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_compressing_twice_never_grows(self):
        rich_document().save(self.source)
        first = compress_pdf(self.source, self.output)
        second = compress_pdf(self.output, self.folder / "again.pdf")
        self.assertLessEqual(second.compressed_size, first.compressed_size)

    def test_bad_input_is_reported(self):
        self.source.write_bytes(b"this is not a pdf")
        for source, output in (
            (self.source, self.output),
            (self.folder / "missing.pdf", self.output),
            (self.source, self.source),
        ):
            with self.assertRaises(CompressionError):
                compress_pdf(source, output)
        self.assertFalse(self.output.exists())


class SafetyCheckTests(unittest.TestCase):
    def test_each_kind_of_loss_is_detected(self):
        def cover_image(doc):
            doc[1].draw_rect(pymupdf.Rect(72, 100, 372, 325), color=(1, 1, 1), fill=(1, 1, 1))

        losses = {
            "page count": lambda doc: doc.delete_page(1),
            "bookmarks": lambda doc: doc.set_toc([]),
            "metadata": lambda doc: doc.set_metadata({}),
            "attachments": lambda doc: doc.embfile_del("data.csv"),
            "links": lambda doc: doc[0].delete_link(doc[0].get_links()[0]),
            "annotations": lambda doc: doc[0].delete_annot(next(doc[0].annots())),
            "text": lambda doc: doc[0].insert_text((72, 500), "extra"),
            "appearance": cover_image,
        }
        original = pymupdf.open(stream=rich_document().tobytes())
        for name, damage in losses.items():
            with self.subTest(name):
                damaged = pymupdf.open(stream=original.tobytes())
                damage(damaged)
                self.assertIn(name, " ".join(find_problems(original, damaged)))


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.upload = Path(folder.name) / "upload"
        self.results = Path(folder.name) / "results"
        self.upload.mkdir()
        patcher = mock.patch.object(settings, "UPLOAD_FOLDER", self.upload)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *arguments):
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(stdout):
            code = cli.main([*map(str, arguments), "-o", str(self.results)])
            stdout.seek(0)
            return code, stdout.read()

    def test_empty_upload_folder_explains_what_to_do(self):
        code, text = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn(str(self.upload), text)

    def test_uploads_are_compressed_and_one_failure_does_not_stop_the_rest(self):
        (self.upload / "a_broken.pdf").write_bytes(b"not a pdf")
        (self.upload / "client").mkdir()
        rich_document().save(self.upload / "client" / "Report.PDF")
        code, text = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("FAILED", text)
        self.assertIn("1 of 2 done", text)
        self.assertTrue((self.results / "client" / "Report_compressed.pdf").exists())

    def test_same_names_do_not_overwrite_each_other(self):
        files = [self.upload / name / "report.pdf" for name in ("a", "b")]
        for file in files:
            file.parent.mkdir()
            rich_document().save(file)
        self.assertEqual(self.run_cli(*files)[0], 0)
        self.assertEqual(
            sorted(path.name for path in self.results.iterdir()),
            ["report_compressed.pdf", "report_compressed_2.pdf"],
        )


if __name__ == "__main__":
    unittest.main()
