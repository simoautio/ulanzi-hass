"""Write firmware/icons.h: the icons of the clock's own pages, taken from the add-on's icon set.

  .venv/bin/python firmware/export_icons.py
"""
import sys
from pathlib import Path

here = Path(__file__).parent
sys.path.insert(0, str(here.parent / "ulanzi_pages"))
from icons import BUILTIN  # noqa: E402

NAMES = {"thermometer": "ICON_TEMP", "drop": "ICON_HUM", "battery": "ICON_BATT", "calendar": "ICON_DATE"}
lines = ["// Generated from ulanzi_pages/icons.py by firmware/export_icons.py. Icons for the clock's own pages.",
         "#pragma once", ""]
lines += [f'static const char *const {c} = "{BUILTIN["b:" + n]}";' for n, c in NAMES.items()]
(here / "icons.h").write_text("\n".join(lines) + "\n")
