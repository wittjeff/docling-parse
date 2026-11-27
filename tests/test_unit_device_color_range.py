#!/usr/bin/env python
"""Device colour operands outside [0, 1] (PDF 32000-1, 8.6.4.2 and 8.6.4.3).

DeviceGray and DeviceRGB components lie in [0, 1], but real files step
outside it: one bo10k table writes `1.004 0.898 0.722 rg`, and Adobe LiveCycle
Designer draws the shadow of a beveled push button as its background minus
64/255, so a yellow button gets `0.749 0.749 -0.251 rg`. Read unclamped, those become 256 and -64.
The parsed shape then fails docling-core's 0-255 `ColorRGBA` check, which
takes the whole page down, and the renderer packs the out-of-range byte into
its neighbours, so a light peach fill paints teal.
"""

from __future__ import annotations

import pytest

from tests.pdf_builder import parse_page, render_page, simple_page_pdf
from tests.rendering_regression import assert_color_near, center_color, region_image

SWATCH = (50.0, 50.0, 150.0, 150.0)


@pytest.mark.parametrize(
    ("operator", "content", "expected"),
    [
        pytest.param(
            "rg",
            "1.004 0.898 0.722 rg\n50 50 100 100 re f",
            (255, 229, 184),
            id="fill-above-one",
        ),
        pytest.param(
            "rg",
            "0.749023 0.749023 -0.250977 rg\n50 50 100 100 re f",
            (191, 191, 0),
            id="fill-below-zero",
        ),
        pytest.param(
            "g",
            "-0.25 g\n50 50 100 100 re f",
            (0, 0, 0),
            id="gray-fill-below-zero",
        ),
        pytest.param(
            "RG",
            "0.749023 0.749023 -0.250977 RG\n60 w\n70 100 m 130 100 l S",
            (191, 191, 0),
            id="stroke-below-zero",
        ),
    ],
)
def test_out_of_range_device_color_is_clamped(operator, content, expected):
    pdf = simple_page_pdf(content + "\n")

    page = parse_page(pdf)
    assert len(page.shapes) == 1, f"expected one shape, got {len(page.shapes)}"
    color = (
        page.shapes[0].rgb_stroking if operator == "RG" else page.shapes[0].rgb_filling
    )
    assert (color.r, color.g, color.b) == expected

    assert_color_near(
        center_color(region_image(render_page(pdf), SWATCH)),
        expected,
        tolerance=2,
        what=f"{content.splitlines()[0]!r} rendered",
    )
