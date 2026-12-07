"""Read-only audit of SELL_db: finds listings that probably point to the wrong model. Changes nothing.
Run from the backend folder with MONGO_URL set (same as the API):   python audit_sell_db.py
Optional env: DB_NAME (prod_db), SELL_COLLECTION (sell_db), PRODUCTS_COLLECTION (products), AUDIT_SAMPLE (5000)"""
import collections
import os
import re

from pymongo import MongoClient

db = MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=8000)[os.getenv("DB_NAME", "prod_db")]
S, P = db[os.getenv("SELL_COLLECTION", "sell_db")], db[os.getenv("PRODUCTS_COLLECTION", "products")]
N = int(os.getenv("AUDIT_SAMPLE", "5000"))
top = lambda field, k=8: S.aggregate([{"$group": {"_id": "$" + field, "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": k}])
norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())

print(f"SELL_db: {S.estimated_document_count()} documents\n")
for f in ("_status", "PR1", "PR3"):
    print(f"{f}:", ", ".join(f"{r['_id']}={r['n']}" for r in top(f)))

sample = list(S.find({}).limit(N))
print(f"\n── 1. Fields (first {len(sample)} docs): how often each is filled")
fill = collections.Counter(k for d in sample for k, v in d.items() if v not in (None, "", []))
print(", ".join(f"{k} {100 * n // len(sample)}%" for k, n in sorted(fill.items()) if not k.startswith("_id")))

print("\n── 2. Does any text field contain the model's own MPN (B1)? A title field that does is the key to a reliable match")
hit, tot = collections.Counter(), collections.Counter()
for d in sample:
    b1 = norm(d.get("B1"))
    for k, v in d.items():
        if isinstance(v, str) and len(v) > 25 and not v.startswith("http") and b1:
            tot[k] += 1
            hit[k] += b1 in norm(v)
for k in tot:
    print(f"  {k}: contains its own MPN in {100 * hit[k] // tot[k]}% of {tot[k]} docs")
if not tot:
    print("  no long text field found (no listing title is stored)")

print("\n── 3. Same eBay item (SC2) attached to MORE THAN ONE MPN (the Yellow/Black vs Red/Black case)")
rows = list(S.aggregate([{"$match": {"_status": "Approved", "SC2": {"$nin": [None, ""]}}},
                         {"$group": {"_id": "$SC2", "mpns": {"$addToSet": "$B1"}, "seller": {"$first": "$SC3"}}},
                         {"$match": {"mpns.1": {"$exists": True}}}, {"$sort": {"_id": 1}}]))
print(f"  {len(rows)} item numbers are shared by several MPNs")
for r in rows[:10]:
    print(f"  item {r['_id']} ({r['seller']}): {', '.join(map(str, sorted(r['mpns'])))}")

print("\n── 4. Item number in the link (SC1) differs from SC2")
bad = [d for d in sample if d.get("SC1") and d.get("SC2") and (m := re.search(r"/itm/(\d+)", d["SC1"])) and m.group(1) != str(d["SC2"])]
print(f"  {len(bad)} of {len(sample)} docs")

print("\n── 5. Coverage: Approved + ACTIVE listings per Ferrari model")
mpns = [d["B1"] for d in P.find({"M1": "Ferrari"}, {"B1": 1}) if d.get("B1")]
have = {r["_id"] for r in S.aggregate([{"$match": {"B1": {"$in": mpns}, "_status": "Approved", "PR3": "ACTIVE"}},
                                       {"$group": {"_id": "$B1"}}])}
print(f"  {len(have)} of {len(mpns)} Ferrari models have at least one listing")
noprice = S.count_documents({"_status": "Approved", "PR3": "ACTIVE", "$or": [{"PR5": None}, {"PR5": ""}, {"SC1": None}, {"SC1": ""}]})
print(f"  Approved + ACTIVE listings without a price or a link: {noprice}")
