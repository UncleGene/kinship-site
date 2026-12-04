"""Draw fictional archival media used by the demo bundle."""

from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE = (1040, 760)
PAPER = "#eee1c1"
INK = "#3e3226"


def portrait(people: tuple[tuple[int, bool], ...], seed: int) -> Image.Image:
    """A sepia illustration styled as a mounted studio photograph."""
    rng = random.Random(seed)
    image = Image.new("L", SIZE, 141)
    draw = ImageDraw.Draw(image)
    for y in range(34, 728):
        shade = int(143 + 52 * math.sin(y / 370))
        draw.line((34, y, 1006, y), fill=shade)
    for x in (65, 975):
        for stripe in range(-24, 25, 8):
            draw.line((x + stripe, 36, x + stripe, 725), fill=109 + abs(stripe))
    for x, hat in people:
        y = 320 + rng.randrange(-36, 32)
        draw.ellipse((x - 170, y + 116, x + 170, 860), fill=39, outline=29, width=7)
        draw.polygon(((x - 72, y + 135), (x + 72, y + 135), (x, y + 345)), fill=214)
        draw.polygon(
            ((x - 40, y + 120), (x + 42, y + 120), (x + 36, y + 180), (x - 37, y + 180)), fill=147
        )
        draw.polygon(
            (
                (x - 22, y + 183),
                (x, y + 194),
                (x + 22, y + 183),
                (x + 18, y + 214),
                (x, y + 206),
                (x - 18, y + 214),
            ),
            fill=52,
        )
        draw.ellipse((x - 95, y - 105, x + 95, y + 142), fill=52)
        draw.ellipse((x - 74, y - 64, x + 76, y + 130), fill=177)
        draw.arc((x - 75, y - 97, x + 77, y + 115), 185, 355, fill=52, width=20)
        draw.ellipse((x - 70, y - 39, x - 29, y + 100), fill=157)
        for dx in (-33, 29):
            draw.arc((x + dx - 17, y + 5, x + dx + 16, y + 22), 193, 349, fill=59, width=4)
            draw.ellipse((x + dx - 4, y + 15, x + dx + 4, y + 20), fill=44)
        draw.line((x + 2, y + 27, x - 6, y + 58, x + 13, y + 59), fill=129, width=4)
        draw.arc((x - 25, y + 72, x + 25, y + 90), 15, 167, fill=86, width=4)
        if hat:
            draw.rounded_rectangle((x - 91, y - 123, x + 88, y - 63), 23, fill=42)
            draw.ellipse((x - 131, y - 81, x + 130, y - 53), fill=47)
    draw.rectangle((0, 0, *SIZE), outline=226, width=34)
    draw.rectangle((33, 33, 1006, 726), outline=83, width=3)
    grain = Image.frombytes("L", SIZE, rng.randbytes(SIZE[0] * SIZE[1]))
    image = Image.blend(image, grain, 0.10)
    return ImageOps.colorize(image, "#251a13", "#f7e9cb")


def record(
    heading: str,
    reference: str,
    rows: tuple[tuple[str, str], ...],
    note: str,
) -> Image.Image:
    """Draw a sample register leaf with readable entries and a fictional archive stamp."""
    image = Image.new("RGB", (990, 1270), PAPER)
    draw = ImageDraw.Draw(image)
    draw.rectangle((34, 34, 955, 1235), outline="#8f7052", width=4)
    draw.rectangle((47, 47, 942, 1222), outline="#bca37c", width=2)
    draw.text((80, 82), "BIRCH FORD  /  DEMONSTRATION ARCHIVE", font=font(21), fill=INK)
    draw.text((80, 145), heading, font=font(53), fill=INK)
    draw.text((80, 240), reference, font=font(25), fill="#6f5540")
    y = 325
    for label, value in rows:
        draw.line((80, y, 910, y), fill="#bca37c", width=2)
        draw.text((83, y + 21), label.upper(), font=font(19), fill="#6f5540")
        draw.text((320, y + 12), value, font=font(28), fill=INK)
        y += 84
    draw.line((80, y, 910, y), fill="#bca37c", width=2)
    draw.text((80, y + 32), note, font=font(22), fill="#6f5540")
    draw.ellipse((670, 955, 910, 1195), outline="#925448", width=4)
    draw.ellipse((684, 969, 896, 1181), outline="#925448", width=2)
    draw.text((790, 1060), "FICTIONAL", anchor="mm", font=font(23), fill="#925448")
    draw.text((790, 1095), "DEMO COPY", anchor="mm", font=font(19), fill="#925448")
    return image


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def medal() -> Image.Image:
    """A fictional enamel-and-brass teaching medal."""
    image = Image.new("RGB", (650, 650), "#e7d5ae")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((28, 28, 622, 622), 34, outline="#ac9366", width=5)
    draw.polygon(((215, 74), (435, 74), (398, 250), (325, 296), (252, 250)), fill="#244943")
    draw.rectangle((306, 74, 344, 267), fill="#e0b95a")
    draw.ellipse((141, 232, 509, 602), fill="#986b35", outline="#684725", width=7)
    draw.ellipse((161, 252, 489, 582), fill="#d3a858", outline="#f1cf80", width=8)
    draw.ellipse((186, 278, 464, 556), outline="#99713b", width=4)
    for x, y in ((325, 354), (283, 389), (367, 389), (250, 432), (400, 432)):
        draw.ellipse((x - 35, y - 35, x + 35, y + 35), fill="#65613b")
    draw.line((325, 359, 325, 480), fill="#65613b", width=19)
    draw.text((325, 520), "DEMO  •  1938", anchor="mm", font=font(22), fill="#684725")
    return image


def image_bytes(image: Image.Image) -> bytes:
    with io.BytesIO() as stream:
        image.save(stream, "PNG")
        return stream.getvalue()


def pdf_bytes(pages: list[Image.Image]) -> bytes:
    with io.BytesIO() as stream:
        pages[0].save(
            stream, "PDF", save_all=True, append_images=pages[1:], creationDate=None, modDate=None
        )
        return stream.getvalue()
