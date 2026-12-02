"""Copy the clock's font, exactly as ESPHome compiled it, to the add-on for its preview.

Run after `esphome compile firmware/ulanzi.yaml` whenever the font or glyph list changes:
  .venv/bin/python firmware/export_font.py
"""
import json
import re
from pathlib import Path

here = Path(__file__).parent
src = (here / ".esphome/build/ulanzi/src/main.cpp").read_text()
data = [int(b, 16) for b in re.search(r"uint8_t_id\[\] PROGMEM = \{([^}]*)\}", src)[1].split(",")]
table = re.search(r"font_glyph_id\[\] PROGMEM = \{(.*?)\};", src)[1]

font = {}
for cp, off, adv, ox, oy, w, h in re.findall(
        r"\{(\d+), \(uint8_t_id \+ (\d+)\), (-?\d+), (-?\d+), (-?\d+), (\d+), (\d+)\}", table):
    off, w, h = int(off), int(w), int(h)
    bits = "".join(f"{b:08b}" for b in data[off:off + (w * h + 7) // 8])  # 1 bit per pixel, row by row
    font[chr(int(cp))] = {"a": int(adv), "x": int(ox), "y": int(oy), "rows": [bits[r * w:(r + 1) * w] for r in range(h)]}

assert font["1"]["rows"], "glyph table not found in the build output"
(here.parent / "ulanzi_pages/font.json").write_text(json.dumps(font, ensure_ascii=False, separators=(",", ":")))
print(len(font), "glyphs")
for row in range(7):  # eyeball check
    print("".join("".join("#" if c == "1" else "." for c in (g["rows"][row - g["y"]] if 0 <= row - g["y"] < len(g["rows"]) else "0" * len(g["rows"][0] if g["rows"] else "")).ljust(g["a"], "0")) for g in (font[ch] for ch in "12:45 Sää 21.5°C")))
