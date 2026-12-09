#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown -> Word (.docx) exporter with A4 layout and embedded images.

Why not plain pandoc:
    Pandoc's docx writer *drops* raw HTML, but the manual images in this project
    are written as ``<div align="center"><img src="assets/x.png" width="470"/></div>``.
    Running pandoc directly therefore loses every diagram. This script recognises
    both the HTML form and the native ``![alt](path)`` form and writes the PNGs
    into ``word/media/`` inside the .docx (no external file needed afterwards).

Centred text blocks:
    A ``<div align="center">`` … ``</div>`` block whose lines are Markdown
    text (not images) is rendered centred — used by the manual title.  A
    single bold-only line (``**subtitle**``) becomes a 12 pt subtitle.

Dependency:
    python-docx   (installed locally: 1.2.0)

Usage:
    python tools/doc-export/md_to_docx.py docs/bringup/02-舵机-配置与校准.md
    python tools/doc-export/md_to_docx.py docs/bringup/02-舵机-配置与校准.md -o out/manual.docx
    python tools/doc-export/md_to_docx.py docs/policy/上板测试记录.md --no-figure-caption

Table pagination (Word never splits a row in half):
    auto  (default) rows <= --keep-table-rows stay on one page, longer tables may
                    break across pages and repeat their header row
    keep            every table tries to stay on one page
    split           allow rows to break across pages (Word default behaviour)

Global defaults -- set the target files once, then just run with no arguments.
Precedence: command line  >  environment  >  config file  >  built-in defaults.

    config file   md_to_docx.json next to this script (optional; not shipped here),
                  or any path via --config / MD_TO_DOCX_CONFIG
    environment   MD_TO_DOCX_SRC (paths separated by ";"), MD_TO_DOCX_OUT,
                  MD_TO_DOCX_OUT_DIR, MD_TO_DOCX_PAGINATION,
                  MD_TO_DOCX_KEEP_ROWS, MD_TO_DOCX_CAPTIONS,
                  MD_TO_DOCX_CJK_FONT, MD_TO_DOCX_LATIN_FONT,
                  MD_TO_DOCX_MONO_FONT

    python tools/doc-export/md_to_docx.py                 # use configured src list
    python tools/doc-export/md_to_docx.py --print-config  # show effective settings
    python tools/doc-export/md_to_docx.py other.md        # command line still wins

Layout (kept in sync with assets/a4-print.css):
    A4 portrait 210x297 mm, margins 20 mm (top/bottom) / 15 mm (left/right),
    body 10.5 pt (line spacing follows the preview's 22 px rhythm),
    table 9.5 pt, code 8.5 pt, paragraph gap 12 pt, heading scale
    21 / 16 / 13 pt for H1–H3 (the preview's 2x / 1.5x / 1.25x ratios),
    images scaled from the ``width`` pixel value at 96 dpi and clamped to
    the 180 mm text column; images without a ``width`` attribute keep
    their natural pixel size; H1/H2 headings carry a thin bottom rule
    like the Markdown preview.

Supported Markdown subset (mirrors the constructs used by the manual):
    ATX headings (``## t ##`` closing hashes accepted), paragraphs with
    two-space hard breaks and inline ``<br>``, bullet / ordered lists
    (two-space nesting), blockquotes (bullets become "• "), GFM tables
    (horizontal rules only, no vertical grid — like the preview) with
    escaped ``\\|`` pipes, fenced code blocks (``` and ~~~), YAML
    front matter, horizontal rules, and the HTML forms
    ``<div align="center"> … </div>`` and ``<img src alt width>``.
    Not supported (rendered literally or simplified): setext headings,
    task lists, footnote / reference links, deeply nested emphasis, and
    HTML blocks other than the two forms above.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

try:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Mm, Pt, RGBColor
except ImportError:  # pragma: no cover
    sys.exit("python-docx is required:  python -m pip install python-docx")


# ---------------------------------------------------------------- constants
PAGE_W_MM, PAGE_H_MM = 210.0, 297.0
MARGIN_TB_MM, MARGIN_LR_MM = 20.0, 15.0
CONTENT_W_MM = PAGE_W_MM - 2 * MARGIN_LR_MM          # 180 mm

BODY_PT, TABLE_PT, CODE_PT, CAPTION_PT = 10.5, 9.5, 8.5, 8.5

CJK_FONT = "Microsoft YaHei"
LATIN_FONT = "Segoe UI"
MONO_FONT = "Consolas"

PX_TO_EMU = 9525                                      # 96 dpi -> EMU
MAX_IMG_MM = CONTENT_W_MM

HEADING_PT = {1: 21.0, 2: 16.0, 3: 13.0, 4: 10.5, 5: 9.5, 6: 9.0}
HEADING_COLOR = RGBColor(0x1A, 0x1A, 0x1A)

# Global settings: command line > environment > config file > these defaults
CONFIG_FILENAME = "md_to_docx.json"
CONFIG_ENV = "MD_TO_DOCX_CONFIG"
DEFAULTS = {
    "src": [],
    "out_dir": "",
    "captions": True,
    "table_pagination": "auto",
    "keep_table_rows": 8,
    "cjk_font": CJK_FONT,
    "latin_font": LATIN_FONT,
    "mono_font": MONO_FONT,
}

# OOXML child-order tables (needed to insert elements schema-correctly)
PPR_SEQ = (
    "w:pStyle", "w:keepNext", "w:keepLines", "w:pageBreakBefore", "w:framePr",
    "w:widowControl", "w:numPr", "w:suppressLineNumbers", "w:pBdr", "w:shd",
    "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
    "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN",
    "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
    "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
    "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
    "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
)
TBLPR_SEQ = (
    "w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual",
    "w:tblStyleRowBandSize", "w:tblStyleColBandSize", "w:tblW", "w:jc",
    "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout",
    "w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription",
)
TCPR_SEQ = (
    "w:cnfStyle", "w:tcW", "w:gridSpan", "w:hMerge", "w:vMerge", "w:tcBorders",
    "w:shd", "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText",
    "w:vAlign", "w:hideMark",
)
TRPR_SEQ = (
    "w:cnfStyle", "w:divId", "w:gridBefore", "w:gridAfter", "w:wBefore",
    "w:wAfter", "w:cantSplit", "w:trHeight", "w:tblHeader", "w:tblCellSpacing",
    "w:jc", "w:hidden",
)
RPR_SEQ = (
    "w:rStyle", "w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps",
    "w:smallCaps", "w:strike", "w:dstrike", "w:outline", "w:shadow",
    "w:emboss", "w:imprint", "w:noProof", "w:snapToGrid", "w:vanish",
    "w:webHidden", "w:color", "w:spacing", "w:w", "w:kern", "w:position",
    "w:sz", "w:szCs", "w:highlight", "w:u", "w:effect", "w:bdr", "w:shd",
    "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang",
    "w:eastAsianLayout", "w:specVanish", "w:oMath",
)


# ---------------------------------------------------------------- helpers
def insert_ordered(parent, element, seq):
    """Insert ``element`` into ``parent`` keeping OOXML child order."""
    name = element.tag.split("}")[-1]
    tag = "w:" + name
    idx = seq.index(tag) if tag in seq else len(seq)
    for child in parent:
        ctag = "w:" + child.tag.split("}")[-1]
        cidx = seq.index(ctag) if ctag in seq else len(seq)
        if cidx > idx:
            child.addprevious(element)
            return element
    parent.append(element)
    return element


def make(tag, **attrs):
    el = OxmlElement(tag)
    for key, value in attrs.items():
        el.set(qn(key), value)
    return el


def set_run_fonts(run, latin, cjk):
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = make("w:rFonts")
        insert_ordered(rpr, rfonts, RPR_SEQ)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), cjk)
    rfonts.set(qn("w:cs"), latin)


def style_fonts(style, latin, cjk, size_pt=None, bold=None, color=None):
    font = style.font
    if size_pt is not None:
        font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if color is not None:
        font.color.rgb = color
    rpr = style.element.get_or_add_rPr()          # schema-safe insert
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = make("w:rFonts")
        insert_ordered(rpr, rfonts, RPR_SEQ)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), cjk)
    rfonts.set(qn("w:cs"), latin)


def shade_paragraph(paragraph, fill):
    ppr = paragraph._p.get_or_add_pPr()
    insert_ordered(ppr, make("w:shd", **{"w:val": "clear", "w:color": "auto",
                                         "w:fill": fill}), PPR_SEQ)


def shade_cell(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    insert_ordered(tcpr, make("w:shd", **{"w:val": "clear", "w:color": "auto",
                                          "w:fill": fill}), TCPR_SEQ)


def border_paragraph(paragraph, edge="left", color="BBBBBB", sz="12"):
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = ppr.find(qn("w:pBdr"))
    if pbdr is None:
        pbdr = make("w:pBdr")
        insert_ordered(ppr, pbdr, PPR_SEQ)
    el = make("w:" + edge, **{"w:val": "single", "w:sz": sz, "w:space": "6",
                              "w:color": color})
    order = ("w:top", "w:left", "w:bottom", "w:right", "w:between")
    tag = "w:" + edge
    idx = order.index(tag)
    for child in pbdr:
        ctag = "w:" + child.tag.split("}")[-1]
        if order.index(ctag) > idx:
            child.addprevious(el)
            return
    pbdr.append(el)


def cell_bottom_border(cell, color="595959", sz="8"):
    """Give a table cell a bottom border (overrides the table-level one)."""
    tcpr = cell._tc.get_or_add_tcPr()
    tcb = tcpr.find(qn("w:tcBorders"))
    if tcb is None:
        tcb = make("w:tcBorders")
        insert_ordered(tcpr, tcb, TCPR_SEQ)
    tcb.append(make("w:bottom", **{"w:val": "single", "w:sz": sz,
                                    "w:space": "0", "w:color": color}))


def style_bottom_rule(style, color="888888", sz="8"):
    """Give a paragraph style a bottom rule (the preview's h1/h2 line)."""
    ppr = style.element.get_or_add_pPr()
    pbdr = ppr.find(qn("w:pBdr"))
    if pbdr is None:
        pbdr = make("w:pBdr")
        insert_ordered(ppr, pbdr, PPR_SEQ)
    pbdr.append(make("w:bottom", **{"w:val": "single", "w:sz": sz,
                                    "w:space": "4", "w:color": color}))


def display_len(text):
    text = re.sub(r"`|\*\*|<[^>]+>", "", text)
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in text)


def unescape(text):
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!|~])", r"\1", text)


def read_text(path):
    """Read UTF-8 (BOM tolerant) with a GB18030 fallback for legacy files."""
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def skip_front_matter(lines):
    """Return the index of the first line after a leading YAML front matter.

    A leading ``---`` is only treated as front matter when the closing
    marker is found within 60 lines AND every interior line looks like a
    ``key: value`` pair.  Otherwise the ``---`` lines are ordinary content
    (e.g. horizontal rules at the top of a document).
    """
    if not lines or lines[0].strip() != "---":
        return 0
    for index in range(1, min(len(lines), 60)):
        if lines[index].strip() in ("---", "..."):
            interior = [l.strip() for l in lines[1:index] if l.strip()]
            if all(re.match(r"^[A-Za-z_][\w.\- ]*:", l) for l in interior):
                return index + 1
            return 0
    return 0


def image_px_size(path):
    """Return the pixel size of a PNG/GIF/JPEG file, or None when unknown.

    Used to keep images without an explicit ``width`` attribute at their
    natural size instead of stretching them to the full text column.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return (int.from_bytes(data[16:20], "big"),
                int.from_bytes(data[20:24], "big"))
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return (int.from_bytes(data[6:8], "little"),
                int.from_bytes(data[8:10], "little"))
    if data[:2] == b"\xff\xd8":                      # JPEG
        idx, total = 2, len(data)
        while idx + 9 < total:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                idx += 2
                continue
            if marker == 0xDA:                        # start of scan
                break
            seg = int.from_bytes(data[idx + 2:idx + 4], "big")
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return (int.from_bytes(data[idx + 7:idx + 9], "big"),
                        int.from_bytes(data[idx + 5:idx + 7], "big"))
            idx += 2 + seg
    return None


def apply_fonts(cjk=None, latin=None, mono=None):
    """Rebind the module-level font constants (looked up at call time)."""
    global CJK_FONT, LATIN_FONT, MONO_FONT
    if cjk:
        CJK_FONT = cjk
    if latin:
        LATIN_FONT = latin
    if mono:
        MONO_FONT = mono


# ---------------------------------------------------------------- inline
TOKEN_RE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<img>!\[(?P<ialt>[^\]]*)\]\((?P<isrc>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
    r"|(?P<link>\[(?P<ltxt>[^\]]+)\]\((?P<lurl>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
    r"|(?P<bold>\*\*(?:[^*]|\*(?!\*))+?\*\*)"
    r"|(?P<italic>(?<!\\)(?<![*\w])\*(?!\*)(?!\s)[^*\n]+?(?<!\s)\*(?!\*))"
    r"|(?P<del>~~[^~]+~~)"
)

# Inline HTML that Word has no equivalent for: drop the tag, keep the text.
# Deliberately a whitelist so that a bare "<" in prose (e.g. "< 1 Hz")
# is never mistaken for a tag and deleted.  HTML comments are removed too;
# <img> is dropped here because a mixed text+image line is rendered as
# text (the image itself is embedded only when the line is image-only).
INLINE_HTML_RE = re.compile(
    r"<!--.*?-->"
    r"|</?(?:span|div|p|details|summary|b|i|u|em|strong|sub|sup|small|mark"
    r"|kbd|a|font|center|blockquote|ul|ol|li|table|tr|td|th|thead|tbody|figure"
    r"|figcaption|img)(?:\s[^<>]*)?/?>",
    re.I,
)


class MarkdownToDocx:
    """Very small, dependency-light Markdown -> docx renderer."""

    def __init__(self, src: Path, captions: bool = True,
                 table_pagination: str = "auto", keep_table_rows: int = 8):
        self.src = Path(src)
        self.base = self.src.parent
        self.captions = captions
        self.table_pagination = table_pagination
        self.keep_table_rows = keep_table_rows
        self.doc = Document()
        self.images = 0
        self.embedded: list[str] = []
        self.missing: list[str] = []
        self._seen_h1 = False
        self._setup_page()
        self._setup_styles()

    # ------------------------------------------------------------ setup
    def _setup_page(self):
        for section in self.doc.sections:
            section.page_width = Mm(PAGE_W_MM)
            section.page_height = Mm(PAGE_H_MM)
            section.top_margin = Mm(MARGIN_TB_MM)
            section.bottom_margin = Mm(MARGIN_TB_MM)
            section.left_margin = Mm(MARGIN_LR_MM)
            section.right_margin = Mm(MARGIN_LR_MM)
            section.header_distance = Mm(12)
            section.footer_distance = Mm(12)
        self._page_number_footer()

    def _page_number_footer(self):
        footer = self.doc.sections[0].footer
        para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.add_run()
        begin = make("w:fldChar", **{"w:fldCharType": "begin"})
        instr = OxmlElement("w:instrText")
        instr.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        instr.text = " PAGE "
        end = make("w:fldChar", **{"w:fldCharType": "end"})
        for el in (begin, instr, end):
            run._element.append(el)
        run.font.size = Pt(9)
        set_run_fonts(run, LATIN_FONT, CJK_FONT)

    def _setup_styles(self):
        normal = self.doc.styles["Normal"]
        style_fonts(normal, LATIN_FONT, CJK_FONT, BODY_PT)
        # preview rhythm: 22 px line height on a 14 px font and 16 px
        # between paragraphs (10.5 pt body → ~1.2 multiple and 12 pt gap)
        normal.paragraph_format.space_after = Pt(12)
        normal.paragraph_format.line_spacing = 1.2

        for level, size in HEADING_PT.items():
            style = self.doc.styles[f"Heading {level}"]
            style_fonts(style, LATIN_FONT, CJK_FONT, size, True, HEADING_COLOR)
            pf = style.paragraph_format
            pf.keep_with_next = True
            # preview margins: 24 px above (0 for h1) and 16 px below
            pf.space_before = Pt(0 if level == 1 else 18)
            pf.space_after = Pt(12)
            if level <= 2:
                # like the Markdown preview (GitHub style): h1/h2 carry a
                # thin rule under the text, h3 and below stay plain
                style_bottom_rule(style, "888888", "8")

    # ------------------------------------------------------------ inline
    def _emit(self, paragraph, text, size, latin, cjk, bold=False,
              italic=False, strike=False, color=None):
        text = INLINE_HTML_RE.sub("", unescape(text))
        for part in re.split(r"(<br\s*/?>|\n)", text):
            if not part:
                continue
            if re.fullmatch(r"<br\s*/?>|\n", part):
                paragraph.add_run().add_break()
                continue
            run = paragraph.add_run(part)
            run.font.size = Pt(size)
            if bold:
                run.bold = True
            if italic:
                run.italic = True
            if strike:
                run.font.strike = True
            if color is not None:
                run.font.color.rgb = color
            set_run_fonts(run, latin, cjk)

    def add_inline(self, paragraph, text, size=BODY_PT, color=None,
                   bold=False, italic=False, strike=False):
        """Emit inline Markdown into one paragraph.

        Strong / emphasis / strike ranges are re-parsed recursively so that
        code spans and other inline elements nested inside them (e.g.
        ``**hold `ENTER` + `BACK`**``) get their own styling instead of
        showing their literal markers.
        """
        pos = 0
        for match in TOKEN_RE.finditer(text):
            if match.start() > pos:
                self._emit(paragraph, text[pos:match.start()], size,
                           LATIN_FONT, CJK_FONT, bold=bold, italic=italic,
                           strike=strike, color=color)
            if match.group("code"):
                self._emit(paragraph, match.group("code")[1:-1], size - 0.5,
                           MONO_FONT, CJK_FONT, bold=bold, italic=italic,
                           strike=strike,
                           color=RGBColor(0xA3, 0x15, 0x15))
            elif match.group("img"):
                self._emit(paragraph, match.group("ialt") or "", size,
                           LATIN_FONT, CJK_FONT, bold=bold, italic=italic,
                           strike=strike, color=color)
            elif match.group("link"):
                self._emit(paragraph, match.group("ltxt"), size,
                           LATIN_FONT, CJK_FONT, bold=bold, italic=italic,
                           strike=strike,
                           color=RGBColor(0x0B, 0x4F, 0x9E))
            elif match.group("bold"):
                self.add_inline(paragraph, match.group("bold")[2:-2], size,
                                color=color, bold=True, italic=italic,
                                strike=strike)
            elif match.group("italic"):
                self.add_inline(paragraph, match.group("italic")[1:-1], size,
                                color=color, bold=bold, italic=True,
                                strike=strike)
            elif match.group("del"):
                self.add_inline(paragraph, match.group("del")[2:-2], size,
                                color=color, bold=bold, italic=italic,
                                strike=True)
            pos = match.end()
        if pos < len(text):
            self._emit(paragraph, text[pos:], size, LATIN_FONT, CJK_FONT,
                       bold=bold, italic=italic, strike=strike, color=color)

    # ------------------------------------------------------------ blocks
    CENTER_OPEN_RE = re.compile(
        r"^<div\s+align\s*=\s*[\"']?\s*center\s*[\"']?\s*>\s*$", re.I)
    CENTER_CLOSE_RE = re.compile(r"^</div>\s*$", re.I)
    SUBTITLE_RE = re.compile(r"^\*\*[^*\n]+\*\*$")
    FENCE_RE = re.compile(r"^(`{3,}|~{3,})")
    # A line already ending with <br> carries its own line break; appending
    # the usual separator as well would double it (a blank line in Word) and
    # leave a stray space-only line between the two breaks.
    TRAILING_BR_RE = re.compile(r"<br\s*/?>\s*$")
    # Break runs at the very end of a paragraph add an empty last line that
    # Markdown does not show, so they are removed when a block is emitted.
    TRAILING_BREAKS_RE = re.compile(r"(?:\s*<br\s*/?>|\s*\n)+\s*$")

    def heading(self, level, text, center=False):
        para = self.doc.add_paragraph(style=f"Heading {level}")
        if level == 1 and self._seen_h1:
            para.paragraph_format.page_break_before = True
        if center:
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._seen_h1 = True
        self.add_inline(para, text, HEADING_PT[level])

    def center_block(self, lines):
        """Render a ``<div align="center">`` text block (document title).

        Blank lines separate paragraphs and every paragraph is centred; a
        single ``#`` heading becomes a centred heading, and a lone
        ``**bold**`` line is styled as a 12 pt subtitle.  Images keep the
        regular centred handling.
        """
        chunk: list[str] = []

        def flush():
            if not chunk:
                return
            text = " ".join(part.strip() for part in chunk)
            head = (re.match(r"^(#{1,6})\s+(.*)$", text)
                    if len(chunk) == 1 else None)
            if head:
                self.heading(len(head.group(1)), head.group(2).strip(),
                             center=True)
            elif len(chunk) == 1 and self.SUBTITLE_RE.match(text):
                para = self.doc.add_paragraph()
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                self.add_inline(para, text, BODY_PT + 1.5,
                                color=RGBColor(0x40, 0x40, 0x40))
            else:
                para = self.doc.add_paragraph()
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                self.add_inline(para, text)
            chunk.clear()

        for raw in lines:
            stripped = raw.strip()
            if not stripped:
                flush()
            elif self.is_image_line(raw):
                flush()
                self.image_line(raw)
            elif re.match(r"^#{1,6}\s+\S", stripped):
                # An ATX heading ends at the line end even without a blank
                # line (e.g. the title line immediately followed by the
                # subtitle line), so it never joins the surrounding text.
                flush()
                match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
                title = re.sub(r"\s+#+\s*$", "", match.group(2).strip())
                self.heading(len(match.group(1)), title, center=True)
            else:
                chunk.append(raw)
        flush()

    def horizontal_rule(self):
        # darker and thicker than a hairline so the rule is actually
        # visible on screen, matching the Markdown preview look
        para = self.doc.add_paragraph()
        para.paragraph_format.space_before = Pt(4)
        para.paragraph_format.space_after = Pt(6)
        border_paragraph(para, "bottom", "888888", "8")

    def code_block(self, lines):
        para = self.doc.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = Pt(4)
        pf.space_after = Pt(6)
        pf.line_spacing = 1.05
        pf.left_indent = Mm(3)
        shade_paragraph(para, "F6F6F6")
        for idx, line in enumerate(lines):
            run = para.add_run(line)
            run.font.size = Pt(CODE_PT)
            set_run_fonts(run, MONO_FONT, CJK_FONT)
            if idx < len(lines) - 1:
                run.add_break()

    def blockquote(self, lines):
        buffer: list[str] = []
        for raw in lines:
            text = raw.strip()[1:]
            if text.startswith(" "):
                text = text[1:]
            text = text.rstrip()
            # a "- item" line inside a quote is a Markdown list item
            marker = re.match(r"^[-*+]\s+", text)
            if marker:
                text = "• " + text[marker.end():]
            buffer.append(text)
        chunks: list[str] = []
        current: list[str] = []
        for text in buffer:
            if text == "":
                if current:
                    chunks.append("".join(current))
                    current = []
                continue
            if self.TRAILING_BR_RE.search(text):
                current.append(text)
            else:
                current.append(text + "\n")
        if current:
            chunks.append("".join(current))
        for chunk in chunks:
            chunk = self.TRAILING_BREAKS_RE.sub("", chunk).strip()
            if not chunk:
                continue
            para = self.doc.add_paragraph()
            pf = para.paragraph_format
            pf.left_indent = Mm(4)
            pf.space_before = Pt(8)
            pf.space_after = Pt(8)
            border_paragraph(para, "left", "BBBBBB", "12")
            self.add_inline(para, chunk)

    def table(self, header, rows, aligns):
        ncols = max([len(header)] + [len(r) for r in rows])
        widths = self._column_widths(header, rows, ncols)
        table = self.doc.add_table(rows=1, cols=ncols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        tblpr = table._tbl.tblPr
        insert_ordered(tblpr, make("w:tblW", **{"w:type": "pct", "w:w": "5000"}),
                       TBLPR_SEQ)
        # preview-like borders: horizontal separators only (darker rule under
        # the header row is added per cell in _fill_row), no vertical grid
        borders = make("w:tblBorders")
        for edge in ("top", "left", "bottom", "right"):
            borders.append(make("w:" + edge, **{"w:val": "nil"}))
        borders.append(make("w:insideH", **{"w:val": "single", "w:sz": "6",
                                           "w:space": "0",
                                           "w:color": "B8B8B8"}))
        borders.append(make("w:insideV", **{"w:val": "nil"}))
        insert_ordered(tblpr, borders, TBLPR_SEQ)
        insert_ordered(tblpr, make("w:tblLayout", **{"w:type": "fixed"}),
                       TBLPR_SEQ)

        self._fill_row(table.rows[0], header, ncols, widths, aligns, True)
        insert_ordered(table.rows[0]._tr.get_or_add_trPr(),
                       make("w:tblHeader", **{"w:val": "true"}), TRPR_SEQ)
        data_rows = []
        for row in rows:
            data_rows.append(table.add_row())
            self._fill_row(data_rows[-1], row, ncols, widths, aligns, False)

        all_rows = [table.rows[0]] + data_rows
        keep_whole = (self.table_pagination == "keep" or
                      (self.table_pagination == "auto" and
                       len(all_rows) <= self.keep_table_rows))
        cant_split = self.table_pagination != "split"
        last_row = all_rows[-1]
        for row in all_rows:
            self._mark_row(row, cant_split, keep_whole and row is not last_row)

        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(0)
        spacer.paragraph_format.line_spacing = Pt(6)   # tiny fixed gap

    @staticmethod
    def _mark_row(row, cant_split, keep_next):
        """Pin a table row: never break it in half, optionally glue it to the
        next row so the whole table migrates to the following page."""
        trpr = row._tr.get_or_add_trPr()
        if cant_split:
            insert_ordered(trpr, make("w:cantSplit", **{"w:val": "true"}),
                           TRPR_SEQ)
        if keep_next:
            for cell in row.cells:
                for para in cell.paragraphs:
                    para.paragraph_format.keep_with_next = True

    def _column_widths(self, header, rows, ncols):
        weights = []
        for col in range(ncols):
            weight = 4
            for row in [header] + rows:
                if col < len(row):
                    weight = max(weight, display_len(row[col]))
            weights.append(min(weight, 42))
        minimum = 13.0
        total = sum(weights)
        widths = [max(minimum, CONTENT_W_MM * w / total) for w in weights]
        scale = CONTENT_W_MM / sum(widths)
        return [w * scale for w in widths]

    def _fill_row(self, row, cells, ncols, widths, aligns, is_header):
        for col in range(ncols):
            cell = row.cells[col]
            cell.width = Mm(widths[col])
            text = cells[col] if col < len(cells) else ""
            para = cell.paragraphs[0]
            pf = para.paragraph_format
            pf.space_before = Pt(1)
            pf.space_after = Pt(1)
            pf.line_spacing = 1.15
            if col < len(aligns):
                para.alignment = {
                    "center": WD_ALIGN_PARAGRAPH.CENTER,
                    "right": WD_ALIGN_PARAGRAPH.RIGHT,
                    "left": WD_ALIGN_PARAGRAPH.LEFT,
                }[aligns[col]]
            self.add_inline(para, text.strip(), TABLE_PT)
            if is_header:
                for run in para.runs:
                    run.bold = True
                shade_cell(cell, "F2F2F2")
                # darker rule under the header, like the preview's th border
                cell_bottom_border(cell, "595959", "8")

    def list_block(self, raw_lines):
        index = 0
        while index < len(raw_lines):
            match = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", raw_lines[index])
            if not match:
                break
            level = min(len(match.group(1)) // 2, 3)
            marker, text = match.group(2), match.group(3)
            index += 1
            while (index < len(raw_lines) and raw_lines[index].strip()
                   and re.match(r"^\s{2,}\S", raw_lines[index])
                   and not re.match(r"^\s*([-*+]|\d+[.)])\s+",
                                    raw_lines[index])):
                text += " " + raw_lines[index].strip()
                index += 1
            prefix = "• " if marker in "-*+" else marker.rstrip(".)") + ". "
            para = self.doc.add_paragraph()
            pf = para.paragraph_format
            pf.left_indent = Mm(6 + 5 * level)
            pf.first_line_indent = Mm(-5)
            pf.space_after = Pt(2)
            self.add_inline(para, prefix + text)
        return index

    def paragraph(self, lines):
        buffer: list[str] = []
        for raw in lines:
            stripped = raw.strip()
            hard = raw.endswith("  ")
            if self.TRAILING_BR_RE.search(stripped):
                buffer.append(stripped)
            else:
                buffer.append(stripped + ("\n" if hard else " "))
        para = self.doc.add_paragraph()
        text = self.TRAILING_BREAKS_RE.sub("", "".join(buffer)).strip()
        self.add_inline(para, text)

    # ------------------------------------------------------------ images
    HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
    HTML_WRAP_RE = re.compile(
        r"</?(?:div|p|center|figure)(?:\s[^<>]*)?/?>|<!--.*?-->", re.I)
    MD_IMG_RE = re.compile(
        r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)(?:\s+\"[^\"]*\")?\)\s*$")
    # Quoted values may contain spaces (e.g. alt="Figure 3-1: pin map");
    # an unquoted value ends at whitespace or the tag close.  The optional
    # quote is captured in group q and matched again with the backreference,
    # so the value stops exactly at its closing quote.
    ATTR_RE = re.compile(
        r'(?P<name>src|alt|width)\s*=\s*(?P<q>["\']?)(?P<val>.*?)(?P=q)'
        r'(?=\s|/?>|$)')

    def is_image_line(self, line):
        """True for a line that holds image(s) and nothing else.

        A line mixing text and an <img> stays a text line (the image tag is
        stripped) so that no text is ever silently dropped.  The line may
        be wrapped in simple containers such as <div align="center">.
        """
        stripped = line.strip()
        if self.MD_IMG_RE.match(stripped):
            return True
        if not self.HTML_IMG_RE.search(stripped):
            return False
        rest = self.HTML_IMG_RE.sub("", stripped)
        rest = self.HTML_WRAP_RE.sub("", rest)
        rest = re.sub(r"<br\s*/?>", "", rest, flags=re.I)
        return rest.strip() == ""

    def image_line(self, line):
        stripped = line.strip()
        md = self.MD_IMG_RE.match(stripped)
        if md:
            self.add_image(md.group("src"), None, md.group("alt"))
            return
        for tag in self.HTML_IMG_RE.findall(stripped):
            attrs = {m.group("name").lower(): m.group("val")
                     for m in self.ATTR_RE.finditer(tag)}
            width = None
            if attrs.get("width"):
                digits = re.sub(r"[^0-9]", "", attrs["width"])
                width = int(digits) if digits else None
            self.add_image(attrs.get("src"), width, attrs.get("alt"))

    def add_image(self, src, width_px, alt):
        if not src:
            return
        path = Path(src)
        if not path.is_absolute():
            path = (self.base / src).resolve()
        # Word/python-docx cannot embed SVG: when the Markdown references a
        # vector .svg (crisp in preview/HTML), fall back to the same-name .png
        # sibling rendered by Code/tools/make_diagrams.py.
        if path.suffix.lower() == ".svg":
            png = path.with_suffix(".png")
            if png.exists():
                path = png
        if not path.exists():
            self.missing.append(src)
            para = self.doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            self._emit(para, f"[missing image: {src}]", BODY_PT, LATIN_FONT,
                       CJK_FONT, italic=True, color=RGBColor(0xC0, 0x00, 0x00))
            return

        max_px = MAX_IMG_MM / 25.4 * 96.0
        if width_px:
            width = min(width_px, max_px)
        else:
            native = image_px_size(path)
            width = min(native[0], max_px) if native else max_px
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.space_before = Pt(6)
        para.paragraph_format.space_after = Pt(2)
        try:
            para.add_run().add_picture(str(path),
                                       width=Emu(int(width * PX_TO_EMU)))
        except Exception as exc:                       # pragma: no cover
            self.missing.append(f"{src} ({exc})")
            return
        self.images += 1
        self.embedded.append(path.name)

        if self.captions and alt:
            caption = self.doc.add_paragraph()
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.paragraph_format.space_after = Pt(8)
            self._emit(caption, alt, CAPTION_PT, LATIN_FONT, CJK_FONT,
                       color=RGBColor(0x55, 0x55, 0x55))

    # ------------------------------------------------------------ driver
    def convert(self):
        lines = read_text(self.src).splitlines()
        total = len(lines)
        i = skip_front_matter(lines)
        while i < total:
            raw = lines[i]
            stripped = raw.strip()

            fence = self.FENCE_RE.match(stripped)
            if fence:
                close_re = re.compile(
                    r"^%s{3,}" % re.escape(fence.group(1)[0]))
                i += 1
                body = []
                while i < total and not close_re.match(lines[i].strip()):
                    body.append(lines[i])
                    i += 1
                i += 1
                if body:
                    self.code_block(body)
                continue

            if stripped.startswith("<!--"):
                while i < total and "-->" not in lines[i]:
                    i += 1
                i += 1
                continue

            if self.CENTER_OPEN_RE.match(stripped):
                close = i + 1
                while close < total and not \
                        self.CENTER_CLOSE_RE.match(lines[close].strip()):
                    close += 1
                if close < total:
                    self.center_block(lines[i + 1:close])
                    i = close + 1
                    continue

            if self.is_image_line(raw):
                self.image_line(raw)
                i += 1
                continue

            if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
                self.horizontal_rule()
                i += 1
                continue

            heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
            if heading:
                title = re.sub(r"\s+#+\s*$", "", heading.group(2).strip())
                self.heading(len(heading.group(1)), title)
                i += 1
                continue

            if stripped.startswith("|") and i + 1 < total and \
                    self._is_separator_row(lines[i + 1]):
                header = self._split_row(lines[i])
                aligns = self._parse_aligns(lines[i + 1])
                i += 2
                rows = []
                while i < total and lines[i].strip().startswith("|"):
                    rows.append(self._split_row(lines[i]))
                    i += 1
                self.table(header, rows, aligns)
                continue

            if stripped.startswith(">"):
                block = []
                while i < total and lines[i].strip().startswith(">"):
                    block.append(lines[i])
                    i += 1
                self.blockquote(block)
                continue

            if re.match(r"^\s*([-*+]|\d+[.)])\s+", raw):
                block = []
                while i < total and (re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i])
                                     or (lines[i].strip()
                                         and re.match(r"^\s{2,}\S", lines[i]))):
                    block.append(lines[i])
                    i += 1
                self.list_block(block)
                continue

            if not stripped:
                i += 1
                continue

            block = []
            while i < total:
                candidate = lines[i]
                if not candidate.strip():
                    break
                if block and self._starts_block(lines, i):
                    break
                block.append(candidate)
                i += 1
            self.paragraph(block)
        return self

    def _starts_block(self, lines, i):
        raw = lines[i]
        stripped = raw.strip()
        if self.FENCE_RE.match(stripped) or stripped.startswith("|") or \
                stripped.startswith(">") or stripped.startswith("<!--"):
            return True
        if self.CENTER_OPEN_RE.match(stripped):
            return True
        if re.match(r"^#{1,6}\s+", stripped):
            return True
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            return True
        if self.is_image_line(raw):
            return True
        if re.match(r"^\s*([-*+]|\d+[.)])\s+", raw):
            return True
        return False

    @staticmethod
    def _is_separator_row(line):
        stripped = line.strip()
        if not stripped.startswith("|"):
            return False
        body = stripped.strip("|").strip()
        return bool(body) and "-" in body and \
            all(c in "-:| \t" for c in body)

    @staticmethod
    def _split_row(line):
        r"""Split one table row on unescaped ``|`` characters.

        Backslash-escaping is honoured by parity (``\|`` stays a literal
        pipe inside the cell, ``\\|`` splits), and the remaining escapes
        are resolved later by ``unescape`` when the cell is rendered.
        """
        body = line.strip()
        if body.startswith("|"):
            body = body[1:]

        def escaped(idx):
            backslashes = 0
            pos = idx - 1
            while pos >= 0 and body[pos] == "\\":
                backslashes += 1
                pos -= 1
            return backslashes % 2 == 1

        if body.endswith("|") and not escaped(len(body) - 1):
            body = body[:-1]
        cells: list[str] = []
        current: list[str] = []
        idx = 0
        while idx < len(body):
            char = body[idx]
            if char == "|" and not escaped(idx):
                cells.append("".join(current).strip())
                current = []
                idx += 1
                continue
            current.append(char)
            idx += 1
        cells.append("".join(current).strip())
        return cells

    @staticmethod
    def _parse_aligns(line):
        aligns = []
        for cell in MarkdownToDocx._split_row(line):
            left, right = cell.startswith(":"), cell.endswith(":")
            aligns.append("center" if left and right else
                          "left" if left else "right" if right else "left")
        return aligns


def load_settings(explicit_config=None):
    """Merge built-in defaults, an optional config file and the environment."""
    settings = dict(DEFAULTS)
    candidates = []
    if explicit_config:
        candidates.append(Path(explicit_config))
    else:
        candidates.append(Path(__file__).with_name(CONFIG_FILENAME))
        candidates.append(Path.cwd() / CONFIG_FILENAME)

    used = None
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            data = json.loads(read_text(candidate))
        except Exception as exc:
            sys.exit(f"error: cannot read config {candidate}: {exc}")
        if not isinstance(data, dict):
            sys.exit(f"error: config {candidate} must be a JSON object")
        settings.update({k: v for k, v in data.items() if k in DEFAULTS})
        used = candidate
        break
    if explicit_config and used is None:
        sys.exit(f"error: config not found: {explicit_config}")

    env_names = {
        "src": "SRC",
        "out_dir": "OUT_DIR",
        "table_pagination": "PAGINATION",
        "keep_table_rows": "KEEP_ROWS",
        "captions": "CAPTIONS",
        "cjk_font": "CJK_FONT",
        "latin_font": "LATIN_FONT",
        "mono_font": "MONO_FONT",
    }
    for key, suffix in env_names.items():
        raw = os.environ.get("MD_TO_DOCX_" + suffix, "").strip()
        if not raw:
            continue
        if key == "src":
            settings["src"] = [p.strip() for p in raw.split(";") if p.strip()]
        elif key == "keep_table_rows":
            try:
                settings[key] = int(raw)
            except ValueError:
                sys.exit(f"error: MD_TO_DOCX_KEEP_ROWS must be an integer: {raw}")
        elif key == "captions":
            settings[key] = raw.lower() not in ("0", "false", "no", "off")
        else:
            settings[key] = raw
    return settings, used


def resolve_srcs(raw_srcs, config_path=None):
    """Resolve configured paths against the CWD, then against the config file."""
    resolved = []
    for item in raw_srcs:
        path = Path(item)
        if path.exists() or config_path is None:
            resolved.append(path)
            continue
        fallback = Path(config_path).parent / item
        resolved.append(fallback if fallback.exists() else path)
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Export Markdown files to .docx with embedded images. "
                    "Without arguments it uses the settings from "
                    f"{CONFIG_FILENAME} / MD_TO_DOCX_* environment variables.")
    parser.add_argument("src", nargs="*", type=Path,
                        help="one or more .md files (default: configured src)")
    parser.add_argument("-o", "--out", type=Path,
                        help="output .docx path (single source only)")
    parser.add_argument("--out-dir", type=Path,
                        help="write the .docx files into this directory")
    parser.add_argument("--config", type=Path,
                        help=f"path to {CONFIG_FILENAME}")
    parser.add_argument("--no-figure-caption", action="store_true",
                        help="do not print the image alt text as a caption")
    parser.add_argument("--table-pagination", choices=("auto", "keep", "split"),
                        help="auto: short tables stay whole, long tables may break "
                             "across pages (default)")
    parser.add_argument("--keep-table-rows", type=int, metavar="N",
                        help="with --table-pagination auto, tables with up to N "
                             "rows stay on one page (default: 8)")
    parser.add_argument("--print-config", action="store_true",
                        help="print the effective settings and exit")
    args = parser.parse_args(argv)

    settings, used_config = load_settings(args.config)

    if args.print_config:
        print(f"config file : {used_config or '(none found)'}")
        for key in DEFAULTS:
            env_suffix = {"src": "SRC", "out_dir": "OUT_DIR",
                          "table_pagination": "PAGINATION",
                          "keep_table_rows": "KEEP_ROWS",
                          "captions": "CAPTIONS", "cjk_font": "CJK_FONT",
                          "latin_font": "LATIN_FONT",
                          "mono_font": "MONO_FONT"}[key]
            env_value = os.environ.get("MD_TO_DOCX_" + env_suffix)
            suffix = f"   (env: {env_value})" if env_value else ""
            print(f"{key:<17}: {settings[key]!r}{suffix}")
        return 0

    if args.src:
        srcs = list(args.src)
    else:
        srcs = resolve_srcs(settings["src"], used_config)
    if not srcs:
        parser.error("no source file: pass a .md path, set MD_TO_DOCX_SRC, or "
                     f'add "src" to {CONFIG_FILENAME}')
    if args.out and len(srcs) > 1:
        parser.error("-o/--out only works with a single source file")

    out_dir = args.out_dir
    if out_dir is None:
        raw_dir = os.environ.get("MD_TO_DOCX_OUT_DIR", "") or settings["out_dir"]
        out_dir = Path(raw_dir) if raw_dir else None

    out = args.out
    if out is None and len(srcs) == 1 and not out_dir:
        raw_out = os.environ.get("MD_TO_DOCX_OUT", "").strip()
        if raw_out:
            out = Path(raw_out)

    captions = bool(settings["captions"]) and not args.no_figure_caption
    pagination = args.table_pagination or settings["table_pagination"]
    keep_rows = (args.keep_table_rows if args.keep_table_rows is not None
                 else int(settings["keep_table_rows"]))
    apply_fonts(settings["cjk_font"], settings["latin_font"],
                settings["mono_font"])

    failures = 0
    for src in srcs:
        if not src.exists():
            print(f"SKIP {src}: not found")
            failures += 1
            continue
        target = out or ((out_dir / (src.stem + ".docx")) if out_dir
                         else src.with_suffix(".docx"))
        target.parent.mkdir(parents=True, exist_ok=True)
        converter = MarkdownToDocx(src, captions=captions,
                                   table_pagination=pagination,
                                   keep_table_rows=keep_rows)
        converter.convert()
        converter.doc.save(str(target))

        print(f"OK   {src}  ->  {target}")
        print(f"     images embedded: {converter.images}")
        if converter.embedded:
            print("     " + ", ".join(converter.embedded))
        if converter.missing:
            print("     MISSING: " + ", ".join(converter.missing))
            failures += 1
    if used_config:
        print(f"     config: {used_config}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
