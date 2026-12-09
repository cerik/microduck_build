#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown -> PDF exporter (md -> docx -> pdf), built on md_to_docx.py.

The Markdown layout (A4, embedded images, table pagination, fonts) comes from
``md_to_docx.MarkdownToDocx``; this script only adds the docx -> pdf step:

    Microsoft Word (pywin32 COM)  ``Documents.Open`` + ``ExportAsFixedFormat``,
                                  one Word instance for the whole batch
    LibreOffice                   ``soffice --headless --convert-to pdf``

Default run (no arguments) exports the whole documentation tree in one shot:

    python tools/doc-export/md_to_pdf.py
        docs/**/*.md      (recursive)   -> docs-<sub>-<name>.pdf
        all into  docs/manual_pdf/

Every PDF is named ``<group dir>-<relative path>-<stem>.pdf`` with ``-`` as the
separator, so a flat output folder never collides.

Usage:
    python tools/doc-export/md_to_pdf.py                 # default set
    python tools/doc-export/md_to_pdf.py --top-only      # only top-level .md
    python tools/doc-export/md_to_pdf.py docs/bringup    # explicit dir (recursive)
    python tools/doc-export/md_to_pdf.py a.md b.md -o out
    python tools/doc-export/md_to_pdf.py --keep-docx     # keep staged .docx

Dependency: python-docx, plus pywin32 (Windows + Word) or LibreOffice.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parents[1]
sys.path.insert(0, str(TOOLS_DIR))

import md_to_docx as md2docx  # noqa: E402  (same folder, shared settings)

DEFAULT_OUT_DIR = Path("docs/manual_pdf")
# (path, recursive): the parts that make up the printed manual
DEFAULT_SOURCES = (
    (Path("docs"), True),
)


# ------------------------------------------------------------------ sources
def find_markdown(root: Path, recursive: bool) -> list[Path]:
    pattern = "**/*.md" if recursive else "*.md"
    return sorted(path for path in root.glob(pattern) if path.is_file())


def label_for(root: Path, md_path: Path) -> str:
    """Flat, collision-free stem: ``<root dir>-<sub dirs>-<stem>``."""
    rel = md_path.relative_to(root) if md_path.is_relative_to(root) else md_path
    return "-".join((root.name, *rel.with_suffix("").parts))


def collect(sources) -> list[tuple[str, Path]]:
    """[(pdf stem, md path)] in scan order, skipping missing roots."""
    items: list[tuple[str, Path]] = []
    seen: dict[str, Path] = {}
    for root, recursive in sources:
        if not root.exists():
            print(f"SKIP {root}: not found")
            continue
        if root.is_file():
            files = [root]
            label_root = root.parent
        else:
            files = find_markdown(root, recursive)
            label_root = root
        for md_path in files:
            label = label_for(label_root, md_path)
            if label in seen:
                print(f"SKIP {md_path}: same output name as {seen[label]}")
                continue
            seen[label] = md_path
            items.append((label, md_path))
    return items


# ------------------------------------------------------------- docx -> pdf
def find_soffice() -> Path | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return Path(found)
    candidates = (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        "/usr/bin/soffice",
        "/usr/local/bin/soffice",
    )
    for candidate in candidates:
        if Path(candidate).is_file():
            return Path(candidate)
    return None


class PdfExporter:
    """Convert .docx files to .pdf with Word (pywin32) or LibreOffice."""

    WD_EXPORT_FORMAT_PDF = 17
    WD_EXPORT_CREATE_HEADING_BOOKMARKS = 1

    def __init__(self):
        self.backend = ""
        self._word = None
        self._soffice: Path | None = None

    def _start(self) -> str:
        if self.backend:
            return self.backend
        word = self._dispatch_word()
        if word is not None:
            self._word = word
            self.backend = "word"
            return self.backend
        soffice = find_soffice()
        if soffice is not None:
            self._soffice = soffice
            self.backend = "soffice"
            return self.backend
        raise RuntimeError(
            "no docx->pdf engine: install Microsoft Word and "
            "'python -m pip install pywin32', or install LibreOffice")

    @staticmethod
    def _dispatch_word():
        """A hidden Word instance, or None when Word/pywin32 is missing."""
        try:
            import win32com.client
        except ImportError:
            return None
        try:
            word = win32com.client.DispatchEx("Word.Application")
        except Exception:                  # Word not installed/registered
            return None
        word.Visible = False
        word.DisplayAlerts = 0
        return word

    def convert(self, docx_path: Path, pdf_path: Path) -> Path:
        backend = self._start()
        if backend == "word":
            self._convert_word(docx_path, pdf_path)
        else:
            self._convert_soffice(docx_path, pdf_path)
        if not pdf_path.is_file():
            raise RuntimeError(f"{pdf_path.name} was not produced")
        return pdf_path

    def _convert_word(self, docx_path: Path, pdf_path: Path) -> None:
        doc = self._word.Documents.Open(str(docx_path), ReadOnly=True,
                                        AddToRecentFiles=False)
        try:
            doc.ExportAsFixedFormat(
                OutputFileName=str(pdf_path),
                ExportFormat=self.WD_EXPORT_FORMAT_PDF,
                OpenAfterExport=False,
                OptimizeFor=0,             # wdExportOptimizeForPrint
                Range=0,                   # wdExportAllDocument
                Item=0,                    # wdExportDocumentContent
                IncludeDocProps=True,
                KeepIRM=True,
                CreateBookmarks=self.WD_EXPORT_CREATE_HEADING_BOOKMARKS,
                DocStructureTags=True,
                BitmapMissingFonts=True,
                UseISO19005_1=False,
            )
        finally:
            doc.Close(0)                   # wdDoNotSaveChanges

    def _convert_soffice(self, docx_path: Path, pdf_path: Path) -> None:
        result = subprocess.run(
            [str(self._soffice), "--headless", "--norestore",
             "--convert-to", "pdf:writer_pdf_Export",
             "--outdir", str(pdf_path.parent), str(docx_path)],
            capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout).strip())

    def close(self) -> None:
        if self._word is not None:
            try:
                self._word.Quit()
            except Exception:              # Word already gone
                pass
            self._word = None


# -------------------------------------------------------------------- main
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export Markdown to PDF (md -> docx -> pdf). Without "
                    "arguments it exports docs/ (recursive) into "
                    f"{DEFAULT_OUT_DIR.as_posix()}.")
    parser.add_argument("src", nargs="*", type=Path,
                        help=".md files or directories (default: the manual set)")
    parser.add_argument("-o", "--out-dir", type=Path,
                        help=f"directory for the .pdf files "
                             f"(default: {DEFAULT_OUT_DIR.as_posix()})")
    parser.add_argument("--top-only", action="store_true",
                        help="scan only the top level of each source directory")
    parser.add_argument("--keep-docx", action="store_true",
                        help="keep the staged .docx files instead of deleting them")
    parser.add_argument("--no-figure-caption", action="store_true",
                        help="do not print the image alt text as a caption")
    parser.add_argument("--table-pagination", choices=("auto", "keep", "split"),
                        help="auto: short tables stay whole, long tables may break "
                             "across pages (default)")
    parser.add_argument("--keep-table-rows", type=int, metavar="N",
                        help="with --table-pagination auto, tables with up to N "
                             "rows stay on one page (default: 8)")
    args = parser.parse_args(argv)

    settings, used_config = md2docx.load_settings()

    if args.src:
        sources = [(path, not args.top_only) for path in args.src]
    else:
        sources = [(REPO_ROOT / rel, recursive and not args.top_only)
                   for rel, recursive in DEFAULT_SOURCES]

    items = collect(sources)
    if not items:
        parser.error("no .md file found")
    out_dir = (args.out_dir or (REPO_ROOT / DEFAULT_OUT_DIR)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    captions = bool(settings["captions"]) and not args.no_figure_caption
    pagination = args.table_pagination or settings["table_pagination"]
    keep_rows = (args.keep_table_rows if args.keep_table_rows is not None
                 else int(settings["keep_table_rows"]))
    md2docx.apply_fonts(settings["cjk_font"], settings["latin_font"],
                        settings["mono_font"])

    work_dir = Path(tempfile.mkdtemp(prefix="md_to_pdf-"))
    exporter = PdfExporter()
    failures = 0
    try:
        for index, (label, src) in enumerate(items, 1):
            target = out_dir / f"{label}.pdf"
            stage = work_dir / f"{label}.docx"
            try:
                converter = md2docx.MarkdownToDocx(
                    src, captions=captions, table_pagination=pagination,
                    keep_table_rows=keep_rows)
                converter.convert()
                converter.doc.save(str(stage))
                exporter.convert(stage, target)
            except Exception as exc:       # keep going: one bad file is not fatal
                print(f"FAIL [{index}/{len(items)}] {src}: {exc}")
                failures += 1
                continue
            print(f"OK   [{index}/{len(items)}] {src}  ->  {target}")
            print(f"     images embedded: {converter.images}")
            if converter.missing:
                print("     MISSING: " + ", ".join(converter.missing))
                failures += 1
    finally:
        exporter.close()
        if args.keep_docx:
            print(f"     staged docx kept in {work_dir}")
        else:
            shutil.rmtree(work_dir, ignore_errors=True)

    print(f"\n{len(items) - failures}/{len(items)} ok, backend: "
          f"{exporter.backend or '-'}, output: {out_dir}")
    if used_config:
        print(f"     config: {used_config}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
