"""Patch 2 for s1_query.py (run AFTER fix_names_patch.py).  Run in the backend folder:  python fix_colors_patch.py
Makes a backup s1_query.py.bak4.  If a line is not found it stops WITHOUT changing anything.
Why: stores in German / French / Italian / Spanish / Dutch write the colour in their language ("gelb/schwarz", "jaune/noire") and many shops
do not write the brand "Matrix" in the title. The reader threw those pages away before reading them. Changes:
  1. check(): the colour words of other languages are also understood (gelb = yellow, noire = black ...).
  2. read_pages: a Google page whose title has the colour and at least 50% of the facts is READ even if the brand is not in the title.
     The page itself still has to pass the same rule (>= 75%, brand, colour, scale, same year, no other code) to be accepted as a seller.
"""
import shutil, sys
from pathlib import Path

P = Path("s1_query.py")
src = P.read_text(encoding="utf-8")
nl = "\r\n" if "\r\n" in src else "\n"

HELPER = '''_COLORS_EN = {
    "yellow": "gelb jaune giallo amarillo geel", "black": "schwarz noir noire nero negro zwart", "red": "rot rouge rosso rojo rood",
    "blue": "blau bleu blu azul blauw", "green": "grun gruen vert verde groen", "white": "weiss weiB blanc bianco blanco wit",
    "grey": "grau gris grigio gris grijs gray", "gray": "grau gris grigio grijs grey", "silver": "silber argent argento plata zilver",
    "brown": "braun marron marrone bruin", "orange": "arancio naranja oranje", "cream": "creme crema",
}
_COLOR_WORD = {w: en for en, ws in _COLORS_EN.items() for w in ws.lower().split()}


def _add_colors_en(title):
    """Adds the English colour words to a title written in another language (the original text stays)."""
    plain = unicodedata.normalize("NFKD", str(title)).encode("ascii", "ignore").decode().lower()
    extra = [_COLOR_WORD[w] for w in re.findall(r"[a-z]+", plain) if w in _COLOR_WORD]
    return f"{title} {' '.join(extra)}" if extra else title


'''
EDITS = [
 ('def check(model, title, extra=""):', HELPER + 'def check(model, title, extra=""):'),
 ('# "1/18MATRIX" -> "1/18 MATRIX"\n', '# "1/18MATRIX" -> "1/18 MATRIX"\n    title = _add_colors_en(title)  # gelb = yellow, noire = black ...\n'),
 ('READ_PCT = 45 ', 'READ_PCT_NOBRAND = 50  # a title with the colour and this % of the facts is read even without the brand (many shops do not write it)\nREAD_PCT = 45 '),
 ('near_model = r["checks"].get("brand") and (r["checks"].get("pct") or 0) >= READ_PCT',
  'near_model = (r["checks"].get("brand") and (r["checks"].get("pct") or 0) >= READ_PCT) or (r["checks"].get("color") and (r["checks"].get("pct") or 0) >= READ_PCT_NOBRAND)'),
]
if nl == "\r\n":
    EDITS = [(a.replace("\n", "\r\n"), b.replace("\n", "\r\n")) for a, b in EDITS]
for old, new in EDITS:
    if src.count(old) != 1:
        print(f"NOT DONE: I did not find exactly one place for:\n  {old[:80]!r}\n(Did you run fix_names_patch.py first?) Nothing was changed. Send me this message.")
        sys.exit(1)
    src = src.replace(old, new)
shutil.copy(P, "s1_query.py.bak4")
P.write_text(src, encoding="utf-8", newline="")
print("OK: s1_query.py patched (backup: s1_query.py.bak4)")