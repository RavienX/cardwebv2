"""Puts the pictures in the DEMO (src/data/static.json) from the picture links of PROD_db (B17.a front, B17.b back, B17.c right, B17.d left).
Nothing is written in Atlas: this only changes the demo file, so Sir can check the cards with pictures BEFORE the real data is changed.

Run from the backend folder:
    python add_pictures_to_demo.py prod_db_with_pictures.xlsx
    cd ..
    npm run dev:demo              (look at it: http://localhost:5173)
    git add . ; git commit -m "demo with pictures" ; git push        (GitHub Pages updates the demo)

A copy of the demo file is kept first (static.json.before_pictures). Run it again any time: it replaces the pictures, it does not add twice.
To go back:  copy static.json.before_pictures over static.json."""
import argparse
import json
import shutil
import sys
from pathlib import Path

from update_prod import read_sheet

CODES = ["B17_a", "B17_b", "B17_c", "B17_d"]
STATIC = Path(__file__).resolve().parent.parent / "src" / "data" / "static.json"


def apply(data, links):
    """Sets 'pictures' in every model of the demo (every dict with an 'mpn'). Returns (models changed, MPNs with pictures, models without)."""
    changed, with_pics, without = 0, set(), set()

    def walk(x):
        nonlocal changed
        if isinstance(x, dict):
            mpn = x.get("mpn")
            if isinstance(mpn, str) and ("title" in x or "id" in x):
                urls = [u for u in links.get(mpn, []) if u]
                if urls:
                    if x.get("pictures") != urls:
                        x["pictures"] = urls
                        changed += 1
                    with_pics.add(mpn)
                else:
                    without.add(mpn)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for i in x:
                walk(i)

    walk(data)
    return changed, with_pics, without - with_pics


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="prod_db_with_pictures.xlsx (made by pictures_pilot.py upload)")
    ap.add_argument("--static", default=str(STATIC))
    a = ap.parse_args()
    sheet = read_sheet(a.file, CODES)
    links = {mpn: [v[c] for c in CODES] for mpn, v in sheet.items()}
    static = Path(a.static)
    if not static.exists():
        sys.exit("Demo file not found: " + str(static))
    data = json.loads(static.read_text(encoding="utf-8"))
    changed, with_pics, without = apply(data, links)
    backup = static.with_name(static.name + ".before_pictures")
    if not backup.exists():
        shutil.copyfile(static, backup)
    static.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"demo entries changed: {changed} | models with pictures: {len(with_pics)} | models of the demo without pictures: {len(without)}")
    if without:
        print("  without pictures:", ", ".join(sorted(without)[:40]) + (" ..." if len(without) > 40 else ""))
    print("saved:", static, "| copy of the old one:", backup.name)
