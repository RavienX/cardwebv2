"""Makes the picture column for PROD_DB from the picture files named by MPN (MX40604-012_1.jpg ...).
Run from the backend folder:  python make_picture_column.py   ->  writes pictures_by_mpn.csv (MPN;PICT;COUNT)
Paste the PICT column into PROD_DB.xlsx; set PROD_PICTURE_FIELD to its code in the API. Read-only: nothing is changed in the database."""
import csv
import pictures

rows = [(mpn, ";".join(n.rsplit("/", 1)[-1] for n in pictures.for_mpn(mpn))) for mpn in sorted(pictures._index())]
with open("pictures_by_mpn.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["MPN", "PICT", "COUNT"])
    w.writerows((m, p, p.count(";") + 1) for m, p in rows)
print(f"{len(rows)} MPNs with pictures in {pictures.IMAGES} -> pictures_by_mpn.csv")
