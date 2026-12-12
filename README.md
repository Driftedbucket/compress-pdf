# compress-pdf

A Python tool that makes PDFs as small as it safely can. It runs entirely on
your computer, never changes your original files, and checks every result
against the original before saving it.

## Quick start

You need Python 3.10 or newer.

```
git clone https://github.com/Driftedbucket/compress-pdf.git
cd compress-pdf
python -m pip install -r requirements.txt
```

Then:

1. **Put your PDFs in `1_upload_pdfs_here/`.** Subfolders are fine.
2. **Run** `python compress_pdfs.py`
3. **Collect the results from `2_compressed_pdfs/`.** `report.pdf` becomes
   `report_compressed.pdf`. Running again replaces earlier results.

```
scan.pdf ... 5.88 MB -> 603.0 KB (90.0% smaller)

1 of 1 done, 5.29 MB saved.
```

Git ignores everything you put in these two folders, so your documents are not
committed by accident.

## Options

| What you want | Command |
| --- | --- |
| Compress specific files | `python compress_pdfs.py report.pdf "C:\My Files\scan.pdf"` |
| Save somewhere else | `python compress_pdfs.py -o D:\smaller` |
| Choose a compression level | `python compress_pdfs.py --level balanced` |
| Open a protected PDF | `python compress_pdfs.py secret.pdf --password "..."` |

A password typed on the command line may be stored in your terminal's history.

### Compression levels

Text and vector drawings stay sharp at every level; only images differ.

| Level | Colour and grey images | Use it for |
| --- | --- | --- |
| `maximum` (default) | about 120 DPI, JPEG quality 40 | Smallest file; reading on screen, email |
| `balanced` | about 150 DPI, JPEG quality 70 | Printing, photos that matter |
| `lossless` | unchanged | Archiving, when no image quality may be lost |

`maximum` and `balanced` permanently reduce image detail in the compressed
copy, so keep your original if you may need it.

## How it keeps your contents safe

The tool builds several versions using different techniques: removing unused
and duplicate data, trimming fonts to the characters used, and recompressing
images. It keeps the **smallest one that passes every check**:

- same number, size and rotation of pages
- same text, links, comments and form fields
- same bookmarks, attachments, layers, page labels and document details
- every page still looks the same (pages are rendered and compared)

If no smaller version passes, you get an exact copy of the original.

Special cases:

- **Digitally signed PDFs** are copied unchanged, because any edit would break
  the signature.
- **Password-protected PDFs** keep their password and permissions.
- **Damaged PDFs** are processed if possible, with a warning to check them.

## Limits

- PDFs that are already well compressed may barely shrink.
- The appearance check catches missing or altered content, not slight
  softening of images. Look over very small print in scans, or use `balanced`.
- The result may no longer conform to archival standards such as PDF/A.

## Project layout

```
compress-pdf/
├── 1_upload_pdfs_here/     put your PDFs here
├── 2_compressed_pdfs/      results appear here
├── compress_pdfs.py        the file you run
├── pdf_compressor/
│   ├── settings.py         folders and compression levels
│   ├── compressor.py       builds versions and picks the smallest safe one
│   ├── safety_checks.py    compares a result with its original
│   └── cli.py              command-line options and messages
├── tests/                  automated tests
└── requirements.txt        PyMuPDF and Pillow
```

## Running the tests

```
python -m unittest
```
