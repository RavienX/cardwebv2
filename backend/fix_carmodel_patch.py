"""Patch 5 for s1_query.py. Run in the backend folder:  python fix_carmodel_patch.py
carmodel.com (Frank saw it in the browser, 261203): when a model is not available the page shows a red "No disponible / Non disponible" but the price
is written as "Precio anterior / Prix precedent" (previous price) and there is no buy button. The reader did not see the red label and said GO.
Rule added: a carmodel.com page whose price is a "previous price" is NOT AVAILABLE (it only changes carmodel.com pages that were read as GO).
Makes a backup s1_query.py.bak7. If the line is not found it stops WITHOUT changing anything.
"""
import shutil, sys
from pathlib import Path

P = Path("s1_query.py")
src = P.read_text(encoding="utf-8")
nl = "\r\n" if "\r\n" in src else "\n"
old = "                status, ev = read_status(win, price_in(near))" + nl
new = old + (
    '                if "carmodel.com" in dom and status == "GO" and re.search(r"precio anterior|prix pr[eé]c[eé]dent|previous price|prezzo precedente|vorheriger preis|vorige prijs|poprzednia cena", ptxt.lower()):' + nl +
    '                    status, ev = "NOT AVAILABLE", "carmodel.com shows the price as previous price (the browser shows Not available)"' + nl
)
if src.count(old) != 1:
    print("NOT DONE: I did not find exactly one place for the status line. Nothing was changed. Send me this message.")
    sys.exit(1)
shutil.copy(P, "s1_query.py.bak7")
P.write_text(src.replace(old, new), encoding="utf-8", newline="")
print("OK: s1_query.py patched (backup: s1_query.py.bak7)")