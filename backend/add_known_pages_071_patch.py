"""Patch 4 for s1_query.py (run AFTER add_known_pages_patch.py). Run in the backend folder:  python add_known_pages_071_patch.py
Adds the exact store pages of MX40604-071 (found by hand) to KNOWN_PAGES. Makes a backup s1_query.py.bak6.
If the line is not found it stops WITHOUT changing anything.
"""
import shutil, sys
from pathlib import Path

P = Path("s1_query.py")
src = P.read_text(encoding="utf-8")
nl = "\r\n" if "\r\n" in src else "\n"
old = "KNOWN_PAGES = {"
new = (
    'KNOWN_PAGES = {' + nl +
    '    "MX40604-071": ["https://www.carmodel.com/es/matrix-scale-models/mx40604-071/1-43/ferrari/250gt-cabriolet-series-1-1957/136283",' + nl +
    '                    "https://www.art-toys.co/ferrari-250gt-cabrio-s-1-pininfarina-1957red.html"],'
)
if src.count(old) != 1 or '"MX40604-071"' in src:
    print("NOT DONE: KNOWN_PAGES was not found once (or MX40604-071 is already there). Nothing was changed. Send me this message.")
    sys.exit(1)
shutil.copy(P, "s1_query.py.bak6")
P.write_text(src.replace(old, new), encoding="utf-8", newline="")
print("OK: s1_query.py patched (backup: s1_query.py.bak6)")