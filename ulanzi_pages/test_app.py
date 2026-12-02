import io

import pytest
from PIL import Image

from app import MAX_PAGES, clean_pages, icon_hex


def png(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_icon_hex():
    img = Image.new("RGBA", (8, 8), (0, 0, 0, 0))  # transparent -> black
    img.putpixel((0, 0), (255, 0, 0, 255))
    img.putpixel((7, 7), (0, 0, 255, 255))
    h = icon_hex(png(img))
    assert len(h) == 8 * 8 * 3 * 2
    assert h.startswith("ff0000") and h.endswith("0000ff")
    assert h[6:12] == "000000"
    assert len(icon_hex(png(Image.new("RGB", (40, 40), "white")))) == 384  # bigger images are scaled


def test_clean_pages():
    (p,) = clean_pages([{"template": "{{ 1 }}", "icon": " 2355 ", "color": "#FF8800", "seconds": "9999"}])
    assert p["icon"] == "2355" and p["color"] == "#ff8800" and p["seconds"] == 600 and p["id"]
    for bad in (
        {"not": "a list"},
        [{"icon": "../etc"}],
        [{"color": "red"}],
        [{"seconds": "soon"}],
        [{"id": "a"}, {"id": "a"}],
        [{}] * (MAX_PAGES + 1),
    ):
        with pytest.raises(ValueError):
            clean_pages(bad)
