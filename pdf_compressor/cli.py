"""Command line: compress the upload folder, or the files given."""

import argparse
import sys
from pathlib import Path

import pymupdf

from . import settings
from .compressor import CompressionError, compress_pdf


def main(arguments: list[str] | None = None) -> int:
    args = _parse_arguments(arguments)
    # File names may hold characters the Windows console cannot show.
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    pymupdf.TOOLS.mupdf_display_errors(False)

    jobs = _plan_jobs(args.files, args.output)
    if not jobs:
        print(f"No PDFs found. Put them in:\n  {settings.UPLOAD_FOLDER}\nand run this again.")
        return 1

    failures = total_before = total_after = 0
    for source, output in jobs:
        print(f"{source.name} ... ", end="", flush=True)
        try:
            result = compress_pdf(source, output, args.level, args.password)
        except CompressionError as error:
            failures += 1
            print(f"FAILED: {error}")
            continue
        total_before += result.original_size
        total_after += result.compressed_size
        print(
            f"{_readable(result.original_size)} -> {_readable(result.compressed_size)}"
            f" ({result.percent_saved:.1f}% smaller)"
        )
        for note in result.notes:
            print(f"    note: {note}")

    done = len(jobs) - failures
    print(f"\n{done} of {len(jobs)} done, {_readable(total_before - total_after)} saved.")
    if done:
        print(f"Results are in: {args.output}")
    return 1 if failures else 0


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="compress_pdfs.py",
        description="Compress PDFs as far as possible while keeping their contents intact.",
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help=f"PDFs to compress (default: everything in {settings.UPLOAD_FOLDER.name})",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=settings.OUTPUT_FOLDER,
        help=f"folder for the results (default: {settings.OUTPUT_FOLDER.name})",
    )
    parser.add_argument(
        "-l",
        "--level",
        choices=list(settings.LEVELS),
        default=settings.DEFAULT_LEVEL,
        help="how hard to compress images (default: %(default)s)",
    )
    parser.add_argument("-p", "--password", help="password for protected PDFs")
    return parser.parse_args(arguments)


def _plan_jobs(files: list[Path], output_folder: Path) -> list[tuple[Path, Path]]:
    """Pair every source with its output, keeping upload subfolders."""
    if files:
        sources = [(file, Path()) for file in files]
    else:
        upload = settings.UPLOAD_FOLDER
        sources = [
            (file, file.parent.relative_to(upload))
            for file in sorted(upload.rglob("*"))
            if file.is_file() and file.suffix.lower() == ".pdf"
        ]

    jobs, used = [], set()
    for source, subfolder in sources:
        stem = source.stem + settings.OUTPUT_SUFFIX
        output, number = output_folder / subfolder / f"{stem}.pdf", 2
        while str(output).lower() in used:  # same file name from two folders
            output = output_folder / subfolder / f"{stem}_{number}.pdf"
            number += 1
        used.add(str(output).lower())
        jobs.append((source, output))
    return jobs


def _readable(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024**2:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024**2:.2f} MB"
