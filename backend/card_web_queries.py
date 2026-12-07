"""All MongoDB reads for CARD_web, against the real PROD_db / SELL_db collections in Atlas.
main.py only exposes these as HTTP endpoints.

PROD_db  (prod_db.products): one document per MPN Mark (B5); fields are the BDB codes (N1, M1, C6 ...).
SELL_db  (prod_db.sell_db) : insert-only history of every search run; one document per listing found.
"""
import os
import re
from datetime import datetime, timezone

from bson import ObjectId

import pictures

PRODUCTS = os.getenv("PRODUCTS_COLLECTION", "products")
SELL = os.getenv("SELL_COLLECTION", "sell_db")

# A series gets a Subseries level when it has MORE than this many models and its models carry a subseries.
SUBSERIES_MIN_MODELS = int(os.getenv("SUBSERIES_MIN_MODELS", "20"))

# ── The ONLY place that knows PROD_db field codes. Change a mapping here, nothing else moves. ──
F = {
    "scale": "N1", "brand": "N2", "mark": "M1",
    "series": "C6", "subseries": "C7",
    "model": "M8", "version": "M9", "version2": "M10", "version3": "M11",
    "body_style": "M19", "coachbuilder": "M15", "year": "M23", "color": "B10",
    "mpn": "B1", "pid": "B5", "casting": "B8_b",
}
PICTURE_CODES = ["B17_a", "B17_b", "B17_c", "B17_d"]   # front, back, right, left (links of ImageKit written by pictures_pilot.py upload)
_USED = list(F.values()) + ["_raw_casting_name", "R1", "R3", "R5", "R6", "M30", "M31"] + PICTURE_CODES
_PROJ = {"_id": 0, **{c: 1 for c in _USED}}


def _p(db):
    return db[PRODUCTS]


def _s(db):
    return db[SELL]


def _scale_key(scale):
    try:
        return int(scale.split(":")[1])
    except (IndexError, ValueError):
        return 10**9


def _natural(value):
    s = str(value)
    return (0, int(s), s) if s.isdigit() else (1, 0, s.lower())  # 206 < 250 < 1000 < "F"


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


# ───────────────────────── PROD_db ─────────────────────────

def _race(d):
    return " ".join(str(d[c]) for c in ("R3", "R5", "R6") if d.get(c)) or None  # race name, car number, race year


_MIN = SUBSERIES_MIN_MODELS


def _by_hundreds(model):
    """Ferrari model numbers: 212 -> ("SERIES 200", "212"); "212/225" -> ("SERIES 200", "212")."""
    m = re.match(r"\s*(\d{3})", str(model or ""))
    return (f"SERIES {int(m.group(1)) // 100 * 100}", m.group(1)) if m else (None, None)


# Marks whose Series / Subseries come from the model number while PROD_db has no model grouping for them yet.
# Remove a mark here once its M30 / M31 are filled in PROD_db (those always win).
GROUPING_RULES = {"Ferrari": _by_hundreds}


def _grouping(d):
    """(series, subseries) shown in the cards.
    1. M30 / M31 (Model Grouping / SUB-Grouping from the Mark's own catalogue) when PROD_db has them,
    2. else the rule of the mark (GROUPING_RULES), 3. else the brand's own C6 / C7."""
    s, sub = d.get("M30") or None, d.get("M31") or None
    if not s and not sub:
        rule = GROUPING_RULES.get(d.get(F["mark"]))
        s, sub = rule(d.get(F["model"])) if rule else (None, None)
    return (s or d.get(F["series"]) or None), (sub or d.get(F["subseries"]) or None)


def _norm(d):
    """A PROD_db document -> the field names the UI uses."""
    g = lambda k: d.get(F[k]) or None
    series_, subseries_ = _grouping(d)
    title = d.get(F["casting"]) or d.get("_raw_casting_name") or " ".join(
        str(x) for x in (g("mark"), g("model"), g("version"), g("version2"), g("coachbuilder"), g("year"), g("color")) if x)
    return {"id": d.get(F["pid"]), "mpn": g("mpn"), "title": title,
            "pictures": pictures.for_mpn(g("mpn"), d.get(pictures.PICTURE_FIELD) if pictures.PICTURE_FIELD else None, [d.get(c) for c in PICTURE_CODES]),
            "scale": g("scale"), "brand": g("brand"), "mark": g("mark"), "series": series_, "subseries": subseries_,
            "model": g("model"), "version": g("version"), "version2": g("version2"), "version3": g("version3"),
            "body_style": g("body_style"), "coachbuilder": g("coachbuilder"), "race_details": _race(d),
            "year_label": str(g("year")) if g("year") else None, "color": g("color")}


def scales_brands(db):
    """Level 1: [{scale, brands:[{brand, count}]}], scales ordered 1:18 -> 1:43 ..."""
    rows = _p(db).aggregate([
        {"$match": {F["scale"]: {"$ne": None}, F["brand"]: {"$ne": None}}},
        {"$group": {"_id": {"scale": "$" + F["scale"], "brand": "$" + F["brand"]}, "count": {"$sum": 1}}},
    ])
    scales = {}
    for r in rows:
        scales.setdefault(r["_id"]["scale"], []).append({"brand": r["_id"]["brand"], "count": r["count"]})
    return [{"scale": s, "brands": sorted(b, key=lambda x: x["brand"])}
            for s, b in sorted(scales.items(), key=lambda kv: _scale_key(kv[0]))]


def _rows(db, scale, brand, mark=None):
    flt = {F["scale"]: scale, F["brand"]: brand, F["mark"]: mark if mark else {"$ne": None}}
    return [_norm(d) for d in _p(db).find(flt, _PROJ)]


def _uses_subseries(rows):
    """The Subseries card exists for a MARK with more than 20 models (Specific workbook), when its models have subseries."""
    return len(rows) > _MIN and any(r["subseries"] for r in rows)


def marks(db, scale, brand):
    """Level 2: marks (Ferrari, Alfa Romeo ...) of a scale + brand."""
    by = {}
    for r in _rows(db, scale, brand):
        e = by.setdefault(r["mark"], {"models": 0, "series": set()})
        e["models"] += 1
        e["series"].add(r["series"])
    out = [{"mark": m, "models": e["models"], "series": len(e["series"] - {None})} for m, e in by.items()]
    return sorted(out, key=lambda r: r["mark"].lower())


def series(db, scale, brand, mark):
    """C6 · series of a mark. has_subseries tells the UI to open the Subseries card (C7) before the models."""
    rows = _rows(db, scale, brand, mark)
    uses = _uses_subseries(rows)
    by = {}
    for r in rows:
        if r["series"]:
            e = by.setdefault(r["series"], {"models": 0, "sub": False})
            e["models"] += 1
            e["sub"] = e["sub"] or bool(r["subseries"])
    out = [{"series": s, "models": e["models"], "has_subseries": uses and e["sub"]} for s, e in by.items()]
    return sorted(out, key=lambda r: _natural(r["series"]))


def subseries(db, scale, brand, mark, series_name):
    """C7 · subseries of a series. [] when the mark doesn't use the level."""
    rows = _rows(db, scale, brand, mark)
    if not _uses_subseries(rows):
        return []
    by = {}
    for r in rows:
        if r["series"] == series_name and r["subseries"]:
            by[r["subseries"]] = by.get(r["subseries"], 0) + 1
    return sorted(({"subseries": k, "models": v} for k, v in by.items()), key=lambda r: _natural(r["subseries"]))


def models(db, scale, brand, mark, series_name, subseries_name=None):
    """C20 · model cards / list rows of a series (or of one subseries), each with its GO / STOCK OUT ... status."""
    rows = [r for r in _rows(db, scale, brand, mark)
            if r["series"] == series_name and (not subseries_name or r["subseries"] == subseries_name)]
    rows.sort(key=lambda r: (r["year_label"] or "", str(r["model"] or ""), r["mpn"] or ""))
    avail = _availability(db, {r["mpn"] for r in rows})
    for r in rows:
        r["status"] = avail.get(r["mpn"], "N/A")
    return rows


def _sections(d, p):
    """Fact sheet as generic [{title, rows}] so the UI needs no product-specific layout."""
    secs = [
        {"title": "Model collection", "rows": [["Brand", p["brand"]], ["Scale", p["scale"]],
                                                ["Series", p["series"]], ["Subseries", p["subseries"]]]},
        {"title": "Brand details", "rows": [["MPN", p["mpn"]], ["MPN Mark", d.get(F["pid"])],
                                             ["Casting name", d.get(F["casting"])]]},
        {"title": "Mark details", "rows": [["Mark", p["mark"]], ["Model", p["model"]], ["Version", p["version"]],
                                           ["Version 2", p["version2"]], ["Version 3", p["version3"]],
                                           ["Body style", p["body_style"]], ["Coach builder", p["coachbuilder"]],
                                           ["Car year", p["year_label"]], ["Color", p["color"]]]},
    ]
    race = [["Race type", d.get("R1")], ["Race name", d.get("R3")], ["Car number", d.get("R5")], ["Race year", d.get("R6")]]
    if any(v for _, v in race):
        secs.append({"title": "Race details", "rows": race})
    return secs


# ───────────────────────── SELL_db ─────────────────────────
# "LOCATED IN" column of SC3. The Specific workbook labels its code TF4; change it here (or SELL_LOCATED_FIELD) if SELL_db names it differently.
SELL_LOCATED = os.getenv("SELL_LOCATED_FIELD", "TF4")
# SHIPPING column = the coverage (Worldwide, Europe...), not the cost: the cost depends on where the visitor is. Set SELL_COVERAGE_FIELD to the field that holds it.
SELL_COVERAGE = os.getenv("SELL_COVERAGE_FIELD", "SC4")  # SC4 = Shipping in the SELL_db schema
ONE_PER_SELLER = os.getenv("ONE_PER_SELLER", "1") != "0"  # a seller that lists the model in several eBay sites appears once (cheapest), as in the demo
_TODAY = {"$regex": "^today$", "$options": "i"}  # PR1 = the run's own search ("TODAY"); older labels are history


def _current(db, mpns):
    """{B1: [listing docs]}: the Approved listings of each product's LATEST search run.
    SELL_db keeps every run, so older runs are history (used for trending), never shown as current."""
    mpns = [m for m in mpns if m]
    if not mpns:
        return {}
    latest = {}
    for d in _s(db).find({"B1": {"$in": mpns}, "PR1": _TODAY}, {"B1": 1, "_search_run_id": 1, "_search_run_timestamp": 1}):
        ts = d.get("_search_run_timestamp") or ""
        if d["B1"] not in latest or ts > latest[d["B1"]][0]:
            latest[d["B1"]] = (ts, d.get("_search_run_id"))
    if not latest:
        return {}
    rids = list({rid for _, rid in latest.values()})
    out = {}
    for d in _s(db).find({"B1": {"$in": list(latest)}, "_status": "Approved", "PR1": _TODAY, "_search_run_id": {"$in": rids}}):
        if d.get("_search_run_id") == latest[d["B1"]][1]:
            out.setdefault(d["B1"], []).append(d)
    return {b1: _one_per_listing(docs) for b1, docs in out.items()}


def _one_per_listing(docs):
    """A search run can find the same eBay item several times (only the tracking part of the link differs).
    One row per listing: the item number (SC2), else seller + price + link without its query string."""
    seen, out = set(), []
    for d in docs:
        key = d.get("SC2") or (d.get("SC3"), d.get("PR5"), (d.get("SC1") or "").split("?")[0])
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


_RANK = ["GO", "PRE-ORDER", "ENDED", "STOCK OUT", "N/A"]  # Sir 261020: the model shows the first one it has
_CARD_STATUS = {"ACTIVE": "GO", "PRE-ORDER": "PRE-ORDER", "STOCK OUT": "STOCK OUT", "ENDED": "ENDED"}


def _availability(db, mpns):
    """{B1: GO | PRE-ORDER | STOCK OUT | ENDED | N/A} for the model list."""
    out = {}
    for b1, docs in _current(db, mpns).items():
        got = {_CARD_STATUS.get((d.get("PR3") or "").upper(), "N/A") for d in docs}
        out[b1] = min(got, key=_RANK.index)
    return out


def _returns(v):
    m = re.match(r"^\s*(\d+)\s*calendar_day", str(v or ""))
    return f"{m.group(1)} days" if m else (v or None)


def _seller_out(d):
    live = (d.get("PR3") or "").upper() == "ACTIVE"
    return {"id": str(d["_id"]), "name": d.get("SC3"), "located_in": d.get(SELL_LOCATED) or None, "checked_at": str(d.get("_search_run_timestamp") or "") or None, "shipping": (d.get(SELL_COVERAGE) or None) if SELL_COVERAGE else None, "shipping_cost": d.get("SC4") or None, "channel": d.get("SC5"),
            "condition": d.get("SC6"), "returns": _returns(d.get("SC8")), "price_label": d.get("PR4"),
            "price_usd": _num(d.get("PR5")), "status": "available" if live else "unavailable",
            "status_label": d.get("PR3"), "source": d.get("_source") or None, "channel": d.get("SC5") or "ebay",
            # the page of a seller that is not "Get" is shown as a link (Sir 261102: every row opens the exact page that was read); "Get" goes through /api/go (the click is recorded)
            **({"url": d["SC1"]} if not live and str(d.get("SC1") or "").startswith(("http://", "https://")) else {})}


def _product_mpn(db, product_id):
    d = _p(db).find_one({F["pid"]: product_id}, {"_id": 0, F["mpn"]: 1})
    return d.get(F["mpn"]) if d else None


def sellers(db, product_id):
    """SC3 · Sellers (SELL_db): the current Approved listings. Available first, cheapest first."""
    b1 = _product_mpn(db, product_id)
    rows = [_seller_out(d) for d in _current(db, [b1]).get(b1, [])]
    rank = lambda x: _RANK.index(_CARD_STATUS.get((x["status_label"] or "").upper(), "N/A"))
    rows.sort(key=lambda x: (rank(x), x["price_usd"] is None, x["price_usd"] or 0))  # Sir 261020/261102: Get, Pre-order, Ended, Stock out, Not available; the cheapest first
    if not ONE_PER_SELLER:
        return rows
    seen, kept = set(), []
    for x in rows:
        if (x["status_label"] or "").upper() == "ACTIVE":
            if x["name"] in seen:
                continue
            seen.add(x["name"])
        kept.append(x)
    return kept


def _trending(db, b1):
    """Average US$ price per search date, from the full SELL_db history. [] unless there are 2+ dates."""
    by_date = {}
    for d in _s(db).find({"B1": b1, "_status": "Approved", "PR3": "ACTIVE"}, {"PR2": 1, "PR5": 1}):
        if _num(d.get("PR5")) is not None and d.get("PR2"):
            by_date.setdefault(str(d["PR2"]), []).append(_num(d["PR5"]))
    pts = [(f"20{k[:2]}-{k[2:4]}-{k[4:6]}" if re.fullmatch(r"\d{6}", k) else k, round(sum(v) / len(v), 2))
           for k, v in sorted(by_date.items(), reverse=True)]
    return [list(p) for p in pts[:6]] if len(pts) >= 2 else []


def listing(db, listing_id):
    """One Approved listing, for the "Get it" redirect. None if unknown."""
    try:
        return _s(db).find_one({"_id": ObjectId(listing_id), "_status": "Approved"})
    except Exception:
        return None


def product(db, product_id):
    """One model with fact sheet, price summary, trending and breadcrumb trail; None if unknown."""
    d = _p(db).find_one({F["pid"]: product_id}, _PROJ)
    if not d:
        return None
    p = _norm(d)
    live = [s for s in sellers(db, product_id) if s["status"] == "available"]
    usd = [s["price_usd"] for s in live if s["price_usd"] is not None]
    p["prices"] = {"sellers": len({s["name"] for s in live}), "min": min(usd, default=None),
                   "avg": round(sum(usd) / len(usd), 2) if usd else None, "max": max(usd, default=None)}
    p["best"] = ({k: live[0][k] for k in ("id", "name", "channel", "price_usd")} if live and live[0]["price_usd"] is not None else None)
    p["trending"] = _trending(db, p["mpn"])
    p["sections"] = _sections(d, p)
    sub = p["subseries"] if _uses_subseries(_rows(db, p["scale"], p["brand"], p["mark"])) else None
    p["trail"] = {"scale": p["scale"], "brand": p["brand"], "mark": p["mark"], "series": p["series"],
                  "subseries": sub, "model": p["title"]}
    return p


def click_doc(l):
    """What we remember about a "Get it" click (SC7 = Seller Selected)."""
    return {"listing_id": str(l["_id"]), "B1": l.get("B1"), "seller": l.get("SC3"), "channel": l.get("SC5"),
            "price_usd": _num(l.get("PR5")), "search_run_id": l.get("_search_run_id"),
            "clicked_at": datetime.now(timezone.utc)}