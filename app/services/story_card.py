"""Render a 1080x1920 JPEG card used as an Instagram Story image.

Instagram Stories cannot carry a link or sticker through the publishing API,
so the title and site address are drawn onto the image itself. Pillow's
bundled scalable font is used, which needs no external font files on the host.
"""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1080
HEIGHT = 1920

BACKGROUND = (16, 35, 63)
GOLD = (224, 176, 74)
WHITE = (245, 246, 248)
MUTED = (176, 189, 208)

MARGIN = 96


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    line = ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width:
            line = candidate
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines or [""]


def _fit_title(
    draw: ImageDraw.ImageDraw, title: str, max_width: int, max_height: int
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    for size in range(100, 39, -6):
        font = _font(size)
        lines = _wrap(draw, title, font, max_width)
        line_height = int(size * 1.25)
        if len(lines) * line_height <= max_height:
            return font, lines, line_height
    font = _font(40)
    return font, _wrap(draw, title, font, max_width), 50


def render_story_card(
    title: str,
    *,
    subtitle: str | None = None,
    footer: str | None = None,
    label: str = "POSTAIS DA PARNAIBA",
) -> bytes:
    """Return the card as JPEG bytes (1080x1920, 9:16, under 8 MB)."""
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    content_width = WIDTH - 2 * MARGIN

    label_font = _font(40)
    draw.text(
        (MARGIN, 220),
        label.upper(),
        font=label_font,
        fill=GOLD,
        spacing=8,
    )

    max_title_height = 980
    title_font, title_lines, line_height = _fit_title(
        draw, title.strip() or "Postais da Parnaiba", content_width, max_title_height
    )

    block_height = len(title_lines) * line_height
    y = (HEIGHT - block_height) // 2 - 60
    for line in title_lines:
        draw.text((MARGIN, y), line, font=title_font, fill=WHITE)
        y += line_height

    # Gold rule under the title.
    rule_y = y + 48
    draw.line([(MARGIN, rule_y), (MARGIN + 180, rule_y)], fill=GOLD, width=8)

    if subtitle:
        subtitle_font = _font(48)
        subtitle_lines = _wrap(draw, subtitle, subtitle_font, content_width)
        subtitle_y = rule_y + 48
        for line in subtitle_lines[:4]:
            draw.text((MARGIN, subtitle_y), line, font=subtitle_font, fill=MUTED)
            subtitle_y += 62

    if footer:
        footer_font = _font(38)
        draw.text((MARGIN, HEIGHT - 220), footer, font=footer_font, fill=MUTED)

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90, optimize=True)
    return buffer.getvalue()
