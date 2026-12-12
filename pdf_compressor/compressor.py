"""Compress one PDF: build several versions, keep the smallest safe one."""

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from . import settings
from .safety_checks import find_problems, is_signed


class CompressionError(Exception):
    """The PDF could not be processed; nothing was written."""


@dataclass
class CompressionResult:
    source: Path
    output: Path
    original_size: int
    compressed_size: int
    notes: list[str] = field(default_factory=list)

    @property
    def percent_saved(self) -> float:
        return 100 * (1 - self.compressed_size / self.original_size)


def compress_pdf(
    source: Path,
    output: Path,
    level: str = settings.DEFAULT_LEVEL,
    password: str | None = None,
) -> CompressionResult:
    """Write the smallest safe version of `source` to `output`.

    `source` is never modified. If nothing smaller passes the safety checks,
    `output` is an exact copy of it.
    """
    source, output = Path(source), Path(output)
    if source.resolve() == output.resolve():
        raise CompressionError("the output would overwrite the original")
    try:
        original_bytes = source.read_bytes()
    except OSError as error:
        raise CompressionError(f"cannot read the file: {error}") from error

    notes: list[str] = []
    try:
        with _open(original_bytes, password) as original:
            if original.is_repaired:
                notes.append("the original is damaged; check the result before relying on it")
            if is_signed(original):
                notes.append("digitally signed, so copied unchanged to keep the signature valid")
                best = original_bytes
            else:
                best = _smallest_safe_version(original, original_bytes, level, password)
                if best is original_bytes:
                    notes.append("no smaller safe version found, so copied unchanged")
    except (RuntimeError, ValueError) as error:  # MuPDF errors are RuntimeErrors
        raise CompressionError(f"cannot process the PDF: {error}") from error

    _write_atomically(output, best)
    return CompressionResult(source, output, len(original_bytes), len(best), notes)


def _open(data: bytes, password: str | None) -> pymupdf.Document:
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass and not doc.authenticate(password or ""):
        doc.close()
        raise CompressionError(
            "wrong password" if password else "password protected; use --password"
        )
    if doc.page_count == 0:
        doc.close()
        raise CompressionError("the PDF has no pages")
    return doc


def _smallest_safe_version(
    original: pymupdf.Document, original_bytes: bytes, level: str, password: str | None
) -> bytes:
    images = settings.LEVELS[level]
    # Editable form fields may need characters that are not on the page yet.
    font_choices = [False] if original.is_form_pdf else [True, False]
    image_choices = [(None, False)]
    if images:
        image_choices += [(images, False), (images, True)]

    candidates = []
    for subset_fonts in font_choices:
        for image_settings, recompress_bitonal in image_choices:
            try:
                candidates.append(
                    _build_version(
                        original_bytes, password, subset_fonts, image_settings, recompress_bitonal
                    )
                )
            except (RuntimeError, ValueError):
                continue  # this technique does not work here; others may

    for candidate in sorted(candidates, key=len):
        if len(candidate) >= len(original_bytes):
            break
        with _open(candidate, password) as compressed:
            if not find_problems(original, compressed):
                return candidate
    return original_bytes


def _build_version(
    data: bytes,
    password: str | None,
    subset_fonts: bool,
    images: settings.ImageSettings | None,
    recompress_bitonal: bool,
) -> bytes:
    with _open(data, password) as doc:
        for page in doc:  # embedded page thumbnails; viewers make their own
            doc.xref_set_key(page.xref, "Thumb", "null")
        if images:
            doc.rewrite_images(
                dpi_threshold=images.threshold_dpi,
                dpi_target=images.target_dpi,
                quality=images.jpeg_quality,
                bitonal=False,
            )
        if recompress_bitonal:
            doc.rewrite_images(
                dpi_threshold=settings.BITONAL_THRESHOLD_DPI,
                dpi_target=settings.BITONAL_TARGET_DPI,
                color=False,
                gray=False,
            )
        if subset_fonts:
            doc.subset_fonts()
        return doc.tobytes(
            garbage=4,  # drop unused objects and merge duplicates
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            use_objstms=1,
            compression_effort=100,
            encryption=pymupdf.PDF_ENCRYPT_KEEP,
        )


def _write_atomically(output: Path, data: bytes) -> None:
    """Write via a temporary file so a crash never leaves half a PDF."""
    temporary = None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as file:
            temporary = file.name
            file.write(data)
        os.replace(temporary, output)
    except OSError as error:
        if temporary:
            Path(temporary).unlink(missing_ok=True)
        raise CompressionError(f"cannot write {output}: {error}") from error
