# -*- coding: utf-8 -*-
"""Fill in the page numbers on the contents page of FinalReport_Draft.docx.

python-docx can open a Word TOC field but cannot paginate, and the page numbers
are only knowable once the document has been laid out.  So this builds the
document, lays it out with LibreOffice, reads back which page each heading
landed on, and builds it again with those numbers written into the field's
cached result.

Adding the lines pushes the later pages down, which changes the answer, so it
repeats until two passes agree -- usually three.

    python make_toc.py

Word still owns the field: Ctrl+A then F9 repaginates it properly there.  The
numbers written here are what the reader sees before anyone does that, and they
are read off a real render rather than guessed.
"""
import io
import json
import os
import subprocess
import sys

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
DOCX = os.path.join(HERE, "FinalReport_Draft.docx")
PDF = os.path.join(HERE, "FinalReport_Draft.pdf")
PAGES_JSON = os.path.join(HERE, "toc_pages.json")
SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.exe"

# The first line of chapter 1's body: the page it is on is where the contents
# page stops and the document proper starts, so entries are never matched
# against the contents page itself.
BODY_START = "BNK MUSICMALL เป็นร้านเครื่องดนตรี"
MAX_PASSES = 5


def norm(s):
    return " ".join(s.split())


def build():
    r = subprocess.run([sys.executable, os.path.join(HERE, "build_report.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit("build_report.py failed")
    return r.stdout.strip().splitlines()[-2:]


def render():
    if os.path.exists(PDF):
        os.remove(PDF)
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf",
                    "--outdir", HERE, DOCX], capture_output=True)
    if not os.path.exists(PDF):
        raise SystemExit("LibreOffice produced no PDF")


def page_numbers(entries):
    doc = pymupdf.open(PDF)
    text = [norm(p.get_text()) for p in doc]
    doc.close()

    start = next((i for i, t in enumerate(text) if norm(BODY_START) in t), None)
    if start is None:
        raise SystemExit("could not find where the body starts")

    # Anything listed before chapter 1 is front matter and lives on the pages
    # ahead of the contents page; everything else is searched from the body on,
    # so a heading is never matched against its own line in the contents.
    pages, cursor = {}, 0
    in_body = False
    for title, level in entries:
        probe = norm(title.replace("\t", " "))
        if not in_body and probe.startswith("บทที่ 1"):
            in_body, cursor = True, start
        window = range(cursor, start if not in_body else len(text))
        hit = next((i for i in window if probe in text[i]), None)
        if hit is None:
            sys.stderr.write("not found in the render: %s\n" % probe[:40])
            continue
        pages[title] = hit + 1          # printed page numbers count the cover
        cursor = hit
    return pages


def entries_from_build():
    """The heading list the build just recorded on its way through."""
    return json.load(io.open(os.path.join(HERE, "toc_entries.json"), encoding="utf-8"))


if __name__ == "__main__":
    previous = None
    for attempt in range(1, MAX_PASSES + 1):
        build()
        render()
        entries = [(t, l) for t, l in entries_from_build() if l <= 2]
        pages = page_numbers(entries)
        print("pass %d: %d entries, last page %s"
              % (attempt, len(pages), max(pages.values()) if pages else "-"))
        if pages == previous:
            print("page numbers settled")
            break
        previous = pages
        io.open(PAGES_JSON, "w", encoding="utf-8").write(
            json.dumps(pages, ensure_ascii=False, indent=1))
    else:
        print("still moving after %d passes - using the last set" % MAX_PASSES)

    build()
    render()
    print("done:", DOCX)
