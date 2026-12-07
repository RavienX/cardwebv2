"""Updates ONLY the chosen fields of the products that already are in Atlas (prod_db.products), matching by B1 (MPN).
It never replaces or deletes a document, and it never touches the fields that the loader made (_source_row, _raw_casting_name, STATUS ...).

    python update_prod.py prod_db_with_pictures.xlsx                 -> DRY RUN (reads Atlas, writes nothing): shows what would change
    python update_prod.py prod_db_with_pictures.xlsx --write         -> writes it (needs MONGO_WRITE_URL: a user with write on prod_db.products)
    python update_prod.py FILE.xlsx --only FERRARI_78_MODELS.csv     -> only the MPNs of that list (column mpn), for example the 78 Ferrari
    python update_prod.py FILE.xlsx --fields M0,M9 --write           -> other fields (the code with _ instead of the dot: B17.a -> B17_a)
    WARNING: do not use it for M0, M8, M9, M10, M15 or M23: B5 (the id of the card) is made from them by the loader, so B5 would stay old.

Default fields: B17_a, B17_b, B17_c, B17_d (the picture links). An empty cell of the sheet never erases a value of Atlas (add --clear to allow it).
Before a write it saves prod_update_undo_<date-time>.json with the old values, so the change can be undone.
Set the variables only in this window, never in a file or in the chat:
    $env:MONGO_URL = "<read-only string>"          (for the dry run)
    $env:MONGO_WRITE_URL = "<string with write>"   (for --write)"""
import argparse
import csv
import datetime
import json
import os
import sys

import openpyxl

SHEET = "PROD_DB_mapped_preview"
DEFAULT_FIELDS = "B17_a,B17_b,B17_c,B17_d"


def norm(v):
    """The value as Atlas keeps it: text. Empty -> None, 1951 -> '1951', 1951.0 -> '1951', time(1, 43) -> '1:43'."""
    if v is None:
        return None
    if isinstance(v, datetime.time):
        return f"{v.hour}:{v.minute:02d}"
    if isinstance(v, bool):
        return v
    if isinstance(v, float) and v == int(v):
        v = int(v)
    s = str(v).strip()
    return s or None


def read_sheet(path, fields):
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[SHEET]
    rows = list(ws.iter_rows(min_row=3, values_only=True))      # row 3 = the codes, data from row 5
    codes = [str(c).replace(".", "_") if c else None for c in rows[0]]
    missing = [f for f in ["B1"] + fields if f not in codes]
    if missing:
        sys.exit("The sheet has no column: " + ", ".join(missing))
    idx = {f: codes.index(f) for f in ["B1"] + fields}
    out = {}
    for r in rows[2:]:
        mpn = norm(r[idx["B1"]])
        if mpn:
            out[mpn] = {f: norm(r[idx[f]]) for f in fields}
    return out


def run(a, client=None):
    fields = [f.strip() for f in a.fields.split(",") if f.strip()]
    if any(f.startswith("_") or f in ("B1", "STATUS") for f in fields):
        sys.exit("These fields are not changed by this script: B1, STATUS and the ones that start with _")
    sheet = read_sheet(a.file, fields)
    if a.only:
        keep = {r["mpn"].strip() for r in csv.DictReader(open(a.only, encoding="utf-8-sig"))}
        sheet = {m: v for m, v in sheet.items() if m in keep}
        print(f"only the {len(keep)} MPNs of {a.only}: {len(sheet)} found in the sheet")
    url = (os.environ.get("MONGO_WRITE_URL") if a.write else None) or os.environ.get("MONGO_URL")
    if client is None:
        if not url:
            sys.exit('Set MONGO_URL first:  $env:MONGO_URL = "<read-only string>"  (and MONGO_WRITE_URL for --write)')
        from pymongo import MongoClient
        client = MongoClient(url, serverSelectionTimeoutMS=8000)
    P = client[os.getenv("DB_NAME", "prod_db")][os.getenv("PRODUCTS_COLLECTION", "products")]
    changes, notfound, same, skipped_empty = [], [], 0, 0
    for mpn, new in sheet.items():
        docs = list(P.find({"B1": mpn}, {f: 1 for f in fields}))
        if not docs:
            notfound.append(mpn)
            continue
        old = {f: docs[0].get(f) or None for f in fields}
        diff = {}
        for f in fields:
            if new[f] == old[f]:
                continue
            if new[f] is None and not a.clear:
                skipped_empty += 1
                continue
            diff[f] = (old[f], new[f])
        if diff:
            changes.append((mpn, len(docs), diff))
        else:
            same += 1
    per_field = {f: sum(1 for _, _, d in changes if f in d) for f in fields}
    print(f"sheet rows with MPN: {len(sheet)} | models to change: {len(changes)} | already equal: {same} | not in Atlas: {len(notfound)}")
    print("changes per field:", per_field)
    if skipped_empty:
        print(f"  {skipped_empty} cells are empty in the sheet and filled in Atlas: left as they are (use --clear to erase them)")
    if notfound:
        print("  not in Atlas (first 10):", ", ".join(notfound[:10]))
    with open("prod_update_plan.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["mpn", "documents", "field", "old", "new"])
        for mpn, n, d in changes:
            for k, (o, nw) in d.items():
                w.writerow([mpn, n, k, o, nw])
    print("prod_update_plan.csv written (every change, one per row).")
    for mpn, n, d in changes[:3]:
        print("  e.g.", mpn, {k: v[1] for k, v in d.items()})
    if not a.write:
        print("DRY RUN: nothing was written. Add --write to apply it.")
        return changes
    if not changes:
        print("Nothing to write.")
        return changes
    undo = f"prod_update_undo_{datetime.datetime.now():%Y%m%d_%H%M%S}.json"
    json.dump({m: {k: v[0] for k, v in d.items()} for m, _, d in changes}, open(undo, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("old values saved in", undo)
    done = 0
    for mpn, _, d in changes:
        res = P.update_many({"B1": mpn}, {"$set": {k: v[1] for k, v in d.items()}})
        done += res.modified_count
    print(f"written: {done} documents modified.")
    return changes


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="the PROD_db xlsx (for the pictures: prod_db_with_pictures.xlsx)")
    ap.add_argument("--fields", default=DEFAULT_FIELDS)
    ap.add_argument("--only", help="a CSV with a column mpn: only those models")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--clear", action="store_true", help="an empty cell of the sheet erases the value of Atlas")
    run(ap.parse_args())
