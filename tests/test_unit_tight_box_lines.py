#!/usr/bin/env python
# SPDX-License-Identifier: MIT
"""Glyphs on one baseline stay on one line when their boxes do not meet.

pdfTeX writes /Ascent 0 /Descent 0 for the cm-super fonts, among them the
monospaced SFTT that LaTeX code listings use. The parser then gives each
character the box of its ink. The box of `_` lies below the boxes of the
letters beside it, and the box of `"` lies above the comma after it. Each of
them was cut into a line of its own, and `order_id` read `order _ id`
(docling-pdf#496). The glyphs of a Type 3 font have such boxes too.

A glyph with an advance of 0 has a box of full height but no width. The line
was cut after it for the same reason: the box meets no other box.
"""

from functools import cache
from io import BytesIO

import pytest

import docling_pdf as dp
from tests.pdf_builder import (
    cell_box,
    content_stream,
    parse_page,
    simple_page_pdf,
    stream_object,
)

ADVANCE = 600  # of every glyph, in 1/1000 em

# character -> (glyph name, bottom and top of its ink in 1/1000 em)
GLYPHS = {
    '"': ("quotedbl", 400, 600),
    ",": ("comma", -120, 100),
    "_": ("underscore", -200, -120),
    "a": ("a", 0, 430),
    "b": ("b", 0, 610),
}
FIRST, LAST = ord(min(GLYPHS)), ord(max(GLYPHS))


@cache
def _font_program() -> bytes:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    outlines = {".notdef": TTGlyphPen(None).glyph()}
    for name, bottom, top in GLYPHS.values():
        pen = TTGlyphPen(None)
        pen.moveTo((50, bottom))
        pen.lineTo((50, top))
        pen.lineTo((550, top))
        pen.lineTo((550, bottom))
        pen.closePath()
        outlines[name] = pen.glyph()

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(list(outlines))
    builder.setupCharacterMap({ord(c): glyph[0] for c, glyph in GLYPHS.items()})
    builder.setupGlyf(outlines)
    builder.setupHorizontalMetrics(dict.fromkeys(outlines, (ADVANCE, 50)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Tight", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    out = BytesIO()
    builder.save(out)
    return out.getvalue()


def _widths(without_advance: str = "") -> str:
    widths = (
        "0" if chr(code) in without_advance else str(ADVANCE)
        for code in range(FIRST, LAST + 1)
    )
    return f"/FirstChar {FIRST} /LastChar {LAST} /Widths [{' '.join(widths)}]"


def _zero_metrics_font() -> list:
    program = _font_program()
    return [
        "<< /Type /Font /Subtype /TrueType /BaseFont /AAAAAA+Tight "
        f"{_widths()} /Encoding /WinAnsiEncoding /FontDescriptor 6 0 R >>",
        "<< /Type /FontDescriptor /FontName /AAAAAA+Tight /Flags 32 "
        "/FontBBox [0 -200 1000 800] /ItalicAngle 0 /Ascent 0 /Descent 0 "
        "/CapHeight 0 /StemV 80 /FontFile2 7 0 R >>",
        stream_object(f"/Length1 {len(program)}", program),
    ]


def _font_with_a_comma_without_advance() -> list:
    # usable metrics, so that the boxes have the full height
    return [
        "<< /Type /Font /Subtype /TrueType /BaseFont /Plain "
        f"{_widths(without_advance=',')} /Encoding /WinAnsiEncoding "
        "/FontDescriptor 6 0 R >>",
        "<< /Type /FontDescriptor /FontName /Plain /Flags 32 "
        "/FontBBox [0 -200 1000 800] /ItalicAngle 0 /Ascent 800 /Descent -200 "
        "/CapHeight 700 /StemV 80 >>",
    ]


def _type3_font() -> list:
    procedures = " ".join(
        f"/{glyph[0]} {number} 0 R" for number, glyph in enumerate(GLYPHS.values(), 6)
    )
    differences = " ".join(f"{ord(c)} /{glyph[0]}" for c, glyph in GLYPHS.items())
    return [
        "<< /Type /Font /Subtype /Type3 /FontBBox [0 -200 600 800] "
        f"/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << {procedures} >> "
        f"/Encoding << /Type /Encoding /Differences [{differences}] >> "
        f"{_widths()} /Resources << >> >>",
        *(
            content_stream(
                f"{ADVANCE} 0 50 {bottom} 550 {top} d1 "
                f"50 {bottom} 500 {top - bottom} re f"
            )
            for _, bottom, top in GLYPHS.values()
        ),
    ]


def _parse(content: str, font: list | None = None):
    return parse_page(
        simple_page_pdf(
            f"BT /F1 20 Tf {content} ET",
            resources="/Font << /F1 5 0 R >>",
            extra_objects=font or _zero_metrics_font(),
        )
    )


@pytest.mark.parametrize("font", [_zero_metrics_font, _type3_font])
@pytest.mark.parametrize("matrix", ["1 0 0 1 20 100", "0 1 -1 0 100 20"])
@pytest.mark.parametrize("text", ["a_b", "a__b", '"a",b', "_a_"])
def test_glyphs_on_one_baseline_stay_on_one_line(text, matrix, font):
    page = _parse(f"{matrix} Tm ({text}) Tj", font())
    assert page.cells(dp.CellKind.line_cells).text() == [text]
    assert page.cells(dp.CellKind.word_cells).text() == [text]


def test_the_boxes_of_the_characters_stay_tight():
    # the premise of this file: the two boxes on one baseline do not meet
    letter, underscore = map(
        cell_box, _parse("20 100 Td (a_) Tj").cells(dp.CellKind.char_cells)
    )
    assert (letter.b, letter.t) == pytest.approx((100.0, 108.6))
    assert (underscore.b, underscore.t) == pytest.approx((96.0, 97.6))


@pytest.mark.parametrize(
    "move",
    [
        "12 -9 Td",  # a lower baseline, where the boxes do not meet
        "72 0 Td",  # one baseline, but five advances further right
    ],
)
def test_other_baselines_and_far_columns_stay_apart(move):
    page = _parse(f"20 100 Td (a) Tj {move} (_) Tj")
    assert page.cells(dp.CellKind.line_cells).text() == ["a", "_"]


@pytest.mark.parametrize("matrix", ["1 0 0 1 20 100", "0 1 -1 0 100 20"])
def test_a_glyph_without_advance_does_not_end_the_line(matrix):
    page = _parse(f"{matrix} Tm (a,b) Tj", _font_with_a_comma_without_advance())
    assert page.cells(dp.CellKind.line_cells).text() == ["a,b"]
    assert page.cells(dp.CellKind.word_cells).text() == ["a,b"]


def test_a_glyph_without_advance_does_not_reach_the_next_line():
    page = _parse(
        "20 100 Td (a,) Tj 12 -24 Td (b) Tj", _font_with_a_comma_without_advance()
    )
    assert page.cells(dp.CellKind.line_cells).text() == ["a,", "b"]
