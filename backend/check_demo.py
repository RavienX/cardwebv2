"""Audit of the DEMO data before showing it to Sir. No network, no keys, nothing is changed.

    cd backend
    python check_demo.py

It reads ../src/data/static.json (what GitHub Pages shows) and prints, for the 4 models that Sir reviews and for the 78 Ferrari:
the sellers by status, the stores read against Sir's statuses, and every PROBLEM it finds (feeders, pages of Google, prices with a decimal comma,
VAT notes of the old rule, Sellers card without rows, S1 page without stores).
"""
import collections
import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "src" / "data" / "static.json"
REVIEW = ["MX50604-151", "MX50604-152", "MX40604-162", "MXR40604-031"]
FEEDERS = ("alldiecast.", "picclick.", "coches-miniaturas.", "google.")  # Sir 261102 / 261104
ORDER = ["ACTIVE", "GO", "PRE-ORDER", "ENDED", "STOCK OUT", "NOT AVAILABLE"]  # Get, Pre-order, Ended, Stock out, Not available

d = json.load(open(STATIC, encoding="utf-8"))
s1 = {v["mpn"]: v for k, v in d.items() if k.startswith("/api/s1/") and isinstance(v, dict) and v.get("mpn")}
problems = []


def sellers_of(mpn):
    v = s1.get(mpn)
    return d.get(f"/api/products/{v['pid']}/sellers", []) if v else []


def audit(mpn, verbose):
    v = s1.get(mpn)
    if not v:
        problems.append(f"{mpn}: no S1 page in the demo")
        return
    rows = sellers_of(mpn)
    by = collections.Counter((r.get("status_label") or "").upper() for r in rows)
    if not rows and mpn in REVIEW:
        problems.append(f"{mpn}: the Sellers card has no rows")
    ranks = [ORDER.index(r.get("status_label", "NOT AVAILABLE").upper()) if (r.get("status_label") or "").upper() in ORDER else 9 for r in rows]
    if ranks != sorted(ranks):
        problems.append(f"{mpn}: the Sellers card is not in the order Get, Pre-order, Ended, Stock out, Not available")
    for r in rows:
        name = (r.get("name") or "").lower()
        host = (r.get("url") or "").lower().split("/")[2] if (r.get("url") or "").count("/") >= 2 else ""
        if any(f in name or f in host for f in FEEDERS):
            problems.append(f"{mpn}: feeder / Google as seller: {r.get('name')}")
        label = str(r.get("price_label") or "")
        if re.search(r"\d,\d{1,2}(?!\d)", label):
            problems.append(f"{mpn}: price with a decimal comma: {r.get('name')} {label}")
        if r.get("status_label") and not r.get("url"):
            problems.append(f"{mpn}: {r.get('name')} has no link")
    stores = (v.get("stores") or {}).get("rows") or []
    if not stores and mpn in REVIEW:
        problems.append(f"{mpn}: the S1 page has no 'STORES read' (run: python s1_query.py read --mpn {mpn} --from-static --firecrawl --to-demo)")
    for s_ in stores:
        if any(f in (s_.get("domain") or "").lower() for f in FEEDERS):
            problems.append(f"{mpn}: feeder / Google in STORES read: {s_.get('domain')}")
        if "VAT" in (s_.get("evidence") or "") and "removed" in (s_.get("evidence") or ""):
            problems.append(f"{mpn}: the price of {s_.get('domain')} still has the old VAT rule ({s_.get('evidence')[:60]}): run read again")
        if re.search(r"\d,\d{1,2}(?!\d)", str(s_.get("price") or "")):
            problems.append(f"{mpn}: STORES read price with a decimal comma: {s_.get('domain')} {s_.get('price')}")
    sir = [s_ for s_ in stores if s_.get("sir")]
    ok = [s_ for s_ in sir if s_["status"] == s_["sir"]]
    if verbose:
        print(f"\n{mpn}  (S1 page of {v.get('generated_at', '?')[:10]}, stores read {((v.get('stores') or {}).get('date') or '?')})")
        print(f"  sellers: {len(rows)}  {dict(by)}")
        print(f"  stores read: {len(stores)}  | against Sir's statuses: {len(ok)} of {len(sir)}")
        for s_ in sir:
            if s_["status"] != s_["sir"]:
                print(f"    DIFFERENT: {s_['domain']}  we read {s_['status']}, Sir {s_['sir']}")
        print("  first rows:", [(r["name"], r["status_label"], r.get("price_label")) for r in rows[:4]])
    return len(rows), len(ok), len(sir)


print(f"Demo data: {STATIC.name}, {len(d)} keys, {len(s1)} models with S1 page")
tot = [0, 0]
for m in REVIEW:
    out = audit(m, True)
    if out:
        tot[0] += out[1]
        tot[1] += out[2]
print(f"\nSir's statuses in the 4 models: {tot[0]} of {tot[1]} match")
n_empty = 0
for m in sorted(s1):
    if m in REVIEW:
        continue
    audit(m, False)
    n_empty += 0 if sellers_of(m) else 1
print(f"The other {len(s1) - len(REVIEW)} Ferrari: {n_empty} without sellers (not yet run)")
real = problems
print("\nPROBLEMS (" + str(len(real)) + "):" if real else "\nNO PROBLEMS in the 4 models and in the rest.")
for p in real:
    print(" -", p)