"""Draw the images of the built-in templates. Run it after changing them."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent.parent / "fotomarc" / "templates"
GREEN = "#00ff00"


def smooth(size, draw):
    """Draw at double size and reduce, so the edges are soft."""
    im = Image.new("RGB", (size[0] * 2, size[1] * 2), "#ffffff")
    draw(ImageDraw.Draw(im), *im.size)
    return im.resize(size, Image.Resampling.LANCZOS)


def poster(d, w, h):
    d.rectangle((0, 0, w, h), fill="#12263a")
    for i in range(-10, 24):
        x = i * w / 9
        colour = ("#1b3a57", "#17324b", "#21506f")[i % 3]
        d.polygon([(x, h), (x + w * 0.07, h), (x + w * 0.62, 0), (x + w * 0.55, 0)], fill=colour)
    box = (w * 0.11, h * 0.07, w * 0.89, h * 0.80)
    d.rounded_rectangle((box[0] - w * 0.02, box[1] - w * 0.02, box[2] + w * 0.02, box[3] + w * 0.02),
                        w * 0.05, fill="#f4b942")  # fmt: skip
    d.rounded_rectangle(box, w * 0.035, fill=GREEN)


def calendar(d, w, h):
    d.rectangle((0, 0, w, h * 0.44), fill="#eaf1f6")
    d.polygon([(0, 0), (w * 0.34, 0), (w * 0.16, h * 0.44), (0, h * 0.44)], fill="#1f6f8b")
    d.polygon([(w * 0.36, 0), (w * 0.4, 0), (w * 0.22, h * 0.44), (w * 0.18, h * 0.44)], fill="#f4b942")
    d.rounded_rectangle((w * 0.5, h * 0.04, w * 0.93, h * 0.40), w * 0.03, fill=GREEN)


def card(d, w, h):
    d.rectangle((0, 0, w, h), fill="#0f1c2e")
    shield = [(0.08, 0.1), (0.5, 0.05), (0.92, 0.1), (0.92, 0.82), (0.5, 0.96), (0.08, 0.82)]
    d.polygon([(x * w, y * h) for x, y in shield], fill="#d8dee6")
    inner = [(0.105, 0.12), (0.5, 0.073), (0.895, 0.12), (0.895, 0.805), (0.5, 0.937), (0.105, 0.805)]
    d.polygon([(x * w, y * h) for x, y in inner], fill="#2b4a6f")
    d.rectangle((w * 0.16, h * 0.14, w * 0.84, h * 0.68), fill=GREEN)
    d.rectangle((w * 0.16, h * 0.68, w * 0.84, h * 0.686), fill="#f4b942")


for draw in (poster, calendar, card):
    smooth((1754, 2480), draw).save(OUT / f"{draw.__name__}.png", optimize=True)
