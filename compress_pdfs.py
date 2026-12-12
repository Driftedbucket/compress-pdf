"""Run this file to compress every PDF in 1_upload_pdfs_here."""

import sys

from pdf_compressor.cli import main

if __name__ == "__main__":
    sys.exit(main())
