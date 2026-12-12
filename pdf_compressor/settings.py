"""Folder locations and compression levels."""

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UPLOAD_FOLDER = PROJECT_ROOT / "1_upload_pdfs_here"
OUTPUT_FOLDER = PROJECT_ROOT / "2_compressed_pdfs"
OUTPUT_SUFFIX = "_compressed"


@dataclass(frozen=True)
class ImageSettings:
    """How colour and grey images are re-encoded (as JPEG)."""

    target_dpi: int
    threshold_dpi: int  # only images sharper than this are scaled down
    jpeg_quality: int


# None means the images are left exactly as they are.
LEVELS: dict[str, ImageSettings | None] = {
    "maximum": ImageSettings(target_dpi=120, threshold_dpi=130, jpeg_quality=40),
    "balanced": ImageSettings(target_dpi=150, threshold_dpi=180, jpeg_quality=70),
    "lossless": None,
}
DEFAULT_LEVEL = "maximum"

# Black-and-white scans are mostly text, so they keep a much higher resolution.
BITONAL_TARGET_DPI = 300
BITONAL_THRESHOLD_DPI = 330
