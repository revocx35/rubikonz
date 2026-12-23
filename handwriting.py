"""Render text in uploaded handwriting fonts with a grayscale flatbed scan finish.

Ported from github.com/revocx35/rubikon (app/handwriting.py). Font files are untrusted, so this
runs only inside the worker container: paper.py sends JSON on stdin and reads one JSON line,
followed by the PDF for a render.
"""

import base64
import io
import json
import random
import sys
import unicodedata
from dataclasses import dataclass

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

DPI = 150
PAGE = (1240, 1754)  # A4 at 150 dpi
MARGIN_X = 105
MARGIN_TOP = 140
MARGIN_BOTTOM = 150
FONT_PX = 40
LINE_H = 68
INK = 40
MAX_PAGES = 12
MAX_CHARS = 40000
X_CHARS = "acemnorsuvwxz"  # lowercase without ascenders or descenders
X_HEIGHT = 0.4 * FONT_PX  # every face is scaled to this x-height
MAX_STROKE = 2.0  # px added per side of a light face; more would fill small loops


class HandwritingError(Exception):
    pass


def load(data):
    try:
        font = ImageFont.truetype(io.BytesIO(data), FONT_PX)
        with TTFont(io.BytesIO(data), lazy=True) as face:
            cmap = face.getBestCmap()
            if not cmap or face.flavor:
                raise ValueError("Expected a Unicode TTF or OTF")
            return font, set(cmap)
    except Exception as exc:
        raise HandwritingError(
            "That file is not a usable Unicode font (TTF or OTF)."
        ) from exc


def ink_box(font):
    """Median ink height and ink bottom (px below the baseline) of the x-height letters."""
    heights, bottoms = [], []
    size = round(font.size * 3)
    for char in X_CHARS:
        mask = Image.new("L", (size, size))
        ImageDraw.Draw(mask).text(
            (size // 3, size * 2 // 3), char, font=font, fill=255, anchor="ls"
        )
        box = mask.getbbox()
        if box:
            heights.append(box[3] - box[1])
            bottoms.append(box[3] - size * 2 // 3)
    if len(heights) < 3:
        return None
    return sorted(heights)[len(heights) // 2], sorted(bottoms)[len(bottoms) // 2]


def normalise(data, font):
    """Scale a face to X_HEIGHT and return (font, dy) that puts its letters on the baseline.

    Handwriting fonts are often drawn small and high in the em box, so mixing faces letter by
    letter would make the text jump up and down."""
    ink = ink_box(font)
    if not ink:
        return font, 0.0
    scale = min(2.5, max(0.5, X_HEIGHT / ink[0]))
    if abs(scale - 1) > 0.04:
        font = ImageFont.truetype(io.BytesIO(data), max(8, round(FONT_PX * scale)))
        ink = ink_box(font) or ink
    return font, -float(ink[1])


def pen_width(data, size):
    """Median stroke width (px at size) of the x-height letters: ink area over outline length."""
    zoom = 4  # thin strokes are only a pixel or so wide at the drawing size
    font = ImageFont.truetype(io.BytesIO(data), round(size * zoom))
    widths = []
    for char in X_CHARS:
        left, top, right, bottom = map(round, font.getbbox(char, anchor="ls"))
        if right <= left or bottom <= top:
            continue
        mask = Image.new("L", (right - left + 8, bottom - top + 8))
        ImageDraw.Draw(mask).text(
            (4 - left, 4 - top), char, font=font, fill=255, anchor="ls"
        )
        mask = mask.point(lambda p: 255 if p > 127 else 0)
        area = mask.histogram()[255]
        edge = area - mask.filter(ImageFilter.MinFilter(3)).histogram()[255]
        if edge:
            widths.append(2 * area / edge / zoom)
    return sorted(widths)[len(widths) // 2] if len(widths) >= 3 else None


def faces(blobs):
    """Load faces as (font, characters, dy, stroke), matched in size, baseline and pen width.

    Lighter faces are stroked up to the boldest, never the reverse: thinning can break a stroke."""
    if not blobs:
        raise HandwritingError("Upload a handwriting font first.")
    loaded = []
    for data in blobs:
        font, cmap = load(data)
        font, dy = normalise(data, font)
        loaded.append((font, cmap, dy, pen_width(data, font.size)))
    boldest = max(face[3] or 0.0 for face in loaded)
    result = []
    for font, cmap, dy, pen in loaded:
        stroke = min(MAX_STROKE, (boldest - pen) / 2) if pen else 0.0
        # The added ink also reaches below the letters; lift them back onto the baseline.
        result.append((font, cmap, dy - stroke, stroke))
    return result


def blank_paper(rng):
    """Low-frequency paper shading, slightly darker towards the scan bed's foot."""
    field = Image.new("L", (9, 12))
    for y in range(12):
        for x in range(9):
            field.putpixel((x, y), round(242 - 4 * y / 11 + rng.uniform(-2, 2)))
    return field.resize(PAGE, Image.Resampling.BICUBIC)


@dataclass
class Glyph:
    text: str
    font: ImageFont.FreeTypeFont
    scale_x: float
    advance: float
    dy: float = 0.0
    stroke: float = 0.0


@dataclass
class Word:
    runs: list[Glyph]
    width: float


def wrap(fonts, text, width, space, rng):
    """Pick each face once so line breaking and drawing use identical advances."""
    lines = []
    primary = fonts[0]
    for raw in unicodedata.normalize("NFC", text).splitlines():
        line = []
        used = 0.0
        for word in raw.split():
            runs = []
            size = 0.0
            for char in word:
                choices = [face for face in fonts if ord(char) in face[1]]
                font, _, dy, stroke = rng.choice(choices) if choices else primary
                scale_x = rng.uniform(0.96, 1.04)
                advance = max(
                    0.0, font.getlength(char) * scale_x + rng.uniform(-0.55, 0.65)
                )
                if runs and size + advance > width:
                    if line:
                        lines.append(line)
                    lines.append([Word(runs, size)])
                    line, used, runs, size = [], 0.0, [], 0.0
                runs.append(Glyph(char, font, scale_x, advance, dy, stroke))
                size += advance
            if line and used + size > width:
                lines.append(line)
                line, used = [], 0.0
            line.append(Word(runs, size))
            used += size + space
        lines.append(line)
    return lines


def glyph_mask(glyph, rng):
    """Transform around the baseline, allowing room for accents and overhangs."""
    left, top, right, bottom = map(
        round,
        glyph.font.getbbox(glyph.text, anchor="ls", stroke_width=glyph.stroke),
    )
    pad = 8
    x, y = pad - left, pad - top
    mask = Image.new("L", (right - left + 2 * pad, bottom - top + 2 * pad))
    ImageDraw.Draw(mask).text(
        (x, y),
        glyph.text,
        font=glyph.font,
        anchor="ls",
        fill=232,
        stroke_width=glyph.stroke,
    )
    weight = rng.uniform(-0.12, 0.16)
    edge = ImageFilter.MaxFilter(3) if weight > 0 else ImageFilter.MinFilter(3)
    mask = Image.blend(mask, mask.filter(edge), abs(weight))

    # Pillow maps output back to source. Combine small-angle rotation, slant, scaling and
    # vertical jitter in one resampling pass to keep strokes sharp.
    angle = rng.uniform(-0.032, 0.032)
    a, b = 1 / glyph.scale_x, angle + rng.uniform(-0.04, 0.04)
    d, e = -angle, rng.uniform(0.96, 1.04)
    matrix = (
        a,
        b,
        x - a * x - b * y,
        d,
        e,
        y - d * x - e * y + rng.uniform(-0.65, 0.65),
    )
    mask = mask.transform(
        mask.size, Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC
    )
    return mask, x, y


def baseline(rng):
    """Smoothly join irregularly spaced heights across the entire line, including gaps."""
    curve = []
    start = rng.uniform(-4, 4)
    while len(curve) < PAGE[0]:
        end = rng.uniform(-4, 4)
        span = rng.randint(165, 300)
        for i in range(min(span, PAGE[0] - len(curve))):
            t = i / span
            curve.append(start + (end - start) * t * t * (3 - 2 * t))
        start = end
    return curve


def write_page(page, lines, space, rng):
    """Draw as many lines as fit and return the rest."""
    y = MARGIN_TOP
    for index, line in enumerate(lines):
        if y + LINE_H > PAGE[1] - MARGIN_BOTTOM:
            return lines[index:]
        curve = baseline(rng)
        x = MARGIN_X + rng.uniform(-2, 2)
        for word in line:
            ink = INK + rng.randint(-9, 9)
            for glyph in word.runs:
                mask, ox, oy = glyph_mask(glyph, rng)
                drift = curve[min(round(x + glyph.advance / 2), PAGE[0] - 1)]
                page.paste(
                    ink,
                    (round(x) - ox, y + FONT_PX + round(drift + glyph.dy) - oy),
                    mask,
                )
                x += glyph.advance
            x += space
        y += LINE_H
    return []


def scan(page, rng):
    """Place a slightly skewed sheet on a white bed and add correlated sensor grain."""
    w, h = PAGE
    sheet = page.resize((w - 44, h - 52), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(sheet)
    draw.line((0, 0, sheet.width - 1, 0), fill=rng.randint(175, 205))
    draw.line((0, 1, sheet.width - 1, 1), fill=249)
    bed = Image.new("L", PAGE, 255)
    bed.paste(sheet, (rng.randint(22, 29), rng.randint(12, 17)))
    bed = bed.rotate(
        rng.uniform(-0.24, 0.24), resample=Image.Resampling.BICUBIC, fillcolor=255
    )
    # Use the seeded RNG, not Pillow's effect_noise, so a render can be reproduced.
    noise = Image.frombytes("L", PAGE, rng.randbytes(w * h))
    noise = noise.filter(ImageFilter.GaussianBlur(0.74))
    noise = noise.point(lambda p: 128 + (p - 127.5) * 0.095)
    textured = ImageChops.add(bed, noise, offset=-128)
    return Image.composite(bed, textured, bed.point(lambda p: 255 if p == 255 else 0))


def render(text, blobs, seed):
    """Return (pdf bytes, page count, whether text was left out)."""
    body = text.strip()
    if not body:
        raise HandwritingError("The draft is empty.")
    fonts = faces(blobs)
    rng = random.Random(seed)
    space = fonts[0][0].getlength(" ")
    pending = wrap(fonts, body[:MAX_CHARS], PAGE[0] - 2 * MARGIN_X, space, rng)
    pages = []
    while pending and len(pages) < MAX_PAGES:
        page = blank_paper(rng)
        pending = write_page(page, pending, space, rng)
        pages.append(scan(page, rng))
    out = io.BytesIO()
    pages[0].save(
        out,
        "PDF",
        resolution=DPI,
        quality=97,
        save_all=True,
        append_images=pages[1:],
    )
    return out.getvalue(), len(pages), bool(pending) or len(body) > MAX_CHARS


def main():
    job = json.load(sys.stdin)
    blobs = [base64.b64decode(f) for f in job["fonts"]]
    pdf = b""
    try:
        if job.get("text") is None:
            faces(blobs)
            meta = {}
        else:
            pdf, pages, cut = render(job["text"], blobs, job["seed"])
            meta = dict(pages=pages, cut=cut)
    except HandwritingError as exc:
        meta = dict(error=str(exc))
    sys.stdout.buffer.write(json.dumps(meta).encode() + b"\n" + pdf)


if __name__ == "__main__":
    main()
