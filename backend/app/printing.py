"""Print-ready PDF: each card face on its own page with 3 mm bleed and crop marks.

The React app sends each face as SVG drawn with bleed: a viewBox that extends 30 units
(3 mm at 10 units per mm) beyond the 630 x 880 trim on every side.
"""

from __future__ import annotations

import io
import re

TRIM = (63.0, 88.0)  # poker size, mm
LARGE_TRIM = (127.0, 177.8)  # 5 x 7 in, for the cover
BLEED = 3.0
SLUG = 9.0  # room outside the bleed for crop marks
MARK = 5.0


def _nest(svg: str, x: float, y: float, w: float, h: float) -> str:
    svg = re.sub(r"<\?xml[^>]*\?>", "", svg).strip()
    svg = re.sub(r"<!DOCTYPE[^>]*>", "", svg).strip()
    if not svg.startswith("<svg"):
        raise ValueError("Each card face must be an <svg> document.")
    head_end = svg.index(">")
    head = re.sub(r'\s(width|height|x|y)="[^"]*"', "", svg[:head_end])
    return (
        f'{head} x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none"'
        f"{svg[head_end:]}"
    )


def page_svg(face_svg: str, large: bool = False) -> str:
    tw, th = LARGE_TRIM if large else TRIM
    pw, ph = tw + 2 * (BLEED + SLUG), th + 2 * (BLEED + SLUG)
    x0, y0 = SLUG, SLUG  # top-left of the bleed box
    tx, ty = x0 + BLEED, y0 + BLEED  # top-left of the trim box
    marks = []
    for cx in (tx, tx + tw):
        for cy in (ty, ty + th):
            dx = -1 if cx == tx else 1
            dy = -1 if cy == ty else 1
            # horizontal and vertical marks, starting just outside the bleed
            sx = cx + dx * (BLEED + 1)
            sy = cy + dy * (BLEED + 1)
            marks.append(f'<line x1="{sx}" y1="{cy}" x2="{sx + dx * MARK}" y2="{cy}"/>')
            marks.append(f'<line x1="{cx}" y1="{sy}" x2="{cx}" y2="{sy + dy * MARK}"/>')
    face = _nest(face_svg, x0, y0, tw + 2 * BLEED, th + 2 * BLEED)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{pw}mm" height="{ph}mm" viewBox="0 0 {pw} {ph}">'
        f'<rect width="{pw}" height="{ph}" fill="#ffffff"/>{face}'
        f'<g stroke="#000" stroke-width="0.25">{"".join(marks)}</g></svg>'
    )


def build_pdf(cards: list[dict]) -> bytes:
    import cairosvg
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for card in cards:
        for face in ("front", "back"):
            pdf = cairosvg.svg2pdf(bytestring=page_svg(card[face], card.get("large")).encode(),
                                   dpi=300)
            for page in PdfReader(io.BytesIO(pdf)).pages:
                writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
