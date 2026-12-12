"""Compare a compressed PDF with its original and report anything lost."""

import hashlib

import pymupdf
from PIL import Image, ImageChops

# Pages are rendered, averaged into small blocks and compared. Averaging hides
# harmless JPEG noise, while missing text or images still stands out.
RENDER_DPI = 72
BLOCK_SIZE = 8
MAX_BLOCK_DIFFERENCE = 25  # out of 255


def find_problems(original: pymupdf.Document, compressed: pymupdf.Document) -> list[str]:
    """Return a description of every difference found; empty means safe."""
    if original.page_count != compressed.page_count:
        return [f"page count changed ({original.page_count} -> {compressed.page_count})"]

    before, after = _document_contents(original), _document_contents(compressed)
    problems = [f"{name} changed" for name in before if before[name] != after[name]]

    for number, (old_page, new_page) in enumerate(zip(original, compressed), start=1):
        before, after = _page_contents(old_page), _page_contents(new_page)
        problems += [
            f"page {number}: {name} changed" for name in before if before[name] != after[name]
        ]
        if _looks_different(old_page, new_page):
            problems.append(f"page {number}: appearance changed")
    return problems


def is_signed(doc: pymupdf.Document) -> bool:
    """True if rewriting the file would invalidate a digital signature."""
    flags = doc.get_sigflags()  # -1 when the document has no form
    if flags > 0 and flags & 2:
        return True
    return any(
        widget.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE and widget.is_signed
        for page in doc
        for widget in page.widgets()
    )


def _document_contents(doc: pymupdf.Document) -> dict:
    # "encryption" and "format" describe the container, not the contents.
    metadata = {k: v for k, v in doc.metadata.items() if k not in ("encryption", "format")}
    return {
        "metadata": metadata,
        "XML metadata": doc.get_xml_metadata(),
        "bookmarks": doc.get_toc(),
        "attachments": {
            name: hashlib.sha256(doc.embfile_get(name)).hexdigest()
            for name in doc.embfile_names()
        },
        "layers": sorted(layer["name"] for layer in doc.get_ocgs().values()),
        "page labels": doc.get_page_labels(),
    }


def _page_contents(page: pymupdf.Page) -> dict:
    return {
        "size": (_rounded(page.rect), page.rotation),
        "text": page.get_text(),
        "links": [
            (link["kind"], _rounded(link["from"]), link.get("uri"), link.get("page"))
            for link in page.get_links()
        ],
        "annotations": [
            (annot.type[0], _rounded(annot.rect), annot.info.get("content"))
            for annot in page.annots()
        ],
        "form fields": [
            (widget.field_name, widget.field_type, widget.field_value)
            for widget in page.widgets()
        ],
    }


def _rounded(rect) -> tuple:
    return tuple(round(value, 1) for value in rect)


def _looks_different(old_page: pymupdf.Page, new_page: pymupdf.Page) -> bool:
    difference = ImageChops.difference(_block_averages(old_page), _block_averages(new_page))
    return max(high for _, high in difference.getextrema()) > MAX_BLOCK_DIFFERENCE


def _block_averages(page: pymupdf.Page) -> Image.Image:
    pixmap = page.get_pixmap(dpi=RENDER_DPI, colorspace=pymupdf.csRGB, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    return image.reduce(BLOCK_SIZE)
