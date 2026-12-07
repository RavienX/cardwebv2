"""READ-ONLY look at how the products are stored in Atlas (nothing is changed).
Run from the backend folder:
    $env:MONGO_URL = "<the read-only connection string>"
    python peek_products.py                 -> uses MX40604-012
    python peek_products.py MX50604-152     -> another model
Paste the result in the chat (it has no password or key). It shows the keys, the Python type of each value, the _id and the counts,
so that the loader of PROD_db 261124 writes the documents in the same way."""
import collections
import json
import os
import sys

from pymongo import MongoClient

url = os.environ.get("MONGO_URL")
if not url:
    sys.exit('Set MONGO_URL first:  $env:MONGO_URL = "<read-only connection string>"')
mpn = sys.argv[1] if len(sys.argv) > 1 else "MX40604-012"
db = MongoClient(url, serverSelectionTimeoutMS=8000)[os.getenv("DB_NAME", "prod_db")]
P = db[os.getenv("PRODUCTS_COLLECTION", "products")]

print("collections:", sorted(db.list_collection_names()))
print("products documents:", P.estimated_document_count())
d = P.find_one({"B1": mpn})
if not d:
    sys.exit(f"No product with B1 = {mpn}")
print(f"\n_id: {d['_id']!r}  ({type(d['_id']).__name__})")
print(f"\nkeys of {mpn}: {len(d)}")
for k, v in d.items():
    if k != "_id" and v not in (None, ""):
        print(f"  {k}: {type(v).__name__} = {str(v)[:70]!r}")
empty = [k for k, v in d.items() if v in (None, "")]
print(f"\nkeys that are empty or None ({len(empty)}):", ", ".join(empty[:40]))
print("\nkeys that start with B17:", [k for k in d if k.startswith("B17")])
print("keys that start with _ (made by the loader):", [k for k in d if k.startswith("_")])
print("\nFerrari in M1 =", P.count_documents({"M1": "Ferrari"}), "| B1 starting with MX40604 =", P.count_documents({"B1": {"$regex": "^MX40604"}}))
dup = [x["_id"] for x in P.aggregate([{"$group": {"_id": "$B1", "n": {"$sum": 1}}}, {"$match": {"n": {"$gt": 1}}}, {"$limit": 5}])]
print("MPNs with more than one document (first 5):", dup)
print("types of N1 in the collection:", dict(collections.Counter(type(x.get("N1")).__name__ for x in P.find({}, {"N1": 1}).limit(300))))
