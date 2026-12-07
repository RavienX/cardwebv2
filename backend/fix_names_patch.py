"""Patch for s1_query.py (Sir: a seller may be recognised by car name + colour + year + scale when the page has no MPN).
Run in the backend folder:  python fix_names_patch.py
Makes a backup s1_query.py.bak3.  If a line is not found it stops WITHOUT changing anything and says which one.
What it changes (it only makes the reader read MORE pages and compare names better; the rule that accepts a page as a seller is NOT lowered):
  1. _toks: accents are removed (Coupé = Coupe) so the car name matches.
  2. check(): "1/18MATRIX" (scale glued to the brand) is split, so brand and scale are found.
  3. READ_PCT 55 -> 45: pages whose Google title has the brand and 45% of the facts are read; the page itself still has to pass 75% + brand + colour + scale + same year.
"""
import shutil, sys
from pathlib import Path

P = Path("s1_query.py")
src = P.read_text(encoding="utf-8")

EDITS = [
 ('def _toks(s):\r\n    return set(re.findall(r"[a-z0-9]+", str(s).lower()))',
  'def _toks(s):\r\n    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()  # Coupé = Coupe\r\n    return set(re.findall(r"[a-z0-9]+", s.lower()))'),
 ('    title = f"{title} {extra}".strip()  # extra = the MPN / color / scale written in the listing details\r\n',
  '    title = f"{title} {extra}".strip()  # extra = the MPN / color / scale written in the listing details\r\n    title = re.sub(r"(1\\s*[:/]\\s*\\d{2})(?=[A-Za-z])", r"\\1 ", title)  # "1/18MATRIX" -> "1/18 MATRIX"\r\n'),
 ('READ_PCT = 55 ', 'READ_PCT = 45 '),
 ('import time\r\n', 'import time\r\nimport unicodedata\r\n'),
]
raw = src
crlf = "\r\n" in src
if not crlf:  # the file has LF endings: adapt the patterns
    EDITS = [(a.replace("\r\n", "\n"), b.replace("\r\n", "\n")) for a, b in EDITS]
for old, new in EDITS:
    if src.count(old) != 1:
        print(f"NOT DONE: I did not find exactly one place for:\n  {old[:80]!r}\nNothing was changed. Send me this message.")
        sys.exit(1)
    src = src.replace(old, new)
shutil.copy(P, "s1_query.py.bak3")
P.write_text(src, encoding="utf-8", newline="")
print("OK: s1_query.py patched (backup: s1_query.py.bak3)")