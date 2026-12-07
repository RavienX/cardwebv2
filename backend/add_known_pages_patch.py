"""Patch 3 for s1_query.py. Run in the backend folder:  python add_known_pages_patch.py
Adds the exact store pages of MX40604-011 (found by hand) to KNOWN_PAGES (the same list Sir's pages for -151, -152, -162 are in).
Makes a backup s1_query.py.bak5. If the line is not found it stops WITHOUT changing anything.
"""
import shutil, sys
from pathlib import Path

P = Path("s1_query.py")
src = P.read_text(encoding="utf-8")
nl = "\r\n" if "\r\n" in src else "\n"
old = "KNOWN_PAGES = {"
new = (
    'KNOWN_PAGES = {' + nl +
    '    "MX40604-011": ["https://www.carmodel.com/fr/matrix-scale-models/mx40604-011/1-43/ferrari/212-inter-vignale-coupe-bumblebee-ch-0197el-1952/121372",' + nl +
    '                    "https://www.baloccomodel.com/50350-ferrari-212-inter-vignale-coupe-bumblebee-0197el-1952-1-43",' + nl +
    '                    "https://www.modelcarswholesale.com/matrix-scale-models/mx40604-011/1-43/ferrari/212-inter-vignale-coupe-bumblebee-ch-0197el-1952/121372"],' + nl +
    '   '
)
if src.count(old) != 1 or '"MX40604-011"' in src.split(old)[1][:400]:
    print("NOT DONE: KNOWN_PAGES was not found once (or the pages are already there). Nothing was changed. Send me this message.")
    sys.exit(1)
shutil.copy(P, "s1_query.py.bak5")
P.write_text(src.replace(old, new), encoding="utf-8", newline="")
print("OK: s1_query.py patched (backup: s1_query.py.bak5)")