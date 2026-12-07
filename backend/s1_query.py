"""MODid S1 QUERY (workbook 260917): finds the sellers of ONE model and shows every step.
  python s1_query.py rebuild --mpn MX50604-151 --from-static [--update-demo] -> re-processes the saved run without calling eBay
  python s1_query.py index-demo   -> lets the demo find any model by its MPN
  python s1_query.py check --mpn MX50604-151 --item 206635949047 --from-static -> is this listing in our results, and does it pass?
  python s1_query.py demo-sample          -> writes the EXAMPLE run of the demo model (no network needed)
  python s1_query.py queries --mpn MX50604-151 --from-static   -> shows the 12 search texts (no network)
  python s1_query.py run --mpn MX50604-151 --from-static [--stop-early] [--update-demo] [--sellers-to-demo] -> real run in the eBay Browse API
  python s1_query.py find --text "MX50604-151" --item 800764869233 --markets US,ES -> does this search text return this listing, in which eBay site and at what place (diagnosis)
  python s1_query.py read --mpn MX50604-151 --from-static -> reads the store pages found by tinyfish/google (TinyFish Fetch, free) and says the status of each: GO, STOCK OUT, PRE-ORDER, NOT AVAILABLE, with the price and the phrase that decided it; compares with Sir's statuses; --show selectionrs,alpimodel prints the text that was read of those stores
  python s1_query.py merge [--mpn MX50604-151 | --mark Ferrari] -> ONE Sellers list per model in the demo: eBay API + the stores read (s1_runs/read: TinyFish, Firecrawl, DataForSEO finds), every status; no eBay calls
  (read also reads the eBay listings that TinyFish/DataForSEO found, by their item number, with the eBay keys: Stock out, Ended (eBay no longer finds it), Pre-order; --no-ebay skips it)
  python s1_query.py tinyfish --mpn MX50604-152 --from-static -> two broad searches of one model through TinyFish (free; needs TINYFISH_API_KEY; TINYFISH_PER_MIN sets the pace), compared with Sir's own Google list
  python s1_query.py google --mpn MX50604-152 --from-static [--depth 20] -> the Google results of one model through DataForSEO (needs DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD; DATAFORSEO_SANDBOX=1 = free test with sample data), compared with Sir's own list
  python s1_query.py valid MX50604-171 -> the listings that passed for one model (title, seller, site, price) to check them by eye; no eBay calls
  python s1_query.py links MX50604-152 MX50604-171 -> the exact demo addresses of those models (card, sellers, S1 page)
  python s1_query.py rebuild-all --mark Ferrari -> the saved searches of every model filtered again with the current rules (no eBay calls, sellers saved in the demo)
  python s1_query.py b20 MX50604-152 -> the eBay numbers for B20 (Sir 261103: every different seller; if a seller has several listings, its 3 cheapest); no eBay calls
  python s1_query.py summary --mark Ferrari -> how many valid sellers each model has (from the saved runs; no eBay calls)
  python s1_query.py run-all --mark Ferrari [--dry-run] [--limit 20] [--redo] -> real run of EVERY model of the mark in the demo data (saves the sellers in the demo; a model already run is skipped, so it can be continued tomorrow)
Env for `run`: EBAY_APP_ID (Client ID), EBAY_CERT_ID (Client Secret) of the PRODUCTION keyset, and MONGO_URL unless --from-static (never in a file).  The run is saved as s1_runs/<MPN>.json, which the site shows at /s1/<product id>.
The eBay client has NOT been tested against eBay yet (no keys here); eBay Menu and Google are not built yet."""
import argparse
import base64
import collections
import json
import os
import re
import time
import unicodedata
import urllib.error
import uuid
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

S1_DIR = Path(os.getenv("S1_DIR", Path(__file__).resolve().parent / "s1_runs"))

# Key columns of the QUERY sheet (code in PROD_db)
KEYS = {"mpn": ("MPN", "B1"), "scale": ("Scale", "N1"), "brand": ("Brand", "N2"), "mark": ("Mark", "M1"), "model": ("Model", "M8"),
        "version": ("Version", "M9"), "body_style": ("Body style", "M19"), "year": ("Year", "M23"), "color": ("Color", "B10")}
# Which keys each QUERY uses (rows of the sheet: yes marks)
QUERIES = {
    "A": ["mpn", "scale"], "B": ["mpn", "brand"], "C": ["mpn", "scale", "brand"],
    "D": ["mpn", "scale", "brand", "mark"], "E": ["mpn", "scale", "brand", "mark", "model"],
    "F": ["mpn", "scale", "brand", "mark", "model", "version"], "G": ["mpn", "scale", "brand", "mark", "model", "version", "body_style"],
    "H": ["mpn", "scale", "brand", "mark", "model", "version", "body_style", "year"],
    "I": ["mpn", "scale", "brand", "mark", "model", "version", "body_style", "year", "color"],
    "J": ["mark", "model", "version"], "K": ["mark", "model", "version", "body_style"], "L": ["scale", "mark", "model", "version"],
}
SOURCES = [("eBay API", True), ("eBay Menu", True), ("Web API", False), ("Web Menu", False), ("Google", False), ("Other", False)]
SOURCES_4 = ["eBay API", "DataForSEO", "TinyFish", "Firecrawl"]  # Sir 261102: the four sources of the sellers
STATUS_ORDER = ["ACTIVE", "GO", "PRE-ORDER", "ENDED", "STOCK OUT", "NOT AVAILABLE"]  # same order as C20 in card_web_queries._RANK (ACTIVE = GO); change here if Sir wants another order



def value(model, key):
    return str(model.get("year_label") if key == "year" else model.get(key) or "").strip()


def send_text(text, exact):
    """The text sent to eBay: with exact, each word is in quotes (no keyword expansion), like the operators of the eBay search."""
    return " ".join(f'"{w}"' for w in text.split()) if exact else text


def query_text(model, keys):
    return " ".join(v for v in (value(model, k) for k in keys) if v)


def _toks(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()  # Coupé = Coupe
    return set(re.findall(r"[a-z0-9]+", s.lower()))


CODE = re.compile(r"\bMX[A-Z]?\d*604[-\s]?\d{3}\b", re.I)  # a Matrix code written in a listing: MX50604-152, MXR40604-033, MXL0604-052


def _flat(x):
    return re.sub(r"[^A-Z0-9]", "", str(x).upper())


_COLORS_EN = {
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


def check(model, title, extra=""):
    """The 'FACTS TO VALIDATE' columns: 9 parameters in the casting name, % match, Brand?, Code?, Color?, Scale?, Logic OK?, Product OK?."""
    title = f"{title} {extra}".strip()  # extra = the MPN / color / scale written in the listing details
    title = re.sub(r"(1\s*[:/]\s*\d{2})(?=[A-Za-z])", r"\1 ", title)  # "1/18MATRIX" -> "1/18 MATRIX"
    title = _add_colors_en(title)  # gelb = yellow, noire = black ...
    t, flat = _toks(title), re.sub(r"[^A-Z0-9]", "", title.upper())
    has = lambda key: _toks(value(model, key)) <= t if value(model, key) else None
    found = {
        "scale": bool(re.search(r"1\s*[:/]\s*43", title)) if value(model, "scale") == "1:43" else has("scale"),
        "brand": has("brand"), "code": re.sub(r"[^A-Z0-9]", "", value(model, "mpn").upper()) in flat if value(model, "mpn") else None,
        "mark": has("mark"), "model": has("model"), "version": has("version"), "type": has("body_style"), "year": has("year"), "color": has("color") or (bool(value(model, "color")) and "".join(sorted(_toks(value(model, "color")))) != "" and any(re.sub(r"[^A-Z0-9]", "", value(model, "color").upper()) in flat for _ in [0])),  # "REDBLACK" written together (arcadiamodellismo)
    }
    mpn_digits = re.sub(r"\D", "", value(model, "mpn") or "")
    if found["code"] is False and len(mpn_digits) >= 7 and found["brand"] and re.search(r"(?<!\d)" + mpn_digits[:-3] + r"[-\s]?" + mpn_digits[-3:] + r"(?!\d)", title):
        found["code"] = True  # the code written without the "MX" and the hyphen ("Matrix 40604101"): very common (Sir 261112). The brand must be there too.
    if not value(model, "color"):
        found["color"] = None  # the model has no color in PROD_db (e.g. "Xxx-Xxx"): it does not count (it must not lower the % match)
    total = sum(v is not None for v in found.values())
    got = sum(bool(v) for v in found.values())
    pct = got / total if total else 0
    exact = bool(found["code"]) and bool(found["brand"]) and bool(found["scale"])
    need = 0.50 if exact else 0.75  # Sir 261112: a listing with the exact code, the brand and the scale is accepted from 50% (the code is unique); the others need 75%
    logic = (bool(found["brand"]) or bool(found["code"])) and (bool(found["code"]) or bool(found["color"])) and (bool(found["scale"]) or bool(found["code"]))  # Sir 261105: (Brand OR MPN) AND (MPN OR Color) AND Scale; Scale only when the MPN is not in the title (vendiloshop_it, model_marris listings have the MPN and no "1/43")
    own, written = _flat(value(model, "mpn")), {_flat(c) for c in CODE.findall(title)}
    other = sorted(written - {own}) if own and own not in written else []  # the listing names ANOTHER model's code (e.g. the Red -152 for the Yellow/Black -151)
    want, said = set(re.findall(r"19\d{2}", value(model, "year"))), set(re.findall(r"\b(19\d{2})\b", title))
    year_clash = bool(not found["code"] and want and said and not (want & said))  # no code to prove it and the listing is of another year (the 1952 Red/Black for the 1953 models)
    return {"total": total, "found": got, "pct": round(pct * 100), "pct_ok": pct >= need, "brand": bool(found["brand"]), "code": bool(found["code"]),
            "color": bool(found["color"]), "scale": bool(found["scale"]), "logic_ok": logic, "other_code": other, "year_clash": year_clash,
            "product_ok": pct >= need and logic and not other and not year_clash}


def listing_status(c):
    """Status of a listing that was found now: PRE-ORDER (the title says so), STOCK OUT (eBay: out of stock), else ACTIVE (= with stock = GO).
    ENDED is not read from eBay: a listing seen in the previous search and not found now is marked ENDED (see snapshot_history)."""
    if re.search(r"pre[- ]?order", c["title"], re.I):
        return "PRE-ORDER"
    if (c.get("details") or {}).get("availability") == "OUT_OF_STOCK":
        return "STOCK OUT"
    return "ACTIVE"


def details_text(d):
    return " ".join(str(v) for v in ((d or {}).get(k) for k in ("mpn", "color", "scale")) if v)


def registers(cands):
    """PRICE REGISTER and SELLER CATALOG rows of the listings that passed (Product OK). No trending facts (Sir 261020)."""
    ok = [c for c in cands if c["checks"]["product_ok"]]
    d = lambda c, k: (c.get("details") or {}).get(k)
    return {
        "price": [{"time_line": "TODAY", "search_date": date.today().isoformat(), "status": c["status"], "original": money(c["price"], c["currency"]), "usd": c.get("price_usd")} for c in ok],
        "sellers": [{"link": c["url"], "item": c["item"], "seller": c["seller"], "shipping": c.get("shipping"), "located_in": c.get("location"), "coverage": d(c, "coverage"),
                     "returns": d(c, "returns"), "point_of_sale": "ebay", "condition": c.get("condition"), "status": c["status"]} for c in ok],
    }


_RATES = None


def to_usd(value, currency):
    """Approximate US$ of a price in another currency (daily ECB rates from frankfurter.dev, fetched once). None if the rate cannot be read."""
    global _RATES
    if _RATES is None:
        _RATES = {}
        for url in ("https://api.frankfurter.dev/v1/latest?base=USD", "https://api.frankfurter.app/latest?from=USD"):
            try:
                _RATES = json.load(urllib.request.urlopen(url, timeout=15))["rates"]
                break
            except Exception:
                continue
        if not _RATES:
            print("   (the exchange rates could not be read: the prices in other currencies stay without US$)")
    rate = _RATES.get(str(currency).upper())
    try:
        return round(float(value) / rate, 2) if rate else None
    except (TypeError, ValueError):
        return None


def build_run(model, per_query, example, exact=False, markets=None):
    """per_query: {letter: [candidate, ...]}; queries not in it were not run. A listing found by several queries is kept once."""
    cands, runs, seen, raw = [], [], {}, 0
    for letter, keys in QUERIES.items():
        got = per_query.get(letter)
        text = send_text(query_text(model, keys), exact)
        runs.append({"query": letter, "keys": keys, "text": text, "run": got is not None, "results": len(got) if got is not None else 0,
                     "url": "https://www.ebay.com/sch/i.html?_nkw=" + urllib.parse.quote_plus(text)})
        for pos, c in enumerate(got or [], 1):  # pos = the place of the result in this query (eBay order)
            raw += 1
            if c.get("price_usd") is None and c.get("price") and c.get("currency") and c["currency"] != "USD":
                c["price_usd"] = to_usd(c["price"], c["currency"])
            key = c.get("item") or c.get("url") or c["title"]
            if key in seen:
                seen[key]["also"].append(letter)
                seen[key]["ranks"][letter] = pos
                continue
            chk = check(model, c["title"], details_text(c.get("details")))
            chk["via_details"] = bool(chk["product_ok"] and c.get("details") and not check(model, c["title"])["product_ok"])
            seen[key] = {**c, "query": letter, "also": [], "ranks": {letter: pos}, "checks": chk, "status": listing_status(c)}
            cands.append(seen[key])
    cands.sort(key=lambda c: (not c["checks"]["product_ok"], -c["checks"]["pct"]))  # valid first, then the best match
    stats = {"results": raw, "unique": len(cands), "valid": sum(c["checks"]["product_ok"] for c in cands)}
    return {"example": example, "exact": exact, "markets": list(markets or MARKETS), "pid": model.get("id"), "generated_at": date.today().isoformat(), "mpn": model["mpn"], "model": {k: value(model, k) for k in KEYS},
            "key_labels": {k: v[0] for k, v in KEYS.items()}, "sources": [{"name": n, "used": u} for n, u in SOURCES],
            "runs": runs, "stats": stats, "candidates": cands, "registers": registers(cands)}


STATIC = Path(__file__).resolve().parent.parent / "src/data/static.json"


ONE_PER_SELLER = os.getenv("ONE_PER_SELLER", "1") != "0"


_CUR = {"€": "EUR", "$": "USD", "US$": "USD", "£": "GBP", "¥": "JPY", "円": "JPY", "zł": "PLN", "zl": "PLN", "₽": "RUB", "руб": "RUB"}


def money(value, cur):
    """American digital system (Sir 261104): "," for thousands, "." for decimals: 1,261.52 CLP."""
    try:
        return f"{float(value):,.2f} {cur}".strip()
    except (TypeError, ValueError):
        return f"{value} {cur}".strip()


VAT_RATES = {"IT": 22, "DE": 19, "FR": 20, "ES": 21, "NL": 21, "BE": 21, "AT": 20, "PT": 23, "IE": 23, "PL": 23, "GB": 20, "SE": 25, "DK": 25, "FI": 25.5, "CZ": 21}  # standard VAT of each country: CHECK them before relying on the prices
STORE_COUNTRY = {"modellinoshop.it": "IT", "vendiloshop.it": "IT", "baloccomodel.com": "IT", "alpimodel.com": "IT", "modelpa.it": "IT", "mondomodelcars.it": "IT",
                 "hypermodelcar.com": "IT", "carmodel.com": "IT", "modelmarris.com": "IT", "modelemetalowe.eu": "PL", "touring-modelcars.com": "DE", "selectionrs.com": "FR", "empik.com": "PL"}
VAT_STRIP = False  # Sir 261104: "Let us use the PUBLICATION price for all websites. Otherwise it is too complicated to determine if the price includes its VAT" (explained in the MODid Disclaimer 261104). True = remove the VAT as I did before.
VAT_ASSUME_INCLUDED = True  # a store of the EU that does not say anything: by law its consumer price includes the VAT (modellinoshop 109.65 = vendiloshop 109.65 TTC). CONFIRM with Sir; False = only the prices that say it
VAT_ALREADY_EXCLUDED = ("selectionrs.",)  # shows the price without VAT to a visitor from outside the EU (EUR 89.95 for Sir, EUR 74.96 for our reader)
_TLD_COUNTRY = {"it": "IT", "de": "DE", "fr": "FR", "es": "ES", "nl": "NL", "be": "BE", "at": "AT", "pt": "PT", "ie": "IE", "pl": "PL", "uk": "GB", "se": "SE", "dk": "DK", "fi": "FI", "cz": "CZ"}
_VAT_IN = ("ttc", "tax included", "taxes included", "tax incl", "iva inclusa", "iva incl", "iva compresa", "iva incluido", "incl. vat", "incl vat", "inc. vat", "vat included",
           "inkl. mwst", "inkl. ust", "mwst. inkl", "incl. btw", "btw incl", "tva incluse", "tva comprise", "z vat", "brutto", "gross price")
_VAT_EX = ("excl. vat", "excl vat", "ex vat", "ex. vat", "vat excluded", "tax excluded", "excl. tax", "iva esclusa", "senza iva", "hors taxe", "(ht)", " ht ", "ohne mwst", "zzgl. mwst", "excl. btw", "netto")


def vat_net(price, win, dom):
    """Sir 261104: "No taxes. Prices without taxes." A store price that SAYS it includes the VAT (TTC, Tax included, IVA inclusa ...) is shown without it, with the VAT of the country of the store.
    A price that says it is without VAT stays. A price that says nothing stays too (VAT not stated: a store sees a visitor from outside the EU without VAT, and some stores show it with). -> (price, note)"""
    value, cur = parse_price(price)
    if value is None:
        return price, ""
    if not VAT_STRIP:
        return money(value, cur), ""  # the price as the page publishes it
    low = " " + " ".join((win or "").lower().split()) + " "
    if any(x in low for x in _VAT_EX):
        return money(value, cur), "VAT: the page says it is without VAT"
    if any(x in low for x in _VAT_IN):
        host = dom.lower().replace("www.", "")
        country = STORE_COUNTRY.get(host) or _TLD_COUNTRY.get(host.rsplit(".", 1)[-1])
        if cur == "PLN" and not country:
            country = "PL"
        rate = VAT_RATES.get(country)
        if rate:
            return money(value / (1 + rate / 100), cur), f"VAT {rate}% ({country}) removed from {money(value, cur)}"
        return money(value, cur), "VAT: included, but the country of the store is not known: NOT removed"
    host = dom.lower().replace("www.", "")
    country = STORE_COUNTRY.get(host) or _TLD_COUNTRY.get(host.rsplit(".", 1)[-1])
    if VAT_ASSUME_INCLUDED and country in VAT_RATES and cur != "USD" and not any(x in host for x in VAT_ALREADY_EXCLUDED):
        rate = VAT_RATES[country]
        return money(value / (1 + rate / 100), cur), f"VAT {rate}% ({country}) removed from {money(value, cur)}: not stated, assumed included (EU store)"
    return money(value, cur), "VAT: not stated" + (" (already without VAT for visitors outside the EU)" if any(x in host for x in VAT_ALREADY_EXCLUDED) else "")


def parse_price(text):
    """(number, currency) of a price written in a store page: "€119.39", "125,80 €", "$1,116.00". (None, None) if it cannot be read."""
    text = text or ""
    cur = re.search(r"US\$|€|\$|£|¥|円|CHF|PLN|EUR|USD|GBP|zł|zl|руб|₽", text)
    num = re.search(r"\d[\d.,]*", text.replace("\u00a0", " "))
    if not cur or not num:
        return None, None
    n = num.group(0).rstrip(".,")
    if "." in n and "," in n:  # the last separator is the decimal one
        dec = "." if n.rfind(".") > n.rfind(",") else ","
        n = n.replace("," if dec == "." else ".", "").replace(dec, ".")
    elif "," in n or "." in n:
        sep = "," if "," in n else "."
        head, _, tail = n.rpartition(sep)
        if n.count(sep) > 1 or (len(tail) == 3 and head not in ("", "0")):
            n = n.replace(sep, "")  # thousands separator
        else:
            n = head + "." + tail
    try:
        c = cur.group(0)
        return float(n), _CUR.get(c, c)
    except ValueError:
        return None, None


def _rank(label):
    label = str(label or "").upper()
    return STATUS_ORDER.index(label) if label in STATUS_ORDER else len(STATUS_ORDER)


def store_sellers(mpn):
    """The stores (not eBay) that the page reading (s1_runs/read/<MPN>.json) gave a status: GO, STOCK OUT, PRE-ORDER, NOT AVAILABLE.
    The pages that are not a store, not the model, a listing page or not read are left out (they are not sellers). One row per store."""
    f = S1_DIR / "read" / f"{mpn}.json"
    if not f.is_file():
        return []
    data = json.load(open(f, encoding="utf-8"))
    best = {}
    for r in data.get("rows") or []:
        is_ebay = r.get("via") == "ebay"
        if r.get("status") not in ("GO", "STOCK OUT", "PRE-ORDER", "NOT AVAILABLE", "ENDED") or ("ebay." in r.get("domain", "") and not is_ebay):
            continue
        key = ("item", r["item"]) if is_ebay else r["domain"]  # a store appears once; an eBay listing is one seller row by its item number
        if key not in best or _rank(r["status"]) < _rank(best[key]["status"]):
            best[key] = r
    out = []
    for key, r in best.items():
        dom, is_ebay = r["domain"], r.get("via") == "ebay"
        value_, cur = parse_price(r.get("price"))
        usd = None if value_ is None else (round(value_, 2) if cur == "USD" else to_usd(value_, cur))
        go = r["status"] == "GO"
        via = "eBay API (item)" if is_ebay else "Firecrawl" if r.get("via") == "firecrawl" else ("DataForSEO" if r.get("found_in") == "google" else "TinyFish")
        out.append({"id": ("ebay_" + r["item"]) if is_ebay else "web_" + re.sub(r"[^a-z0-9]+", "_", dom.lower()).strip("_"),
                    "name": (r.get("seller") or f'eBay item {r["item"]}') if is_ebay else dom, "located_in": r.get("located_in") if is_ebay else None, "checked_at": data.get("date"),
                    "shipping": r.get("coverage") if is_ebay else None, "shipping_cost": None, "channel": "ebay" if is_ebay else "web store", "condition": None,
                    "returns": r.get("returns") if is_ebay else None, "price_label": (money(value_, cur) if value_ is not None else (r.get("price") or None)), "price_usd": usd, "status": "available" if go else "unavailable",
                    "status_label": ("ACTIVE" if go else r["status"]) if is_ebay else r["status"], "url": r["url"], "source": via, "item": r.get("item")})
    return out


def sellers_for_demo(run, mpn=None):
    """The sellers card (SC3) of the demo: ONE list with the three kinds of source of the model, each with its status.
    eBay API: the listings of the latest search (ACTIVE, and ENDED = was in the search before and is not now). Stores: the pages read (TinyFish, Firecrawl, DataForSEO finds).
    Order = C20: GO, Pre-order, Ended, Stock out, Not available; inside each status the cheapest first."""
    out = []
    if run and run.get("history"):
        out = [{"id": str(l["item"]).replace("|", "_"), "name": l["seller"], "located_in": l.get("located_in"), "checked_at": run["generated_at"],
                "shipping": l.get("coverage"), "shipping_cost": None, "channel": "ebay", "condition": None, "returns": l.get("returns"),
                "price_label": l["original"], "price_usd": l.get("usd"), "status": "available" if l["status"] == "ACTIVE" else "unavailable",
                "status_label": l["status"], "url": l["url"], "source": "eBay API"} for l in run["history"][-1]["listings"] if l["status"] not in ("ENDED", "NOT SEEN")]  # not seen now is not a status: the item number reading decides
    have = {str(x["id"]).split("_")[1] for x in out if "_" in str(x["id"])}  # item numbers of the eBay search (id = v1_<item>_0)
    out += [x for x in store_sellers(mpn or run["mpn"]) if not (x.get("item") and x["item"] in have)]
    out.sort(key=lambda x: (_rank(x["status_label"]), x["price_usd"] is None, x["price_usd"] or 0))
    if not ONE_PER_SELLER:
        return out
    seen, kept = set(), []
    for x in out:  # a seller that lists the same model in several eBay sites appears once with its cheapest listing (ONE_PER_SELLER=0 shows all)
        if x["status_label"] == "ACTIVE":
            if x["name"] in seen:
                continue
            seen.add(x["name"])
        kept.append(x)
    return kept


def attach_stores(run):
    """Puts in the run what the S1 page shows of the other sources: the stores read and which of the four sources were used."""
    mpn = run["mpn"]
    f = S1_DIR / "read" / f"{mpn}.json"
    read = json.load(open(f, encoding="utf-8")) if f.is_file() else {}
    rows = read.get("rows") or []
    run["stores"] = {"date": read.get("date"), "rows": [{k: r.get(k) for k in ("domain", "url", "status", "price", "evidence", "via", "found_in", "sir", "seller", "item")} for r in rows]} if rows else None
    used = {"eBay API": not run.get("example"), "DataForSEO": (S1_DIR / "google" / f"{mpn}.json").is_file(),
            "TinyFish": (S1_DIR / "tinyfish" / f"{mpn}.json").is_file(), "Firecrawl": any(r.get("via") == "firecrawl" for r in rows)}
    run["sources"] = [{"name": n, "used": used[n]} for n in SOURCES_4]
    return run


def put_sellers(d, pid, run, mpn=None):
    """Writes the sellers of a model (and the price summary of its card) in the demo data d."""
    lst = sellers_for_demo(run, mpn)
    d[f"/api/products/{pid}/sellers"] = lst
    prices = [x["price_usd"] for x in lst if x["price_usd"] is not None and x["status"] == "available"] or [x["price_usd"] for x in lst if x["price_usd"] is not None]
    if "prices" in d.get(f"/api/products/{pid}", {}):
        d[f"/api/products/{pid}"]["prices"].update(sellers=len(lst), min=min(prices, default=None), max=max(prices, default=None),
                                                   avg=round(sum(prices) / len(prices), 2) if prices else None)
    sync_model_status(d, pid, lst)
    return lst


_LIST_STATUS = {"ACTIVE": "GO", "GO": "GO", "PRE-ORDER": "PRE-ORDER", "ENDED": "ENDED", "STOCK OUT": "STOCK OUT"}
_LIST_RANK = ["GO", "PRE-ORDER", "ENDED", "STOCK OUT", "N/A"]


def sync_model_status(d, pid, lst):
    """The model list (C20, /api/models) must say the same as the Sellers card (SC3): a seller with stock (the Get button) = GO,
    else the first status it has in the order GO, Pre-order, Ended, Stock out, Not available. Without this, the list kept the old "N/A"
    while the Sellers card already showed a Get."""
    if any(x.get("status") == "available" for x in lst):
        best = "GO"
    else:
        got = {_LIST_STATUS.get(str(x.get("status_label") or "").upper(), "N/A") for x in lst} or {"N/A"}
        best = min(got, key=_LIST_RANK.index)
    n = 0
    for k, v in d.items():
        if k.startswith("/api/models") and isinstance(v, list):
            for m in v:
                if isinstance(m, dict) and m.get("id") == pid and m.get("status") != best:
                    m["status"] = best; n += 1
    return n


def sync_all_model_status(path=None):
    """One-off / any time: puts the model list status of the whole demo in line with its Sellers cards (no network)."""
    path = path or STATIC
    d = json.load(open(path, encoding="utf-8"))
    ids = {m["id"] for k, v in d.items() if k.startswith("/api/models") and isinstance(v, list) for m in v if isinstance(m, dict) and m.get("id")}
    changed = 0
    for pid in sorted(ids):
        changed += sync_model_status(d, pid, d.get(f"/api/products/{pid}/sellers") or [])
    json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(ids)} models checked, {changed} list statuses fixed in {path}")


def merge_demo(mpns):
    """No eBay calls: for every model, the saved eBay run + the stores read -> ONE Sellers list in the demo (and the stores in its S1 page)."""
    d = json.load(open(STATIC, encoding="utf-8"))
    ids = {v["mpn"]: v["id"] for k, v in d.items() if k.startswith("/api/products/") and not k.endswith("/sellers") and "by-mpn" not in k and isinstance(v, dict) and v.get("mpn")}
    done = 0
    for mpn in mpns:
        f = S1_DIR / f"{mpn}.json"
        run = json.load(open(f, encoding="utf-8")) if f.is_file() else None
        if run is None and not (S1_DIR / "read" / f"{mpn}.json").is_file():
            continue
        pid = (run or {}).get("pid") or ids.get(mpn)
        if not pid:
            print(f"  {mpn}: not in the demo data, skipped")
            continue
        if run:
            attach_stores(run)
            json.dump(run, open(f, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
            d[f"/api/s1/{pid}"] = run
        lst = put_sellers(d, pid, run, mpn)
        count = {}
        for x in lst:
            count[x["status_label"]] = count.get(x["status_label"], 0) + 1
        print(f"  {mpn}: {len(lst)} sellers  " + ", ".join(f"{k} {v}" for k, v in sorted(count.items(), key=lambda kv: _rank(kv[0]))) + ("" if run else "  (stores only: no eBay run yet)"))
        done += 1
    json.dump(d, open(STATIC, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{done} models merged in the demo data.")


def snapshot_history(run, add, refresh=False):
    """The run with its history (every search of this MPN, newest last). add = this is a new search: a listing of the previous one that is not
    found now is added once as ENDED. Example runs keep no history file."""
    f = S1_DIR / f'{run["mpn"]}.history.json'
    hist = json.load(open(f, encoding="utf-8")) if (f.is_file() and not run["example"]) else []
    cur = [{"item": c["item"], "seller": c["seller"], "url": c["url"], "original": money(c["price"], c["currency"]), "usd": c.get("price_usd"), "status": c["status"],
            "located_in": c.get("location"), "coverage": (c.get("details") or {}).get("coverage"), "returns": (c.get("details") or {}).get("returns")}
           for c in run["candidates"] if c["checks"]["product_ok"]]
    if refresh and hist:  # the same search filtered again: the latest snapshot is replaced, nothing new is added
        now = {c["item"] for c in cur}
        hist[-1]["listings"] = cur + [l for l in hist[-1]["listings"] if l["status"] in ("ENDED", "NOT SEEN") and l["item"] not in now]
        if not run["example"]:
            json.dump(hist[-60:], open(f, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    elif add or not hist:
        now = {c["item"] for c in cur}
        ended = [{**l, "status": "NOT SEEN"} for l in (hist[-1]["listings"] if hist else []) if l["status"] not in ("ENDED", "NOT SEEN") and l["item"] not in now]  # NOT ended: only the eBay item number tells (Sir 261102: 257290856210 is still for sale)
        hist.append({"searched_at": datetime.now().isoformat(timespec="seconds"), "listings": cur + ended})
        if not run["example"]:
            json.dump(hist[-60:], open(f, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    run["history"] = hist[-60:]
    return run


def save(run, pid, to_demo=False, sellers=False, add=False, refresh=False):
    """Saves the run for the live site (s1_runs/<MPN>.json) and, with to_demo, in the demo data (with sellers: also its sellers card)."""
    S1_DIR.mkdir(exist_ok=True)
    snapshot_history(run, add, refresh)
    attach_stores(run)
    json.dump(run, open(S1_DIR / f'{run["mpn"]}.json', "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if to_demo:
        d = json.load(open(STATIC, encoding="utf-8")); d[f"/api/s1/{pid}"] = run; _index_mpn(d)
        m = run["model"]; lst = {x["mpn"]: x for x in d.get("/api/s1", [])}
        lst[run["mpn"]] = {"mpn": run["mpn"], "pid": pid, "generated_at": run["generated_at"], "example": run["example"],
                           "label": " ".join(v for v in (m["mark"], m["model"], m["version"], m["body_style"], m["year"], m["color"]) if v)}
        d["/api/s1"] = sorted(lst.values(), key=lambda x: x["mpn"])
        if sellers:
            put_sellers(d, pid, run)
        json.dump(d, open(STATIC, "w", encoding="utf-8"), ensure_ascii=False)


def static_model(mpn):
    """A model from the demo data (no database needed)."""
    d = json.load(open(STATIC, encoding="utf-8"))
    for k, v in d.items():
        if k.startswith("/api/products/") and not k.endswith("/sellers") and isinstance(v, dict) and v.get("mpn") == mpn:
            return v
    raise SystemExit(f"{mpn} is not in the demo data")


def demo_sample():
    d = json.load(open(Path(__file__).resolve().parent.parent / "src/data/static.json", encoding="utf-8"))
    pid = "F4.212.INT.COU.JUA.GHI.1952.Yellow-Black.XXxxx.01-043.M22"
    model, real = d[f"/api/products/{pid}"], d[f"/api/products/{pid}/sellers"][0]
    cands = {"A": [  # 1 = REAL: the listing the SELL_db link opens (title read on eBay); 2 = EXAMPLE
        {"real": True, "title": "1:43 MATRIX Ferrari 212 Inter Coupe Ch.191 Ghia 1952 Red Black MX50604-152 Model", "url": real["url"], "item": "197857218497",
         "seller": real["name"], "price": 105.82, "currency": "USD", "price_usd": 105.82, "shipping": real.get("shipping_cost"), "condition": real["condition"], "location": None},
        {"title": "MATRIX 1:43 Ferrari 212 Inter Coupe Ghia 1952 Yellow Black MX50604-151", "url": "#", "item": "EXAMPLE-1", "seller": "example-seller-a",
         "price": 119.0, "currency": "USD", "price_usd": 119.0, "shipping": "20.00 USD", "condition": "New", "location": "Italy"}],
        "B": [{"title": "1:43 Ferrari 212 Inter Coupe Ghia 1952 Yellow Black die-cast model", "url": "#", "item": "EXAMPLE-2", "seller": "example-seller-b",
               "price": 45.0, "currency": "USD", "price_usd": 45.0, "shipping": "9.00 USD", "condition": "New", "location": "Germany"}],
        "C": [{"title": "Matrix Ferrari 212 Inter Coupe Ghia 1952 Yellow/Black 1:43 resin model", "url": "#", "item": "EXAMPLE-3", "seller": "example-seller-c",
               "price": 131.5, "currency": "USD", "price_usd": 131.5, "shipping": "12.00 USD", "condition": "New", "location": "Spain"}]}
    run = build_run(model, cands, example=True)
    save(run, pid, to_demo=True)
    print("example run written:", model["mpn"], [(c["item"], c["checks"]["product_ok"]) for c in run["candidates"]])


def _need(*names):
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing) + "  (set them in the terminal; never write keys in a file or in the chat)")


def _call(req):
    try:
        return json.load(urllib.request.urlopen(req, timeout=25))
    except urllib.error.HTTPError as e:  # eBay explains the problem in the body
        raise SystemExit(f"eBay answered {e.code}: {e.read().decode('utf-8', 'replace')[:500]}")


def ebay_token():
    _need("EBAY_APP_ID", "EBAY_CERT_ID")
    auth = base64.b64encode(f'{os.environ["EBAY_APP_ID"]}:{os.environ["EBAY_CERT_ID"]}'.encode()).decode()
    req = urllib.request.Request("https://api.ebay.com/identity/v1/oauth2/token", headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
                                 data=urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"}).encode())
    return _call(req)["access_token"]


MARKET_NAMES = {"US": "EBAY_US", "GB": "EBAY_GB", "DE": "EBAY_DE", "FR": "EBAY_FR", "IT": "EBAY_IT", "ES": "EBAY_ES", "AU": "EBAY_AU", "CA": "EBAY_CA",
                "AT": "EBAY_AT", "BE": "EBAY_BE", "CH": "EBAY_CH", "IE": "EBAY_IE", "NL": "EBAY_NL", "PL": "EBAY_PL", "HK": "EBAY_HK", "SG": "EBAY_SG", "MY": "EBAY_MY",
                "IN": "EBAY_IN", "PH": "EBAY_PH", "TH": "EBAY_TH", "TW": "EBAY_TW", "VN": "EBAY_VN"}  # the sites of the eBay Browse API (Sir 261103: Australia, Canada, etc.); one that eBay refuses is skipped with a note
MARKETS_ALL = "US,GB,DE,FR,IT,ES,AU,CA,AT,BE,CH,IE,NL,PL,HK,SG,MY"  # --markets ALL (every call is multiplied by the number of sites)
MARKETS, _SKIPPED = [], set()


def set_markets(text):
    """The eBay sites to search, for example "US,GB,DE,FR,IT,ES". Default: only EBAY_US (env EBAY_MARKETS or --markets change it)."""
    global MARKETS
    text = MARKETS_ALL if str(text).strip().upper() == "ALL" else text
    MARKETS = [MARKET_NAMES.get(x.strip().upper(), x.strip().upper()) for x in str(text).split(",") if x.strip()] or ["EBAY_US"]


set_markets(os.getenv("EBAY_MARKETS", "US"))


def _search_one(token, text, limit, market):
    req = urllib.request.Request("https://api.ebay.com/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode({"q": text, "limit": limit}),
                                 headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": market})
    out = []
    for it in _call(req).get("itemSummaries", []):
        price, ship = it.get("price", {}), (it.get("shippingOptions") or [{}])[0].get("shippingCost", {})
        cur = price.get("currency")
        out.append({"market": market, "title": it.get("title", ""), "url": it.get("itemWebUrl"), "item": it.get("itemId"), "seller": (it.get("seller") or {}).get("username"),
                    "price": price.get("value"), "currency": cur, "price_usd": float(price["value"]) if cur == "USD" and price.get("value") else None,  # other currencies: conversion not built yet
                    "shipping": f'{ship["value"]} {ship["currency"]}' if ship.get("value") else None, "condition": it.get("condition"),
                    "location": (it.get("itemLocation") or {}).get("country")})
    return out


def ebay_search(token, text, limit=50):
    """The query in every eBay site of MARKETS; a listing that appears in several sites is kept once (the first). A site that eBay refuses is skipped with a note."""
    out, seen = [], set()
    for i, market in enumerate(MARKETS):
        try:
            got = _search_one(token, text, limit, market)
        except SystemExit as e:
            if i == 0:
                raise
            if market not in _SKIPPED:
                _SKIPPED.add(market)
                print(f"   ({market} skipped: {str(e)[:160]})")
            continue
        for c in got:
            key = c["item"] or c["url"]
            if key not in seen:
                seen.add(key)
                out.append(c)
    return out


def rebuild(mpn, from_static, to_demo, sellers=False):
    """Re-processes the saved run (no eBay calls): one entry per listing, valid first."""
    old = json.load(open(S1_DIR / f"{mpn}.json", encoding="utf-8"))
    model = get_model(mpn, from_static)
    per_query = {r["query"]: sorted([c for c in old["candidates"] if c["query"] == r["query"] or r["query"] in c.get("also", [])],
                                       key=lambda c, q=r["query"]: c.get("ranks", {}).get(q, 9999)) for r in old["runs"] if r["run"]}
    run = build_run(model, per_query, old["example"], old.get("exact", False), old.get("markets", ["EBAY_US"]))
    save(run, model["id"], to_demo, sellers, refresh=True)
    print("rebuilt:", run["stats"])
    return old["stats"]["valid"], run["stats"]["valid"]


def fix_history():
    """The saved histories of before 261102: an item that was not in the new search was written as ENDED (wrong: Sir showed 257290856210 is for sale). Now NOT SEEN.
    Also: a snapshot with exactly the same listings as the one before is a repeated save, not a new search: it is dropped. No eBay calls."""
    n_re = n_dup = 0
    for f in sorted(S1_DIR.glob("*.history.json")):
        hist = json.load(open(f, encoding="utf-8"))
        out = []
        for h in hist:
            for l in h["listings"]:
                if l.get("status") == "ENDED":
                    l["status"] = "NOT SEEN"
                    n_re += 1
            key = sorted((l["item"], l["status"], l.get("original")) for l in h["listings"] if l["status"] != "NOT SEEN")
            if out and key == out[-1][0]:
                n_dup += 1
                continue
            out.append((key, h))
        json.dump([h for _, h in out], open(f, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"history fixed: {n_re} ENDED rows renamed NOT SEEN, {n_dup} repeated snapshots dropped. Now: python s1_query.py rebuild-all")


def rebuild_all(mark):
    """The same saved searches filtered again with the current rules (no eBay calls), saved in the demo with their sellers."""
    changed = 0
    for mpn in demo_mpns(mark):
        if not (S1_DIR / f"{mpn}.json").is_file():
            continue
        before, after = rebuild(mpn, True, True, True)
        if before != after:
            changed += 1
            print(f"  {mpn}: valid {before} -> {after}")
    print(f"done: {changed} models changed. Now: python s1_query.py summary --mark {mark}")


def find_item(text, item):
    """Is one listing returned by one search text? Tries every site of MARKETS and says the place of the listing in the results (no saving)."""
    token = ebay_token()
    for market in MARKETS:
        try:
            got = _search_one(token, text, 50, market)
        except SystemExit as e:
            print(f"{market}: skipped ({str(e)[:120]})")
            continue
        at = next((i for i, c in enumerate(got, 1) if str(item) in str(c["item"])), None)
        print(f"{market}: {len(got)} results, " + (f"the item {item} is number {at}: {got[at - 1]['title']}" if at else f"the item {item} is NOT there"))


BENCH = {  # the stores (not eBay) that Sir found in his own Google searches 261029, to measure what the Google API finds
    "MX50604-152": ["alpimodel.com", "baloccomodel.com", "amazon.it", "touring-modelcars.com", "1999.co.jp", "modellinoshop.it", "model-universe.com",
                    "modelcarswholesale.com", "modelcarsheritage.ru", "model-car.ru", "podkova.cz", "scalecar.ru"],
    "MX40604-162": ["carmodel.com", "touring-modelcars.com", "livecarmodel.com", "model-universe.com", "modelemetalowe.eu", "1999.co.jp", "alpimodel.com",
                    "modelcarsheritage.ru", "tacot.com", "allegro.pl", "unomag.ru", "schuitenminiaturen.nl", "scalecar.ru"],
    "MXR40604-031": ["alpimodel.com", "selectionrs.com", "houseofmodelcars.com", "boostgear.shop", "1999.co.jp", "minicar-fs.jp"],
    "MX50604-151": ["1999.co.jp", "modelcarswholesale.com", "baloccomodel.com", "modellinoshop.it", "model-universe.com", "carmodel.com", "vendiloshop.it",
                    "modelcarsheritage.ru", "alpimodel.com", "model-car.ru", "scalecar.ru"],
}


_TF_LAST = [0.0, 0.0]


def _tf_get(url):
    """One TinyFish request, paced (TINYFISH_PER_MIN searches a minute, default 5) and repeated after a 429."""
    for attempt in range(5):
        wait = _TF_LAST[0] + 60.0 / float(os.getenv("TINYFISH_PER_MIN") or 5) - time.time()
        if wait > 0:
            time.sleep(wait)
        _TF_LAST[0] = time.time()
        req = urllib.request.Request(url, headers={"X-API-Key": os.environ["TINYFISH_API_KEY"], "User-Agent": "card-web/1.0"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=60))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(int(e.headers.get("Retry-After") or 20))
                continue
            raise SystemExit(f"TinyFish answered {e.code}: {e.read()[:200]!r}")


SIR_STATUS = {  # the status that Sir wrote for each store in his own lists (261029), to measure the reading of the pages
    "MX50604-151": {"1999.co.jp": "NOT AVAILABLE", "modelcarswholesale.com": "NOT AVAILABLE", "baloccomodel.com": "NOT AVAILABLE", "modellinoshop.it": "STOCK OUT",
                    "model-universe.com": "NOT AVAILABLE", "carmodel.com": "NOT AVAILABLE", "vendiloshop.it": "NOT AVAILABLE", "modelcarsheritage.ru": "STOCK OUT",
                    "alpimodel.com": "NOT AVAILABLE", "model-car.ru": "NOT AVAILABLE", "scalecar.ru": "NOT AVAILABLE"},
    "MX50604-152": {"alpimodel.com": "NOT AVAILABLE", "vendiloshop.it": "GO", "touring-modelcars.com": "GO", "model-universe.com": "NOT AVAILABLE", "1999.co.jp": "NOT AVAILABLE"},  # Sir 261102 / 261104
    "MX40604-162": {"touring-modelcars.com": "GO", "carmodel.com": "NOT AVAILABLE"},  # Sir 261102
    "MXR40604-031": {"alpimodel.com": "NOT AVAILABLE", "selectionrs.com": "STOCK OUT", "houseofmodelcars.com": "STOCK OUT", "boostgear.shop": "GO",
                     "1999.co.jp": "NOT AVAILABLE", "minicar-fs.jp": "PRE-ORDER"},
}
_PHRASES = {
    "PRE-ORDER": ["pre-order", "preorder", "pre order", "précommande", "precommande", "preventa", "prenotazione", "prenota", "vorbestell", "予約", "預購", "przedsprzedaż", "předobjednávka", "предзаказ", "pre-ordine", "preordine", "coming soon"],
    "STOCK OUT": ["out of stock", "not in stock", "pas en stock", "nicht vorrätig", "sold out", "esaurito", "épuisé", "epuise", "ausverkauft", "agotado", "uitverkocht", "niet op voorraad", "brak w magazynie", "wyprzedane", "нет в наличии", "распродан", "在庫切れ", "品切れ", "売り切れ", "sin stock", "zero stock", "temporarily out", "momentaneamente non", "non in magazzino", "rupture de stock", "nicht auf lager", "tijdelijk uitverkocht", "niedostępny", "není skladem", "vyprodáno", "売切"],
    "NOT AVAILABLE": ["not available", "no longer available", "currently unavailable", "unavailable", "discontinued", "non disponibile", "indisponible", "nicht verfügbar", "販売終了", "お取り扱いできません", "no disponible", "niet beschikbaar", "produkt niedostępny", "не доступен", "снят с продажи", "page not found", "this item is no longer"],
    "GO": ["add to cart", "add to basket", "add to bag", "buy now", "in stock", "aggiungi al carrello", "ajouter au panier", "in den warenkorb", "añadir al carrito", "dodaj do koszyka", "в корзину", "カートに入れる", "disponibile", "disponible", "pronta consegna", "en stock", "auf lager", "op voorraad", "in voorraad", "w magazynie", "skladem", "in the cart", "kaufen", "acquista", "купить"],
}
_PRICE = re.compile(r"(?:US\$|€|\$|£|¥|CHF|PLN|EUR|USD|GBP)[ \u00a0]?\d+(?:[.,]\d+)*|\d+(?:[.,]\d+)*[ \u00a0]?(?:€|\$|£|円|EUR|USD|GBP|CHF|PLN|zł|zl|руб|₽)(?![ \u00a0]?\d)")
_NOT_PRICE = re.compile(r"order|shipping|delivery|livraison|spedizion|versand|envío|envio|free|gratis|minimum|more than|less than|offered|vat id|p\.iva", re.I)


def price_in(text):
    """The first price in the text, ignoring the lines about shipping and minimum orders."""
    t = re.search(r"\b(\d{1,3}(?:[.,]\d{3})*[.,]\d{2})\s*(?:TTC|HT)\b", text)  # "109,65 TTC": a French shop price without the euro sign (the number and TTC can be in two lines)
    if t:
        return "€" + t.group(1)
    for line in text.split("\n"):
        if not _NOT_PRICE.search(line):
            m = _PRICE.search(line)
            if m:
                return m.group(0).strip()
    return ""


_AVAIL = ("availability", "disponibilit", "verfügbarkeit", "dostępność", "dostupnost", "beschikbaarheid", "stock:", "наличие", "在庫", "stato")
_LABEL_GO = {"in stock", "disponibile", "disponible", "en stock", "auf lager", "op voorraad", "in voorraad", "w magazynie", "skladem", "pronta consegna", "available", "в наличии", "in magazzino"}


def read_status(win, price=""):
    """The status of one store page from the lines of the product block. A label is a SHORT line (the long sentences are the rules of the shop, not the status of this model).
    Order: pre-order, stock out, not available, go. With no label: a price means GO, no price means NOT AVAILABLE (both marked inferred)."""
    low = re.sub(r"[-_]+", " ", win.lower())
    low = low.replace("variant sold out or unavailable", "").replace("back in stock", "")
    low = re.sub(r"image (?:is )?(?:not available|unavailable)[^\n]{0,30}", "", low)  # the picture is not available, not the model (amazon.nl)
    low = re.sub(r"\bsale\s+sold out\b", "sale", low)
    lines = [l.strip(" *#|>") for l in low.split("\n") if l.strip(" *#|>")]
    for status in ("PRE-ORDER", "STOCK OUT", "NOT AVAILABLE", "GO"):
        for line in lines:
            limit = 45 if status == "PRE-ORDER" else 100
            for ph in _PHRASES[status]:
                if ph in line:
                    if status == "PRE-ORDER" and re.search(re.escape(ph) + r"[\s*:_\-]*(?:no|non|nein|false|0)\b", line):
                        continue  # "in preordine: no" says it is NOT a pre-order (vendiloshop, Sir 261102)
                    if len(line) > limit:  # a long line is the rule of the shop, except when the phrase is in bold or the line is the price line of the product (up to 220 characters)
                        bold = re.search(r"\*\*[^*]*" + re.escape(ph) + r"[^*]*\*\*", line)
                        policy = re.search(r"orders?\b|shipping|free|minimum|gratis|more than|less than|vat id", line)
                        ok = (bold and not policy) or (_PRICE.search(line) and not _NOT_PRICE.search(line))
                        if status not in ("STOCK OUT", "NOT AVAILABLE") or len(line) > 220 or not ok:
                            continue  # (a line about shipping or minimum orders is never the status of the model)
                    if status == "GO" and ph in _LABEL_GO and len(line) > 30 and not any(a in line for a in _AVAIL):
                        continue
                    i = line.find(ph)
                    return status, (line[:70] if len(line) <= 70 else line[max(0, i - 25): i + len(ph) + 25])
    return ("GO", "price and no sold-out label (inferred)") if price else ("NOT AVAILABLE", "no price and no buy button (inferred)")


FEEDERS = ("alldiecast.", "picclick.", "coches-miniaturas.")  # Sir 261104: always excluded; "it has a lot of other websites similar": see FEEDER_EBAY_LINKS  # Sir 261102: a "feeder" (it only repeats other sellers' listings), not a seller: always left out
KNOWN_PAGES = {
    "MX40604-071": ["https://www.carmodel.com/es/matrix-scale-models/mx40604-071/1-43/ferrari/250gt-cabriolet-series-1-1957/136283",
                    "https://www.art-toys.co/ferrari-250gt-cabrio-s-1-pininfarina-1957red.html"],
    "MX40604-011": ["https://www.carmodel.com/fr/matrix-scale-models/mx40604-011/1-43/ferrari/212-inter-vignale-coupe-bumblebee-ch-0197el-1952/121372",
                    "https://www.baloccomodel.com/50350-ferrari-212-inter-vignale-coupe-bumblebee-0197el-1952-1-43",
                    "https://www.modelcarswholesale.com/matrix-scale-models/mx40604-011/1-43/ferrari/212-inter-vignale-coupe-bumblebee-ch-0197el-1952/121372"],
     # the exact product page that Sir gave for a store, when the search finds a category / brand page of it (Sir 261102)
    "MX50604-151": ["https://modelemetalowe.eu/pl/p/Ferrari-212-IC-Peron-Ghia-yellow-1952-%2C143-Matrix-MX50604-151-/2692",
                    "https://www.carmodel.com/matrix-scale-models/mx50604-151/1-43/ferrari/212-inter-coupe-ch-191-ghia-1952-personal-car-juan-peron/159139"],
    "MX50604-152": ["https://www.1999.co.jp/eng/10802319",
                    "https://www.alpimodel.com/model/matrix-models/mx50604-152-ferrari-212-inter-coupe-ghia-1952-juan-peron-red-black--1-43/",
                    "https://www.vendiloshop.it/fr/1-43/745401-matrix-scale-models-mx50604-152-ferrari-212-inter-coupe-juan-peron-ghia-1952-rouge-noir-modele-1-43.html",
                    "https://touring-modelcars.com/en/products/ferrari-212-ic-peron-ghia-red-blk-1952"],
    "MX40604-162": ["https://www.carmodel.com/es/matrix-scale-models/mx40604-162/1-43/ferrari/250gt-2-2-coupe-1960/156846",
                    "https://touring-modelcars.com/en/products/ferrari-250gt-e-2-2-coupe-pininf-red-60"],
    "MXR40604-031": ["https://selectionrs.com/en/ferrari-model-cars/14261-ferrari-330-lmb-ndeg12-24h-le-mans-1963-1-43-matrix-mxr40604-031.html"],
}
def feeder_same_seller(text, cap=6):
    """Sir 261105: a page with 3+ eBay links is a feeder ONLY IF the listings are of the SAME seller.
    The seller of each listing comes from eBay (item number). Without eBay keys, or when nothing can be read, the old rule is kept (feeder)."""
    ids = list(dict.fromkeys(re.findall(r"ebay\.[a-z.]+/itm/(?:[^/\s?)\]]+/)?(\d{9,})", text)))[:cap]
    if not ids or not (os.getenv("EBAY_APP_ID") and os.getenv("EBAY_CERT_ID")):
        return True
    try:
        token = ebay_token()
    except Exception:
        return True
    sellers = set()
    for i in ids:
        item, _ = ebay_read_item(token, i, "ebay.com")
        if item:
            sellers.add(str((item.get("seller") or {}).get("username") or "").lower())
    return len(sellers) <= 1  # one seller (or none readable): feeder; several different sellers: not a feeder


FEEDER_EBAY_LINKS = 3  # a page with this many links to ebay listings (ebay.xx/itm/...) is a feeder (it repeats listings of eBay), not a store
READ_PCT_NOBRAND = 50  # a title with the colour and this % of the facts is read even without the brand (many shops do not write it)
READ_PCT = 45  # the pages found by Google / TinyFish whose title has the brand and at least this % of the facts are read too (the code is looked for in the page itself)
FORCE_FC = ("selectionrs.", "touring-modelcars.")  # pages where the TinyFish text had no price / stock label that Sir sees in the browser: with --firecrawl they are read again with Firecrawl
NON_STORES = ("facebook.", "instagram.", "youtube.", "pinterest.", "reddit.", "wikipedia.", "diecastsociety.", "diecast.org", "supercars.net", "rmsothebys.", "classic.com", "diecastlegends.",
              "google.", "bringatrailer.", "classiccars.", "theautoalliance.")  # google.*: the pages of Google (Shopping, search) are not a store


def clean_text(text):
    """The page text without the pictures and the addresses of the links ([text](address) keeps only the text): they fill the window of the product with the file names of the pictures."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)


def product_window(text, mpn, before=200, after=1800):
    """The part of the page around the first time the model code is written (the product block, not the menu or the footer). Returns the part and where the code is in the page."""
    rx = r"[\s\-_.]*".join(re.escape(c) for c in re.sub(r"[^A-Za-z0-9]", "", mpn))
    first = None
    for m in re.finditer(rx, text, re.I):
        first = first or m
        pre = text[max(0, m.start() - 160): m.start()]
        if not re.search(r"(?:https?://|\]\(|/)[^\s)\]]*$", pre):  # not inside an address or an image name (the menu with the currency links, the picture files)
            return text[max(0, m.start() - before): m.end() + after], m.start()
    return (text[max(0, first.start() - before): first.end() + after], first.start()) if first else ("", -1)


def _tf_post(body):
    for attempt in range(5):
        wait = _TF_LAST[1] + 60.0 * len(body["urls"]) / float(os.getenv("TINYFISH_FETCH_PER_MIN") or 25) - time.time()
        if wait > 0:
            time.sleep(wait)
        _TF_LAST[1] = time.time()
        req = urllib.request.Request("https://api.fetch.tinyfish.ai", data=json.dumps(body).encode(),
                                     headers={"X-API-Key": os.environ["TINYFISH_API_KEY"], "Content-Type": "application/json", "User-Agent": "card-web/1.0"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=120))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(int(e.headers.get("Retry-After") or 30))
                continue
            raise SystemExit(f"TinyFish Fetch answered {e.code}: {e.read()[:200]!r}")


def tinyfish_fetch(urls):
    """The text (markdown) of up to 10 pages per request. Returns {url: text} and {url: error}."""
    got, bad = {}, {}
    for i in range(0, len(urls), 10):
        data = _tf_post({"urls": urls[i:i + 10], "format": "markdown"})
        for r in data.get("results") or []:
            got[r.get("url")] = {"title": r.get("title") or "", "final_url": r.get("final_url") or r.get("url"), "text": r.get("text") or ""}
        for e in data.get("errors") or []:
            bad[e.get("url")] = e.get("error")
    return got, bad


_FC_LAST = [0.0]


def _fc_post(body):
    """One Firecrawl request, paced (FIRECRAWL_PER_MIN, default 10) and repeated after a 429."""
    for attempt in range(4):
        wait = _FC_LAST[0] + 60.0 / float(os.getenv("FIRECRAWL_PER_MIN") or 10) - time.time()
        if wait > 0:
            time.sleep(wait)
        _FC_LAST[0] = time.time()
        req = urllib.request.Request("https://api.firecrawl.dev/v2/scrape", data=json.dumps(body).encode(),
                                     headers={"Authorization": f'Bearer {os.environ["FIRECRAWL_API_KEY"]}', "Content-Type": "application/json", "User-Agent": "card-web/1.0"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=120))
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace")
            if e.code == 402:
                raise SystemExit("Firecrawl answered 402: the credits are finished (add billing in firecrawl.dev)")
            if e.code == 429 and attempt < 3:
                time.sleep(int(e.headers.get("Retry-After") or 30))
                continue
            return {"success": False, "error": f"HTTP {e.code}: {detail}"}
        except Exception as e:
            return {"success": False, "error": f"{type(e).__name__}: {e}"}
    return {"success": False, "error": "too many 429"}


def firecrawl_scrape(url, stealth=False):
    """The text (markdown) of ONE page through Firecrawl: 1 credit, and about 5 with the stealth proxy (for the shops that still block). Returns (page, None) or (None, error)."""
    _need("FIRECRAWL_API_KEY")
    data = _fc_post({"url": url, "formats": ["markdown"], "onlyMainContent": False, "proxy": "stealth" if stealth else "basic"})
    if not data.get("success"):
        return None, str(data.get("error") or data)[:120]
    d = data.get("data") or {}
    meta = d.get("metadata") or {}
    return {"title": meta.get("title") or "", "final_url": meta.get("sourceURL") or meta.get("url") or url, "text": d.get("markdown") or ""}, None


_EBAY_SITE = {"ebay.com": "EBAY_US", "ebay.co.uk": "EBAY_GB", "ebay.de": "EBAY_DE", "ebay.fr": "EBAY_FR", "ebay.it": "EBAY_IT", "ebay.es": "EBAY_ES", "ebay.com.au": "EBAY_AU", "ebay.ca": "EBAY_CA",
              "ebay.at": "EBAY_AT", "ebay.be": "EBAY_BE", "ebay.ch": "EBAY_CH", "ebay.ie": "EBAY_IE", "ebay.nl": "EBAY_NL", "ebay.pl": "EBAY_PL",
              "ebay.com.hk": "EBAY_HK", "ebay.com.sg": "EBAY_SG", "ebay.com.my": "EBAY_MY", "ebay.in": "EBAY_IN", "ebay.ph": "EBAY_PH", "ebay.com.vn": "EBAY_VN"}
_ITEM_URL = re.compile(r"/itm/(?:[^/?#]*/)?(\d{9,15})")


def ebay_read_item(token, item_id, host):
    """One eBay listing by its item number (the eBay search only returns what can be bought, this one also tells the listings that are out of stock or gone).
    Returns (item, None), or (None, 404) when eBay does not find it in any site (= ended / removed), or (None, code) for any other answer (not a status)."""
    first = _EBAY_SITE.get(host.replace("www.", ""), "EBAY_US")
    for market in dict.fromkeys([first] + (MARKETS or [])):
        req = urllib.request.Request("https://api.ebay.com/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + item_id,
                                     headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": market})
        try:
            return json.load(urllib.request.urlopen(req, timeout=25)), None
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return None, e.code
        except Exception:
            return None, "network"
    return None, 404


def read_ebay_items(model, found, limit=20):
    """found = {url: where it was found}. Reads each eBay listing (up to limit) and gives it a status like a store page: GO, STOCK OUT, PRE-ORDER, ENDED."""
    if not (os.getenv("EBAY_APP_ID") and os.getenv("EBAY_CERT_ID")):
        print("  eBay listings found by the web searches are not read: EBAY_APP_ID / EBAY_CERT_ID are not set (use --no-ebay to hide this)")
        return []
    items = {}
    for u, src in found.items():
        m = _ITEM_URL.search(u)
        if m:
            items.setdefault(m.group(1), (u, src))
    known = set()
    f = S1_DIR / f'{model["mpn"]}.json'
    if f.is_file():  # the listings of the eBay search are already in the Sellers list: they are not read again
        run = json.load(open(f, encoding="utf-8"))
        known = {re.search(r"\|(\d+)\|", c.get("item") or "").group(1) for c in run["candidates"] if re.search(r"\|(\d+)\|", c.get("item") or "")}
    todo = [(i, v) for i, v in items.items() if i not in known][:limit]
    print(f"  {len(items)} eBay listings found by the web searches; {len(items) - len(todo)} skipped (already in the eBay search or over the limit); reading {len(todo)} by item number")
    if not todo:
        return []
    token, rows = ebay_token(), []
    for item_id, (u, src) in todo:
        host = urllib.parse.urlparse(u).netloc.replace("www.", "")
        it, err = ebay_read_item(token, item_id, host)
        row = {"url": u, "domain": host, "via": "ebay", "found_in": src, "item": item_id, "seller": None, "price": "", "has_code": True, "title": "", "evidence": ""}
        if it is None and err == 404:
            row.update(status="ENDED", evidence="eBay does not find this item any more (404)")
        elif it is None:
            row.update(status="NOT READ", evidence=f"eBay answered {err}")
        else:
            det = parse_details(it)
            c = {"title": it.get("title", ""), "details": det}
            price = it.get("price") or {}
            gone = str(it.get("itemEndDate") or "9999")[:10] < date.today().isoformat()
            row.update(title=c["title"], seller=(it.get("seller") or {}).get("username"), price=f'{price.get("value")} {price.get("currency")}' if price.get("value") else "",
                       located_in=(it.get("itemLocation") or {}).get("country"), coverage=det.get("coverage"), returns=det.get("returns"))
            if not check(model, c["title"], details_text(det))["product_ok"]:
                row.update(status="NOT THE MODEL", evidence="the title does not pass the filter")
            elif gone:
                row.update(status="ENDED", evidence=f'eBay: ended {str(it.get("itemEndDate"))[:10]}')
            else:
                st = listing_status(c)
                row.update(status="GO" if st == "ACTIVE" else st, evidence=f'eBay: {det.get("availability") or "available"}')
        rows.append(row)
        print(f'  {row["status"]:<13} {host[:22]:<22} {(row["seller"] or "item " + item_id)[:26]:<26} {row["price"][:14]:<14} [ebay] "{row["evidence"][:60]}"')
    return rows


_VF_STATE = {}


def _version_check(mpn, title):
    """version_filter.py (item 3.2.3, Version 1.0): a page that only matches "by the name" is compared with the model, version,
    coach builder, body style and year of PROD_db. Returns "CONFLICT: ..." when the page says something different, or "" when
    there is no conflict or the filter is not available (it needs prod_db.xlsx and the file "MARK_Brief" in this folder, or the
    environment variable MODID_BRIEF). It never stops the reader."""
    st = _VF_STATE
    if "off" in st:
        return ""
    try:
        if not st:
            import glob
            import os
            import version_filter as vf
            here = Path(__file__).parent
            brief = os.environ.get("MODID_BRIEF") or next(iter(glob.glob(str(here / "*MARK_Brief*.xlsx"))), "")
            prod = here / "prod_db.xlsx"
            if not brief or not prod.exists():
                st["off"] = 1
                return ""
            st.update(vf=vf, vocab=vf.Vocab(brief), prods=vf.load_products(str(prod)))
        p = st["prods"].get(mpn)
        if not p:
            return ""
        verdict, why = st["vf"].judge(p, title, st["vocab"])
        return ("CONFLICT: " + "; ".join(why)) if verdict == "CONFLICT" else ""
    except Exception:
        st["off"] = 1
        return ""



def _excluded(mpn, dom):
    """Stores that a person decided to leave out (file s1_exclude.json: {"MX40604-101": ["tacot.com"], "*": ["a-domain-for-every-model.com"]})."""
    f = Path(__file__).with_name("s1_exclude.json")
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return any(dom == d or dom.endswith("." + d) for d in list(data.get(mpn, [])) + list(data.get("*", [])))


def read_pages(mpn, from_static, limit=45, show=None, fc=False, stealth=False, fc_limit=10, to_demo=False, ebay=True, ebay_limit=20):
    """Reads the store pages that the searches found (the ones with the code; eBay is read by its API) and gives each one its status and price."""
    _need("TINYFISH_API_KEY")
    if fc:
        _need("FIRECRAWL_API_KEY")
    model = get_model(mpn, from_static)
    own = _flat(mpn)
    cands, found_in, ebay_found = {}, {}, {}
    for src in ("tinyfish", "google"):
        f = S1_DIR / src / f"{mpn}.json"
        if f.is_file():
            for r in json.load(open(f, encoding="utf-8"))["results"]:
                if any(x in r["url"] for x in FEEDERS):
                    continue  # a feeder is never a seller (Sir 261102)
                _u = urllib.parse.urlparse(r["url"])
                if "google." in _u.netloc and not _u.path.startswith("/goto"):
                    continue  # a page of Google is not a store (it showed as seller "google.co.uk" with the VAT of the UK)
                # BUT a Google Shopping link (google.xx/goto?url=...) is a link to a store: the reader follows it and the store is the address where it ends (Sir 261111)
                near_model = (r["checks"].get("brand") and (r["checks"].get("pct") or 0) >= READ_PCT) or (r["checks"].get("color") and (r["checks"].get("pct") or 0) >= READ_PCT_NOBRAND)  # a store whose title does not show the code (model-car.ru, 1999.co.jp...): the PAGE says if it is the model
                if (r["checks"]["code"] or near_model) and "ebay." not in r["url"]:
                    cands.setdefault(r["url"], r)
                    found_in.setdefault(r["url"], src)
                elif r["checks"]["code"]:
                    ebay_found.setdefault(r["url"], src)
    urls = list(cands)[:limit]
    for ku in KNOWN_PAGES.get(mpn, []):  # the exact product page of Sir replaces the other pages of the same store (category / brand pages)
        kd = urllib.parse.urlparse(ku).netloc.replace("www.", "")
        urls = [ku] + [u for u in urls if urllib.parse.urlparse(u).netloc.replace("www.", "") != kd]
        found_in.setdefault(ku, "sir")
    hf = S1_DIR / f"{mpn}.history.json"
    if ebay and hf.is_file():  # a listing of the previous search that is not in the new one is NOT ended: it is read by its item number to know
        hist = json.load(open(hf, encoding="utf-8"))
        for l in (hist[-1]["listings"] if hist else []):
            if l.get("status") in ("ENDED", "NOT SEEN") and l.get("url"):
                ebay_found.setdefault(l["url"], "history")
    print(f"{mpn}: reading {len(urls)} pages")
    got, bad = tinyfish_fetch(urls)
    via = {}
    if fc:
        todo = [u for u in urls if u not in got or any(x in u for x in FORCE_FC)][:fc_limit]
        print(f"  {len(todo)} pages that TinyFish could not read go to Firecrawl (about {len(todo) * (5 if stealth else 1)} credits)")
        for u in todo:
            page, err = firecrawl_scrape(u, stealth)
            if page and page["text"]:
                got[u], via[u] = page, "firecrawl"  # (for FORCE_FC the Firecrawl reading replaces the TinyFish one)
                bad.pop(u, None)
            else:
                bad[u] = err or "empty page"
    sir, rows, hit = SIR_STATUS.get(mpn, {}), [], 0
    seen_final = set()
    for u in urls:
        dom = urllib.parse.urlparse(u).netloc.replace("www.", "")
        resolved = None
        if "google." in dom and "/goto" in u:  # a link of Google Shopping: the store is where the link ends
            fu = (got.get(u) or {}).get("final_url") or ""
            fdom = urllib.parse.urlparse(fu).netloc.replace("www.", "")
            if u in bad or u not in got or not fdom or "google." in fdom:
                continue  # not resolved: it is not shown as a store
            if "ebay." in fdom or any(x in fu for x in FEEDERS):
                continue  # eBay is read by its API; a feeder is never a seller
            key = fdom + urllib.parse.urlparse(fu).path.rstrip("/")
            if key in seen_final:
                continue  # the same store found by several countries
            seen_final.add(key)
            resolved, dom = fu, fdom
        if _excluded(mpn, dom):
            continue  # left out by a person (s1_exclude.json)
        if u in bad or u not in got:
            row = {"url": u, "domain": dom, "status": "NOT READ", "evidence": str(bad.get(u))[:60], "price": "", "has_code": False}
        else:
            page = got[u]
            ptxt = clean_text(page["text"])
            _d = re.sub(r"\D", "", mpn)
            if len(_d) >= 7 and str(value(model, "brand") or "").lower() in ptxt.lower():
                # the code written without the "MX" and the hyphen ("Matrix 40604101", tacot.com): it is written in its normal form, so that the page is read as a page that prints the code
                ptxt = re.sub(r"(?<![A-Za-z0-9])" + _d[:-3] + r"[-\s]?" + _d[-3:] + r"(?!\d)", mpn, ptxt)
            win, at = product_window(ptxt, mpn)
            in_head = own in _flat(page["title"] + " " + page["final_url"])
            counts = collections.Counter(_flat(c) for c in CODE.findall(ptxt))
            others = [n for c, n in counts.items() if c != own]
            many = not in_head and len(counts) >= 4 and counts.get(own, 0) <= max(others or [0])  # 4 or more Matrix codes and ours is not the main one = a category or brand page (a product page with related products has ours the most)
            has_code = ((bool(win) and (in_head or at < 4000) or in_head) or counts.get(own, 0) >= 2) and not many
            by_name = False
            vc_note = ""
            if not has_code and not many and not any(n in dom for n in NON_STORES):
                # the page does not print the code (arcadiamodellismo, scalecar.ru ...): the name of the page decides, with the same rule of the listings (>= 75%, Brand AND Color AND Scale, no other code, same year)
                nm = check(model, page["title"] + " " + ptxt[:700])
                vc_note = _version_check(mpn, page["title"]) if nm["product_ok"] else ""
                if nm["product_ok"] and not vc_note:
                    has_code = by_name = True
                    i0 = max(ptxt.find("\n# "), 0)
                    win, at = ptxt[i0:i0 + 2600], 0
            win = win or ptxt[:2600]
            near = win[min(200, at):min(200, at) + 700] if at >= 0 else win[:700]
            n_ebay = len(re.findall(r"ebay\.[a-z.]+/itm/", page["text"]))
            if any(n in dom for n in NON_STORES):
                status, ev = "NOT A STORE", ""
            elif n_ebay >= FEEDER_EBAY_LINKS and "ebay." not in dom and feeder_same_seller(page["text"]):
                status, ev = "NOT A STORE", f"feeder: the page shows {n_ebay} listings of eBay of the same seller"
            elif not has_code:
                status, ev = ("LISTING PAGE" if (win and at >= 0) or many else "NOT THE MODEL"), ("many Matrix codes: a category / brand page" if many else vc_note)
            else:
                status, ev = read_status(win, price_in(near))
                if "carmodel.com" in dom and status == "GO" and re.search(r"precio anterior|prix pr[eé]c[eé]dent|previous price|prezzo precedente|vorheriger preis|vorige prijs|poprzednia cena", ptxt.lower()):
                    status, ev = "NOT AVAILABLE", "carmodel.com shows the price as previous price (the browser shows Not available)"
                if by_name:
                    ev = f"{ev}; matched by the name: the code is not on the page" if ev else "matched by the name: the code is not on the page"
            price = price_in(near) if has_code and status != "NOT A STORE" else ""
            if price:
                price, vat_note = vat_net(price, near, dom)  # prices without taxes (Sir 261104)
                ev = f"{ev}; {vat_note}" if ev else vat_note
            row = {"url": u, "domain": dom, "status": status, "evidence": ev, "price": price, "has_code": has_code, "title": page["title"], "via": via.get(u, "tinyfish")}
            if show and (show == "all" or any(x.strip() and x.strip() in dom for x in show.split(","))):
                dbg = check(model, page["title"] + " " + ptxt[:700])
                print(f"----- {dom} -----\ntitle: {page['title'][:150]!r}\nthe code is {counts.get(own, 0)} times in the page; {len(counts)} different Matrix codes; by the name: {dbg['pct']}% brand={dbg['brand']} color={dbg['color']} scale={dbg['scale']} other_code={dbg['other_code']} -> product_ok={dbg['product_ok']}\n{(win or ptxt)[:1800]}\n-----")
        want = next((v for d, v in sir.items() if dom == d or dom.endswith("." + d)), None)
        if resolved:
            row["url"], row["domain"] = resolved, dom
        row["found_in"] = "google shopping" if resolved else found_in.get(u)
        row["sir"] = want
        hit += int(want is not None and want == row["status"])  # the measure uses what the reader said
        if want and want != row["status"] and "(inferred)" in (row["evidence"] or "") and row["status"] in ("GO", "NOT AVAILABLE"):
            # Sir 261105 (carmodel.com in MX50604-151): the reader only INFERRED the status (a price and no sold-out label) and Sir saw another one in the browser.
            # The demo shows the status of Sir; the evidence says so, and "reader_status" keeps what the reader said.
            row["reader_status"] = row["status"]
            row["evidence"] = f'status of Sir (the reader inferred {row["status"]}); {row["evidence"]}'
            row["status"] = want
        rows.append(row)
        print(f'  {row["status"]:<13} {row["domain"][:26]:<26} {row["price"][:14]:<14} {"[fc]" if via.get(u) else "    "} ' + (f'Sir: {want:<13} {"OK" if want == row["status"] else "DIFFERENT"}  ' if want else "") + f'"{row["evidence"][:60]}"')
    if sir:
        print(f"  Sir's statuses: {hit} of {sum(1 for r in rows if r['sir'])} stores read the same")
    if ebay and ebay_found:
        rows += read_ebay_items(model, ebay_found, ebay_limit)
    d = S1_DIR / "read"
    d.mkdir(parents=True, exist_ok=True)
    json.dump({"mpn": mpn, "date": date.today().isoformat(), "rows": rows}, open(d / f"{mpn}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if to_demo:
        merge_demo([mpn])


def tinyfish_search(text, page=0, location=None, language=None):
    """Web search through TinyFish (free up to 12,000 searches a day). Needs TINYFISH_API_KEY (agent.tinyfish.ai/api-keys)."""
    _need("TINYFISH_API_KEY")
    params = {"query": text}
    if page:
        params["page"] = page
    if location:
        params["location"] = location
    if language:
        params["language"] = language
    return _tf_get("https://api.search.tinyfish.ai?" + urllib.parse.urlencode(params)).get("results") or []


def tinyfish_model(mpn, from_static, text=None, bare=False):
    """Broad searches of one model (the MPN alone, with brand and scale, and with the model name), merged by address, compared with Sir's own Google list."""
    model = get_model(mpn, from_static)
    base = f'{value(model, "brand")} {value(model, "scale")} {mpn}'
    named = {"B": base, "C": f'{base} {model["title"]}'}
    if bare:
        named = {"A": mpn, **named}
    if text:
        named = {"A": text}
    texts = list(named.values())
    merged = {}
    for letter, t in named.items():
        for r in tinyfish_search(t):
            m = merged.setdefault(r["url"], {**r, "found_by": []})
            m["found_by"].append(letter)
        print(f'  query {letter}: "{t}" -> {len(merged)} different addresses so far')
    rows = []
    for r in merged.values():
        chk = check(model, r.get("title") or "", urllib.parse.unquote(r["url"]) + " " + (r.get("snippet") or ""))
        rows.append({**r, "checks": chk})
    rows.sort(key=lambda r: (not r["checks"]["code"], min(r.get("position") or 99, 99)))
    print(f"{mpn}: {len(rows)} addresses, {sum(1 for r in rows if r['checks']['code'])} with the code in the title, address or text")
    for r in rows[:40]:
        print(f'  {"CODE" if r["checks"]["code"] else "----"} {"".join(r["found_by"]):<3} {urllib.parse.urlparse(r["url"]).netloc[:30]:<30} {(r.get("title") or "")[:70]}')
    bench = BENCH.get(mpn)
    if bench:
        hit = [d for d in bench if any(d in r["url"] for r in rows)]
        print(f"  Sir's own Google list: {len(hit)} of {len(bench)} stores found by TinyFish" + (f"; missing: {', '.join(d for d in bench if d not in hit)}" if len(hit) < len(bench) else ""))
    d = S1_DIR / "tinyfish"
    d.mkdir(parents=True, exist_ok=True)
    json.dump({"mpn": mpn, "queries": texts, "date": date.today().isoformat(), "results": rows}, open(d / f"{mpn}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


TARGETS = {  # (location_code, domain, language). Sir 261102: 1 USA under google.com, 2 Europe under google.com, 3 World under the country domain (cc TLD), all in English.
    # Sir 261103: HE searches from Chile in Spanish: "chile" repeats his own search (the domain google.cl is a guess: if he uses google.com, change it here).
    "chile": [(2152, "google.cl", "es")],
    "us": [(2840, "google.com", "en")],
    "europe": [(2826, "google.com", "en"), (2276, "google.com", "en"), (2250, "google.com", "en"), (2380, "google.com", "en"), (2724, "google.com", "en"), (2528, "google.com", "en")],  # GB DE FR IT ES NL
    "world": [(2826, "google.co.uk", "en"), (2276, "google.de", "en"), (2250, "google.fr", "en"), (2380, "google.it", "en"), (2724, "google.es", "en"), (2528, "google.nl", "en"),
              (2616, "google.pl", "en"), (2392, "google.co.jp", "en"), (2036, "google.com.au", "en"), (2124, "google.ca", "en"),
              (2203, "google.cz", "en")],  # .cz: podkova.cz of Sir's Google list. (.ru: DataForSEO answers 40501 Invalid Field 'location_code': not used; the .ru stores come from the other domains)
}
TARGETS["all"] = TARGETS["us"] + TARGETS["europe"] + TARGETS["world"]  # Sir 261104: "Do not use google for Chile, except to see what I see when I search": "chile" is NOT in "all"


def google_search(text, depth=10, location=2840, language="en", domain=None):
    """Google results through DataForSEO (Live method, US$0.002 per page of 10 results). Needs DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD (the API credentials of app.dataforseo.com/api-access)."""
    _need("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD")
    auth = base64.b64encode(f'{os.environ["DATAFORSEO_LOGIN"]}:{os.environ["DATAFORSEO_PASSWORD"]}'.encode()).decode()
    task_body = {"keyword": text, "location_code": location, "language_code": language, "device": "desktop", "depth": depth}
    if domain and domain != "google.com":
        task_body["se_domain"] = domain  # the country domain of Google (google.it, google.de ...)
    body = json.dumps([task_body]).encode()
    host = "sandbox.dataforseo.com" if os.getenv("DATAFORSEO_SANDBOX") == "1" else "api.dataforseo.com"
    req = urllib.request.Request(f"https://{host}/v3/serp/google/organic/live/advanced", data=body,
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
    task = {}
    for attempt in range(1, 4):  # the Live method can be slow (depth 30) or answer a server error (40101): up to 3 tries, 90 s each
        try:
            task = json.load(urllib.request.urlopen(req, timeout=90))["tasks"][0]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"DataForSEO answered HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
        except (TimeoutError, OSError) as e:
            task = {"status_code": -1, "status_message": f"no answer in 90 s ({type(e).__name__})"}
        if task.get("status_code") == 20000 or attempt == 3 or not (task.get("status_code") in (-1, 40101) or (task.get("status_code") or 0) >= 50000):
            break
        print(f"  DataForSEO answered {task.get('status_code')} ({task.get('status_message')}): try {attempt + 1} of 3")
        time.sleep(4 * attempt)
    if task.get("status_code") != 20000:
        raise RuntimeError(f'DataForSEO answered {task.get("status_code")}: {task.get("status_message")}')
    items = ((task.get("result") or [{}])[0] or {}).get("items") or []
    out = [{"rank": it.get("rank_absolute"), "title": it.get("title") or "", "url": it.get("url") or "", "domain": it.get("domain") or "", "description": it.get("description") or ""}
           for it in items if it.get("type") == "organic"]
    return out, task.get("cost")


def _dfs_call(path, payload=None, method="POST"):
    _need("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD")
    auth = base64.b64encode(f'{os.environ["DATAFORSEO_LOGIN"]}:{os.environ["DATAFORSEO_PASSWORD"]}'.encode()).decode()
    host = "sandbox.dataforseo.com" if os.getenv("DATAFORSEO_SANDBOX") == "1" else "api.dataforseo.com"
    req = urllib.request.Request(f"https://{host}{path}", data=None if payload is None else json.dumps(payload).encode(), method=method,
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=90))["tasks"][0]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"DataForSEO answered HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
    except (TimeoutError, OSError) as e:
        raise RuntimeError(f"no answer in 90 s ({type(e).__name__})")


def _dfs_task(kind, body, wait=900):
    """Merchant API (Google Shopping): it only has the Standard method: POST the task, then GET the result until it is ready. The cost is charged when the task is set."""
    t = _dfs_call(f"/v3/merchant/google/{kind}/task_post", [body])
    if t.get("status_code") != 20100:
        raise RuntimeError(f'DataForSEO answered {t.get("status_code")}: {t.get("status_message")}')
    cost, tid, deadline = t.get("cost") or 0, t["id"], time.time() + wait
    while time.time() < deadline:
        time.sleep(8)
        g = _dfs_call(f"/v3/merchant/google/{kind}/task_get/advanced/{tid}", method="GET")
        code = g.get("status_code")
        if code == 20000:
            return ((g.get("result") or [{}])[0] or {}), cost
        if code not in (40601, 40602):  # 40601 handed, 40602 in queue: wait. Anything else is an error
            raise RuntimeError(f'DataForSEO answered {code}: {g.get("status_message")}')
    raise RuntimeError(f"the task {tid} was not ready after {wait} s (it is not lost: it can be read later)")


def _flat_items(items):
    for it in items or []:
        if isinstance(it, dict) and isinstance(it.get("items"), list):  # a carousel holds more products
            yield from _flat_items(it["items"])
        if isinstance(it, dict) and it.get("title"):
            yield it


def shopping_model(mpn, from_static, target="us", priority=2, sellers=True, max_products=4, text=None):
    """Test of Google Shopping (Merchant API of DataForSEO) as a source of sellers: the products found for the MPN and, for the ones with the code, the sellers (store, price)."""
    model = get_model(mpn, from_static)
    text = text or f'{value(model, "brand")} {value(model, "scale")} {mpn} {model["title"]}'  # the same text as the Google search (the brand alone, "Matrix", brings fishing tackle)
    cost, out = 0.0, []
    for loc, dom, lang in TARGETS[target]:
        base = {"location_code": loc, "language_code": lang}
        try:
            res, c = _dfs_task("products", {**base, "keyword": text, "depth": 40, "priority": priority})
        except RuntimeError as e:
            print(f"  {dom:<14} location {loc}: FAILED ({e})")
            continue
        cost += c
        prods = []
        for it in _flat_items(res.get("items")):
            url = it.get("url") or it.get("shopping_url") or ""
            chk = check(model, it.get("title") or "")  # the TITLE only: the address of Google Shopping contains the words that we searched, and it would say "code found" for everything
            prods.append({"title": it.get("title"), "domain": it.get("domain") or it.get("seller") or "", "price": it.get("price"), "currency": it.get("currency"), "url": url,
                          "product_id": it.get("product_id"), "data_docid": it.get("data_docid"), "gid": it.get("gid"), "checks": chk})
        hit = [x for x in prods if x["checks"]["code"] and x["checks"]["brand"]]
        print(f"  {dom:<14} location {loc}: {len(prods)} products, {len(hit)} with the code {mpn}")
        for x in hit[:6]:
            print(f'      {x["domain"][:24]:<24} {x["price"]} {x["currency"] or ""}  {(x["title"] or "")[:70]}')
        found = []
        done_ids = set()
        for x in hit[:max_products] if sellers else []:
            key = (x["product_id"], x["data_docid"], x["gid"])
            if key in done_ids or not any(key):
                continue
            done_ids.add(key)
            body = {**base, "priority": priority, **{k: v for k, v in zip(("product_id", "data_docid", "gid"), key) if v}}
            try:
                sres, c = _dfs_task("sellers", body)
            except RuntimeError as e:
                print(f"      sellers of {x['title'][:40] if x['title'] else key}: FAILED ({e})")
                continue
            cost += c
            for sit in sres.get("items") or []:
                found.append({"domain": sit.get("domain") or sit.get("seller_name") or "", "title": sit.get("title"), "price": sit.get("price"), "currency": sit.get("currency"),
                              "url": sit.get("url"), "details": sit.get("details")})
        for f in found:
            print(f'      SELLER {f["domain"][:28]:<28} {f["price"]} {f["currency"] or ""}  {(f["title"] or "")[:55]}')
        out.append({"target": f"{dom} / {loc}", "products": prods, "sellers": found})
    d = S1_DIR / "shopping"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{mpn}.json").write_text(json.dumps({"mpn": mpn, "text": text, "runs": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    doms = sorted({f["domain"] for o in out for f in o["sellers"] if f["domain"]})
    print(f"{mpn}: {len(doms)} different seller domains from Google Shopping; cost US${round(cost, 4)}; saved in {d / (mpn + '.json')}")
    if doms:
        print("  " + ", ".join(doms))


def nosellers_report(csv_path="NO_SELLERS.csv"):
    """Exact answer to "why do these models have no valid seller?": for each model whose saved eBay search has no valid listing and that has no store read, what the searches found."""
    import csv
    rows = []
    for f in sorted(S1_DIR.glob("*.json")):
        if f.name.endswith("history.json"):
            continue
        mpn = f.stem
        try:
            run = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cands = run.get("candidates") or []
        if not cands:
            continue
        valid = [c for c in cands if (c.get("checks") or {}).get("product_ok")]
        rf = S1_DIR / "read" / f"{mpn}.json"
        stores = 0
        if rf.exists():
            try:
                stores = sum(1 for r in json.loads(rf.read_text(encoding="utf-8")).get("rows", []) if r.get("status") in ("GO", "STOCK OUT", "NOT AVAILABLE", "PRE-ORDER"))
            except (OSError, ValueError):
                pass
        if valid or stores:
            continue
        code = [c for c in cands if (c.get("checks") or {}).get("code")]
        near = [c for c in cands if (c.get("checks") or {}).get("pct", 0) >= 60]
        best = max(cands, key=lambda c: (c.get("checks") or {}).get("pct", 0), default=None)
        rows.append({"mpn": mpn, "listings_seen": len(cands), "with_the_code_in_the_title": len(code), "look_alike_60pct": len(near),
                     "best_pct": (best or {}).get("checks", {}).get("pct", 0), "best_title": ((best or {}).get("title") or "")[:90],
                     "google_run": (S1_DIR / "google" / f"{mpn}.json").exists(), "shopping_run": (S1_DIR / "shopping" / f"{mpn}.json").exists()})
    if not rows:
        print("Every model with a saved search has at least one seller.")
        return
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    n = len(rows)
    a = sum(1 for r in rows if r["with_the_code_in_the_title"])
    b = sum(1 for r in rows if not r["with_the_code_in_the_title"] and r["look_alike_60pct"])
    c = n - a - b
    print(f"{n} models without seller (no valid eBay listing and no store read):")
    print(f"  {a} have eBay listings with the CODE of the model in the title, but they do not pass the filter (see best_title)")
    print(f"  {b} have only look-alike listings (60% or more, another code or color)")
    print(f"  {c} have nothing similar in eBay")
    print(f"  Google already run for {sum(r['google_run'] for r in rows)}; Google Shopping run for {sum(r['shopping_run'] for r in rows)}")
    print(f"Table saved in {csv_path} (open it in Excel).")


def stores_report(csv_path="STORES.csv"):
    """All the stores that the reader found (not eBay), for the review: the rows that are not sure are marked in the column "check"."""
    import csv
    rows, info = [], {}
    for f in sorted((S1_DIR / "read").glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in data.get("rows", []):
            if r.get("status") not in ("GO", "STOCK OUT", "NOT AVAILABLE", "PRE-ORDER"):
                continue
            ev = r.get("evidence") or ""
            why, prio = [], 3
            if "matched by the name" in ev:
                why.append("matched by the name: the code is not on the page")
                prio = 1  # the most risky: it can be another color or model
            if "(inferred)" in ev:
                why.append("status inferred")
                prio = min(prio, 2 if r.get("status") == "GO" else 3)  # a "GO" that is only inferred can be wrong; a "not available" inferred rarely
            if f.stem not in info:
                try:
                    m = get_model(f.stem, True)
                    info[f.stem] = (str(value(m, "color") or ""), str(m.get("title") or "")[:70])
                except Exception:
                    info[f.stem] = ("", "")
            rows.append({"priority": {1: "1 HIGH", 2: "2 MEDIUM", 3: "3 LOW"}[prio] if why else "OK", "model": f.stem, "model_color": info[f.stem][0], "model_title": info[f.stem][1],
                         "domain": r.get("domain"), "status": r.get("status"), "price": r.get("price"), "page_title": (r.get("title") or "")[:90],
                         "found_in": r.get("found_in"), "evidence": ev[:80], "check": "; ".join(why), "url": r.get("url")})
    if not rows:
        print("No store rows yet.")
        return
    rows.sort(key=lambda r: (r["priority"] == "OK", r["priority"], r["model"]))
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    cnt = {k: sum(1 for r in rows if r["priority"] == k) for k in ("1 HIGH", "2 MEDIUM", "3 LOW", "OK")}
    print(f"{len(rows)} store rows in {len({r['model'] for r in rows})} models. Priority to check: {cnt['1 HIGH']} HIGH (matched by the name), {cnt['2 MEDIUM']} MEDIUM (a GO that is only inferred), {cnt['3 LOW']} LOW (inferred not available / stock out), {cnt['OK']} OK.")
    print(f"Saved in {csv_path} (open it in Excel: the rows to check first are at the top).")


def google_model(mpn, from_static, depth=10, text=None, target="us"):
    model = get_model(mpn, from_static)
    text = text or f'{value(model, "brand")} {value(model, "scale")} {mpn} {model["title"]}'
    found, cost, seen = [], 0.0, set()
    for loc, dom, lang in TARGETS[target]:  # one call per country / domain; the same page found twice is kept once (the best rank)
        try:
            part, c = google_search(text, depth, loc, lang, dom)
        except RuntimeError as e:  # one target that fails does not stop the others
            print(f"  {dom:<14} {lang} location {loc}: FAILED ({e})")
            part, c = [], 0
            if dom != "google.com":  # maybe the country domain is what DataForSEO does not accept: the same country without the domain
                try:
                    part, c = google_search(text, depth, loc, lang, None)
                    print(f"  {dom:<14} the same location WITHOUT the domain worked: {len(part)} results")
                except RuntimeError as e2:
                    print(f"  {dom:<14} without the domain also FAILED ({e2})")
        cost += c or 0
        new = [r for r in part if r["url"] not in seen]
        seen.update(r["url"] for r in new)
        found += [{**r, "target": f"{dom} / {loc}"} for r in new]
        print(f"  {dom:<14} {lang} location {loc}: {len(part)} results, {len(new)} new")
    if os.getenv("DATAFORSEO_SANDBOX") == "1":
        print("  SANDBOX: free test, the results are SAMPLES made by DataForSEO and have nothing to do with the search. It only proves that the connection and the reading work.")
    print(f'{mpn}: "{text}"\n  {len(found)} Google results, cost US${round(cost, 4)}')
    rows = []
    for r in found:
        chk = check(model, r["title"], urllib.parse.unquote(r["url"]))
        rows.append({**r, "checks": chk})
        print(f'  {r["rank"]:>3} {"CODE" if chk["code"] else "----"} {r["domain"][:28]:<28} {r["title"][:80]}')
    bench = BENCH.get(mpn)
    if bench:
        hit = [d for d in bench if any(d in r["url"] for r in found)]
        print(f"  Sir's own Google list: {len(hit)} of {len(bench)} stores found by the API" + (f"; missing: {', '.join(d for d in bench if d not in hit)}" if len(hit) < len(bench) else ""))
    d = S1_DIR / "google"
    d.mkdir(parents=True, exist_ok=True)
    json.dump({"mpn": mpn, "text": text, "date": date.today().isoformat(), "cost": cost, "results": rows}, open(d / f"{mpn}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def get_model(mpn, from_static):
    if from_static:
        return static_model(mpn)
    import card_web_queries as q
    from pymongo import MongoClient
    _need("MONGO_URL")
    db = MongoClient(os.environ["MONGO_URL"])[os.getenv("DB_NAME", "prod_db")]
    return q.product(db, q._p(db).find_one({q.F["mpn"]: mpn})[q.F["pid"]])


def _index_mpn(d):
    """Adds to the demo data the lookup of every model by its MPN (the box 'enter a model'). Returns how many."""
    n = 0
    for k, v in list(d.items()):
        if k.startswith("/api/products/") and not k.endswith("/sellers") and "by-mpn" not in k and isinstance(v, dict) and v.get("mpn"):
            d[f"/api/products/by-mpn/{v['mpn']}"] = {"id": v["id"], "mpn": v["mpn"]}; n += 1
    return n


def index_demo():
    d = json.load(open(STATIC, encoding="utf-8")); n = _index_mpn(d)
    json.dump(d, open(STATIC, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{n} models can now be found by their MPN in the demo")


def check_listing(model, legacy_id, token):
    """Why is a listing (for example the one Sir found) in our results or not? Reads it from eBay by its item number and applies the rules."""
    it, last = None, None
    for market in MARKETS:
        req = urllib.request.Request("https://api.ebay.com/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + urllib.parse.quote(str(legacy_id)),
                                     headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": market})
        try:
            it = _call(req)
            break
        except SystemExit as e:
            last = e
    if it is None:
        raise last
    det = parse_details(it)
    price = it.get("price") or {}
    c = {"title": it.get("title", ""), "details": det}
    chk = check(model, c["title"], details_text(det))
    out = {"item": str(legacy_id), "title": c["title"], "url": it.get("itemWebUrl"), "seller": (it.get("seller") or {}).get("username"),
           "price": f'{price.get("value")} {price.get("currency")}', "stock": det.get("availability"), "coverage": det.get("coverage"),
           "mpn_in_details": det.get("mpn"), "color_in_details": det.get("color"), "checks": chk,
           "status": listing_status(c) if chk["product_ok"] else "NA", "in_saved_search": None}
    f = S1_DIR / f'{model["mpn"]}.json'
    if f.is_file():
        run = json.load(open(f, encoding="utf-8")); hit = next((x for x in run["candidates"] if str(legacy_id) in str(x["item"])), None)
        out["in_saved_search"] = {"query": hit["query"], "valid": hit["checks"]["product_ok"]} if hit else False
    return out


def check_item(mpn, legacy_id, from_static):
    model, token = get_model(mpn, from_static), ebay_token()
    o = check_listing(model, legacy_id, token)
    print(f'item {o["item"]}: {o["title"]}\n  seller: {o["seller"]} · price: {o["price"]} · stock: {o["stock"]} · ships to: {o["coverage"]} · '
          f'MPN/color in the details: {o["mpn_in_details"]} / {o["color_in_details"]}')
    print("  filter:", {k: o["checks"][k] for k in ("pct", "brand", "code", "color", "scale", "logic_ok", "product_ok")}, "-> status:", o["status"])
    s = o["in_saved_search"]
    print("  in our saved search:", "(no saved search)" if s is None else (f'yes (found by query {s["query"]}, valid: {s["valid"]})' if s else "NO: our eBay searches did not return it"))


def ebay_item(token, item_id, market=None):
    """Details of one listing: item specifics (MPN, color, scale), where it ships (coverage) and the return terms. None if eBay refuses it."""
    req = urllib.request.Request("https://api.ebay.com/buy/browse/v1/item/" + urllib.parse.quote(item_id, safe=""),
                                 headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": market or MARKETS[0]})
    try:
        it = json.load(urllib.request.urlopen(req, timeout=25))
    except urllib.error.HTTPError as e:
        print(f"   (details of {item_id}: eBay answered {e.code})")
        return None
    return parse_details(it)


def parse_details(it):
    aspects = {a.get("name"): a.get("value") for a in it.get("localizedAspects", [])}
    ship = it.get("shipToLocations") or {}
    inc = [r for r in ship.get("regionIncluded", [])]
    names = [r.get("regionName") for r in inc if r.get("regionName")]
    worldwide = any(r.get("regionType") == "WORLDWIDE" or r.get("regionName") == "Worldwide" for r in inc)
    coverage = (("Worldwide" if worldwide else ", ".join(names)) + (", some excludes" if ship.get("regionExcluded") else "")) if inc else None
    rt = it.get("returnTerms") or {}
    per = rt.get("returnPeriod") or {}
    returns = None if not rt else ("No returns" if rt.get("returnsAccepted") is False else
                                   (f'{per["value"]} {str(per.get("unit", "")).lower().replace("_", " ")}{"s" if per["value"] != 1 else ""}'.strip() if per.get("value") else "Accepted"))
    return {"coverage": coverage, "mpn": it.get("mpn") or aspects.get("MPN") or aspects.get("Manufacturer Part Number"),
            "color": it.get("color") or aspects.get("Color"), "scale": aspects.get("Scale"), "returns": returns,
            "availability": ((it.get("estimatedAvailabilities") or [{}])[0].get("estimatedAvailabilityStatus")),
            "aspects": dict(list(aspects.items())[:12])}


def enrich(token, model, run, cap=80):  # (it was 40: the models with more than 40 valid listings left the nearly-passing ones without details, e.g. 257290856210 of dolias101 in MX50604-152)
    """Details for the listings that passed (coverage, returns) and for the nearly-passing ones (Brand found, 60%+): their item specifics can settle them."""
    pick = [c for c in run["candidates"] if c["checks"]["product_ok"] or (c["checks"]["brand"] and c["checks"]["pct"] >= 60)][:cap]
    out = {}
    for c in pick:
        if (d := ebay_item(token, c["item"], c.get("market"))):
            out[c["item"]] = d
    return out


def search_model(model, token, stop=False, details=True, exact=False, log=print):
    """The whole S1 search of one model (queries A to L, details, rules). Returns the run; saving is up to the caller."""
    per_query = {}
    for letter, keys in QUERIES.items():
        text = send_text(query_text(model, keys), exact)
        per_query[letter] = ebay_search(token, text)
        ok = [c for c in per_query[letter] if check(model, c["title"])["product_ok"]]
        log(f'query {letter}: "{text}" -> {len(per_query[letter])} results, {len(ok)} valid')
        if stop and ok:
            break  # only with --stop-early: Sir wants ALL the queries run (the more valid sellers, the better)
    run = build_run(model, per_query, example=False, exact=exact)
    if details:
        found = enrich(token, model, run)
        log(f"details read for {len(found)} listings")
        for got in per_query.values():
            for c in got:
                if c["item"] in found:
                    c["details"] = found[c["item"]]
        run = build_run(model, per_query, example=False, exact=exact)
    return run


def demo_mpns(mark):
    """The MPNs of every model of a mark in the demo data."""
    d = json.load(open(STATIC, encoding="utf-8"))
    return sorted({v["mpn"] for k, v in d.items() if k.startswith("/api/products/") and not k.endswith("/sellers") and "by-mpn" not in k
                   and isinstance(v, dict) and v.get("mpn") and v.get("mark") == mark})


DEMO_URL = "https://ravienx.github.io/card_web/"


def links(mpns):
    """The exact demo addresses of some models, to send to Sir."""
    d = json.load(open(STATIC, encoding="utf-8"))
    for mpn in mpns:
        m = static_model(mpn)
        sid = m["id"]
        pid = urllib.parse.quote(sid, safe=".-_")
        sellers = d.get(f"/api/products/{sid}/sellers")
        have = "NOT in the demo data" if sellers is None else f'{len(sellers)} sellers, {sum(1 for x in sellers if x.get("status") == "available")} with FIND'
        print(f'{mpn}  {m.get("title", "")}')
        print(f'  in the demo data: {have} | S1 run saved: {"yes" if f"/api/s1/{sid}" in d else "NO"} | pictures: {len(m.get("pictures") or [])}')
        print(f"  card:    {DEMO_URL}#/product/{pid}")
        print(f"  sellers: {DEMO_URL}#/product/{pid}/sellers")
        print(f"  S1:      {DEMO_URL}#/s1/{pid}")


def show_valid(mpn, limit=60):
    """The listings that passed for one model, from the saved run (no eBay calls): to check by eye that they are the right model."""
    run = json.load(open(S1_DIR / f"{mpn}.json", encoding="utf-8"))
    m = run["model"]
    print(f'{mpn}: {" ".join(str(m[k]) for k in ("model", "version", "body_style", "year", "color") if m.get(k))}  | sites {len(run.get("markets", ["EBAY_US"]))}')
    ok = [c for c in run["candidates"] if c["checks"]["product_ok"]]
    for c in ok[:limit]:
        print(f'  {c["status"]:<8} {"CODE" if c["checks"]["code"] else "----"} {c["checks"]["pct"]:>3}%  {str(c["seller"])[:18]:<18} {str(c.get("market", "EBAY_US"))[5:]:<3} {c["price"]} {c["currency"]}  {c["title"][:95]}')
    print(f'{len(ok)} valid, {len({c["seller"] for c in ok})} different sellers, {sum(1 for c in ok if c["checks"]["code"])} with the code in the title or the details')


def clean_link(u):
    """The exact page without the tracking: an eBay link is ebay.xx/itm/<number> (the _skw / hash parts hold OUR search words); the others lose srsltid, utm_*, gclid, fbclid."""
    if not u or not str(u).startswith(("http://", "https://")):
        return u
    p = urllib.parse.urlparse(u)
    m = re.match(r"^(/itm/\d+)", p.path)
    if "ebay." in p.netloc and m:
        return f"{p.scheme}://{p.netloc}{m.group(1)}"
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not re.match(r"^(srsltid|utm_|gclid|fbclid)", k, re.I)]
    return urllib.parse.urlunparse(p._replace(query=urllib.parse.urlencode(q)))


def sell_docs(mpn, rows, now=None, run_id=None):
    """The documents of ONE search run for SELL_db (prod_db.sell_db, insert-only): the SAME rows as the sellers card of the demo, with the field codes of the schema:
    B1 MPN, PR1 "TODAY", PR2 search date, PR3 status, PR4 price as shown, PR5 price US$, SC1 link, SC2 eBay item number, SC3 seller, SC4 shipping, SC5 point of sale,
    SC8 return time, TF4 located in. CARD_web reads them with card_web_queries.sellers(). An empty run writes one marker so the old run is not shown as current."""
    now = now or datetime.now(timezone.utc)
    run_id = run_id or uuid.uuid4().hex
    base = {"B1": mpn, "PR1": "TODAY", "PR2": now.strftime("%y%m%d"), "_search_run_id": run_id, "_search_run_timestamp": now.isoformat(), "_inserted_by": "s1_query"}
    docs = []
    # the schema has ACTIVE (the card says Get), PRE-ORDER, ENDED, STOCK OUT, NOT AVAILABLE: a store with stock (GO) is ACTIVE
    for x in rows:
        m = re.match(r"^v1_(\d+)_0$", str(x.get("id", ""))) or re.match(r"^ebay_(\d+)$", str(x.get("id", "")))  # the ids of the demo: v1_<item>_0 (eBay search) and ebay_<item> (read by item number)
        docs.append({**base, "_status": "Approved", "PR3": "ACTIVE" if x.get("status") == "available" else x["status_label"], "PR4": x.get("price_label"), "PR5": x.get("price_usd"), "SC1": clean_link(x.get("url")),
                     "SC2": (m.group(1) if x.get("channel") == "ebay" and m else None), "SC3": x.get("name"), "SC4": x.get("shipping"),
                     "SC5": x.get("channel") or "ebay", "SC6": x.get("condition"), "SC8": x.get("returns"), "TF4": x.get("located_in"), "_source": x.get("source")})
    return docs or [{**base, "_status": "Empty"}]


def publish(mpn, write=False, quiet=False):
    """python s1_query.py publish --mpn MX50604-152            -> DRY RUN: shows what would be written (no database is touched)
       python s1_query.py publish --mpn MX50604-152 --write    -> inserts it into SELL_db (needs MONGO_WRITE_URL, a user with write on prod_db.sell_db)"""
    f = S1_DIR / f"{mpn}.json"
    run = json.load(open(f, encoding="utf-8")) if f.is_file() else None
    rows = sellers_for_demo(run, mpn)
    docs = sell_docs(mpn, rows)
    by = collections.Counter(d.get("PR3", "(empty run)") for d in docs)
    print(f"{mpn}: {len(docs)} documents for SELL_db  {dict(by)}")
    if not quiet:
        for d in docs[:3]:
            print("  ", {k: v for k, v in d.items() if v not in (None, "")})
    if not write:
        if not quiet:
            print("DRY RUN: nothing was written. Add --write to insert them.")
        return docs
    url = os.environ.get("MONGO_WRITE_URL") or os.environ.get("MONGO_URL")
    if not url:
        raise SystemExit("Missing environment variable MONGO_WRITE_URL (the connection string of a user with write on prod_db.sell_db). Set it in the terminal; never in a file or in the chat.")
    try:
        from pymongo import MongoClient
    except ImportError:
        raise SystemExit("pip install pymongo[srv]")
    coll = MongoClient(url)[os.getenv("DB_NAME", "prod_db")][os.getenv("SELL_COLLECTION", "sell_db")]
    res = coll.insert_many(docs)
    print(f"inserted {len(res.inserted_ids)} documents in {coll.full_name} (insert-only: the previous runs stay as history)")
    return docs


def publish_all(mark="Ferrari", write=False):
    """python s1_query.py publish-all                 -> DRY RUN for every model of the mark that has sellers (nothing is written)
       python s1_query.py publish-all --write         -> inserts them all into SELL_db (needs MONGO_WRITE_URL); insert-only, the old runs stay as history.
    One search run (one _search_run_id) per model, as publish does for one model."""
    total, models, empty = 0, 0, []
    for mpn in demo_mpns(mark):
        docs = publish(mpn, write, quiet=True)
        if docs and docs[0].get("_status") == "Empty":
            empty.append(mpn)
        else:
            models += 1
            total += len(docs)
    print(f"{models} models with sellers, {total} documents" + (" inserted" if write else " (DRY RUN: nothing was written; add --write)") + (f"; {len(empty)} models without sellers (empty-run marker): {', '.join(empty)}" if empty else ""))


def b20_items(run, per_seller=3):
    """The eBay numbers for B20 (Sir 261103): every seller that is different goes in; when a seller has several listings, only its 3 cheapest (in US$). Sellers in the order of their cheapest listing."""
    by = collections.defaultdict(list)
    for c in run["candidates"]:
        if c["checks"]["product_ok"] and re.search(r"\|(\d+)\|", str(c["item"])):
            by[c["seller"]].append(c)
    out = []
    for seller, cs in by.items():
        cs.sort(key=lambda c: c.get("price_usd") if c.get("price_usd") is not None else 1e12)
        out += [(seller, re.search(r"\|(\d+)\|", str(c["item"])).group(1), c.get("price_usd")) for c in cs[:per_seller]]
    return sorted(out, key=lambda x: (x[2] if x[2] is not None else 1e12))


def show_b20(mpn):
    run = json.load(open(S1_DIR / f"{mpn}.json", encoding="utf-8"))
    items = b20_items(run)
    print(f"{mpn}: {len({i[0] for i in items})} sellers, {len(items)} eBay numbers for B20")
    for seller, num, usd in items:
        print(f"  {seller:<22} {num}  {'' if usd is None else 'US$ ' + format(usd, '.2f')}")
    print("B20: " + "; ".join(i[1] for i in items))


def summary(mark):
    """Valid sellers per model, from the saved runs (no eBay calls)."""
    rows, missing = [], 0
    for mpn in demo_mpns(mark):
        f = S1_DIR / f"{mpn}.json"
        if not f.is_file():
            missing += 1
            continue
        run = json.load(open(f, encoding="utf-8"))
        m = run["model"]
        live = [c for c in run["candidates"] if c["checks"]["product_ok"] and c["status"] == "ACTIVE"]
        rows.append((run["stats"]["valid"], len(live), mpn, " ".join(v for v in (m["model"], m["version"], m["body_style"], m["year"], m["color"]) if v), run["generated_at"],
                     len({c["seller"] for c in live}), len(run.get("markets", ["EBAY_US"]))))
    for valid, active, mpn, label, day, sellers, mk in sorted(rows, reverse=True):
        print(f"{mpn:<14} valid {valid:>3}  with stock {active:>3}  different sellers {sellers:>3}  sites {mk}  {label}  ({day})")
    print(f"{len(rows)} models run, {sum(1 for r in rows if r[0])} with valid sellers, {sum(1 for r in rows if r[1])} with stock, {missing} not run yet")


def run_all(mark, limit=None, redo=False, dry=False, details=True, exact=False):
    """Real S1 run of every model of one mark, saved in the demo with its sellers. A model that already has a saved run is skipped (unless --redo),
    so after a stop (eBay daily limit, closed window) the same command continues where it stopped."""
    mpns = demo_mpns(mark)
    def done(m):
        f = S1_DIR / f"{m}.json"
        return f.is_file() and set(json.load(open(f, encoding="utf-8")).get("markets", ["EBAY_US"])) == set(MARKETS)
    todo = [m for m in mpns if redo or not done(m)]
    print(f"{mark}: {len(mpns)} models in the demo, {len(mpns) - len(todo)} already run with {','.join(MARKETS)}, {len(todo)} to run (about {len(MARKETS) * 12 + 40} eBay calls each)")
    if dry or not todo:
        return
    todo = todo[:limit] if limit else todo
    token = ebay_token()
    for i, mpn in enumerate(todo, 1):
        model = static_model(mpn)
        run = search_model(model, token, False, details, exact, log=lambda t: None)
        save(run, model["id"], True, True, add=True)
        print(f"[{i}/{len(todo)}] {mpn}: {run['stats']}", flush=True)
    print("done. Now: cd .. and npm run dev:demo to look at it, then git add / commit / push")


def run_live(mpn, stop=False, from_static=False, to_demo=False, sellers=False, details=True, exact=False):
    model, token = get_model(mpn, from_static), ebay_token()
    print(f'{model["mpn"]}: {model["title"]}')
    run = search_model(model, token, stop, details, exact, log=lambda t: print("  " + t))
    save(run, model["id"], to_demo, sellers, add=True)
    print("saved:", S1_DIR / f"{mpn}.json", "(and the demo data)" if to_demo else "")
    print("  ", run["stats"])
    for c in run["candidates"][:25]:
        d = c.get("details") or {}
        print(f'   {"VALID  " if c["checks"]["product_ok"] else "invalid"} {c["checks"]["pct"]:>3}%  {c["seller"]}  {c["price"]} {c["currency"]}  '
              f'{"[by details] " if c["checks"].get("via_details") else ""}{d.get("coverage") or ""}  {c["title"][:55]}')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo-sample")
    sub.add_parser("index-demo")
    c = sub.add_parser("check"); c.add_argument("--mpn", required=True); c.add_argument("--item", required=True, help="the eBay item number (the number in the address of the listing)")
    c.add_argument("--from-static", action="store_true"); c.add_argument("--markets", help="the eBay sites to search, for example US,GB,DE,FR,IT,ES (default US; more sites = more eBay calls)")
    fi = sub.add_parser("find"); fi.add_argument("--text", required=True, help="the search text, for example MX50604-151"); fi.add_argument("--item", required=True)
    fi.add_argument("--markets", help="the eBay sites to search, for example US,GB,DE,FR,IT,ES (default US)")
    tf = sub.add_parser("tinyfish"); tf.add_argument("--mpn", required=True); tf.add_argument("--from-static", action="store_true")
    tf.add_argument("--text", help="one search text only (default: two broad searches)"); tf.add_argument("--bare", action="store_true", help="also search the MPN alone (it brings motorcycle and car parts)")
    rd = sub.add_parser("read"); rd.add_argument("--mpn", required=True); rd.add_argument("--from-static", action="store_true"); rd.add_argument("--limit", type=int, default=45); rd.add_argument("--firecrawl", action="store_true", help="the pages that TinyFish cannot read (bot_blocked) are read with Firecrawl (needs FIRECRAWL_API_KEY; 1 credit each)"); rd.add_argument("--stealth", action="store_true", help="Firecrawl with the stealth proxy (about 5 credits per page) for the shops that still block"); rd.add_argument("--fc-limit", type=int, default=10, help="most pages sent to Firecrawl in one run"); rd.add_argument("--no-ebay", action="store_true", help="do not read by item number the eBay listings that the web searches found"); rd.add_argument("--ebay-limit", type=int, default=20, help="most eBay listings read in one run (1 eBay call each)"); rd.add_argument("--to-demo", action="store_true", help="after reading, put the stores in the demo Sellers card (the same as the merge command)"); rd.add_argument("--show", help="print the text that was read of the stores whose address contains this (several separated by commas, or all)")
    mg = sub.add_parser("merge"); mg.add_argument("--mpn"); mg.add_argument("--mark", default="Ferrari", help="without --mpn: every model of this mark that has a saved run or a page reading")
    sh = sub.add_parser("shopping", help="test of Google Shopping (Merchant API of DataForSEO) as a source of sellers"); sh.add_argument("--mpn", required=True); sh.add_argument("--from-static", action="store_true")
    sh.add_argument("--target", choices=sorted(TARGETS), default="europe"); sh.add_argument("--priority", type=int, choices=(1, 2), default=2, help="2 = high (faster, double price); 1 = normal (up to 45 minutes)")
    sh.add_argument("--no-sellers", action="store_true", help="only the products, without the second step (the sellers)")
    sub.add_parser("nosellers", help="why the models without sellers have none (table NO_SELLERS.csv)")
    sub.add_parser("stores", help="all the stores found, with the uncertain ones marked (table STORES.csv)")
    gg = sub.add_parser("google"); gg.add_argument("--mpn", required=True); gg.add_argument("--from-static", action="store_true")
    gg.add_argument("--target", choices=sorted(TARGETS), default="us", help="chile = ONLY to compare with what Sir sees when he searches (he said: do not use Google for Chile for the data); us = google.com from the USA; europe = google.com from 6 European countries; world = the country domains (google.it, google.de ...); all = the three (Sir 261102)")
    gg.add_argument("--depth", type=int, default=10, help="results to read (10 = one page = US$0.002; 20 = two pages)"); gg.add_argument("--text", help="search text (default: brand scale MPN and the model name)")
    vl = sub.add_parser("valid"); vl.add_argument("mpn")
    lk = sub.add_parser("links"); lk.add_argument("mpns", nargs="+")
    b2 = sub.add_parser("b20"); b2.add_argument("mpns", nargs="+")
    pb = sub.add_parser("publish"); pb.add_argument("--mpn", required=True); pb.add_argument("--write", action="store_true")
    pa = sub.add_parser("publish-all"); pa.add_argument("--mark", default="Ferrari"); pa.add_argument("--write", action="store_true")
    rb = sub.add_parser("rebuild-all"); rb.add_argument("--mark", default="Ferrari")
    sub.add_parser("fix-history")
    sm = sub.add_parser("summary"); sm.add_argument("--mark", default="Ferrari")
    ra = sub.add_parser("run-all"); ra.add_argument("--mark", default="Ferrari")
    ra.add_argument("--limit", type=int, help="run only this many models now (the rest later)")
    ra.add_argument("--redo", action="store_true", help="also the models that already have a run")
    ra.add_argument("--dry-run", action="store_true", help="only count the models (no eBay calls)")
    ra.add_argument("--no-details", action="store_true"); ra.add_argument("--exact", action="store_true"); ra.add_argument("--markets", help="the eBay sites to search, for example US,GB,DE,FR,IT,ES (default US; more sites = more eBay calls)")
    for name in ("queries", "run", "rebuild"):
        r = sub.add_parser(name); r.add_argument("--mpn", required=True)
        r.add_argument("--from-static", action="store_true", help="take the model from the demo data (no MONGO_URL needed)")
        if name in ("run", "rebuild"):
            r.add_argument("--update-demo", action="store_true", help="also put the run in the demo data")
            r.add_argument("--sellers-to-demo", action="store_true", help="with --update-demo: the demo sellers card shows the listings that passed")
        if name == "run":
            r.add_argument("--markets", help="the eBay sites to search, for example US,GB,DE,FR,IT,ES (default US; more sites = more eBay calls)")
            r.add_argument("--stop-early", action="store_true", help="stop at the first query that gives a valid product (default: run A to L)")
            r.add_argument("--no-details", action="store_true", help="do not read the detail of each listing (fewer eBay calls)")
            r.add_argument("--exact", action="store_true", help='send each word in quotes ("MX50604-151" "1:43" ...): eBay does not expand the keywords')
    a = ap.parse_args()
    if getattr(a, "markets", None):
        set_markets(a.markets)
    if a.cmd == "demo-sample":
        demo_sample()
    elif a.cmd == "index-demo":
        index_demo()
    elif a.cmd == "check":
        check_item(a.mpn, a.item, a.from_static)
    elif a.cmd == "read":
        read_pages(a.mpn, a.from_static, a.limit, a.show, a.firecrawl, a.stealth, a.fc_limit, a.to_demo, not a.no_ebay, a.ebay_limit)
    elif a.cmd == "merge":
        merge_demo([a.mpn] if a.mpn else demo_mpns(a.mark))
    elif a.cmd == "tinyfish":
        tinyfish_model(a.mpn, a.from_static, a.text, a.bare)
    elif a.cmd == "stores":
        stores_report()
    elif a.cmd == "nosellers":
        nosellers_report()
    elif a.cmd == "shopping":
        shopping_model(a.mpn, a.from_static, a.target, a.priority, not a.no_sellers)
    elif a.cmd == "google":
        google_model(a.mpn, a.from_static, a.depth, a.text, a.target)
    elif a.cmd == "valid":
        show_valid(a.mpn)
    elif a.cmd == "find":
        find_item(a.text, a.item)
    elif a.cmd == "fix-history":
        fix_history()
    elif a.cmd == "rebuild-all":
        rebuild_all(a.mark)
    elif a.cmd == "links":
        links(a.mpns)
    elif a.cmd == "publish":
        publish(a.mpn, a.write)
    elif a.cmd == "publish-all":
        publish_all(a.mark, a.write)
    elif a.cmd == "b20":
        for m_ in a.mpns:
            show_b20(m_)
    elif a.cmd == "summary":
        summary(a.mark)
    elif a.cmd == "run-all":
        run_all(a.mark, a.limit, a.redo, a.dry_run, not a.no_details, a.exact)
    elif a.cmd == "rebuild":
        rebuild(a.mpn, a.from_static, a.update_demo, a.sellers_to_demo)
    elif a.cmd == "queries":  # no network: only shows the search texts
        m = get_model(a.mpn, a.from_static); print(m["title"]); [print(f"  {k}: {query_text(m, v)}") for k, v in QUERIES.items()]
    else:
        run_live(a.mpn, stop=a.stop_early, from_static=a.from_static, to_demo=a.update_demo, sellers=a.sellers_to_demo, details=not a.no_details, exact=a.exact)