"""NEW MODELS: find the models that are NOT in PROD_db yet (Sir 261109: "any new model found should be entered to PROD_db, that way it is sent to CARDS correctly").

The code of a Matrix model:  MX 4 1308 - 031
    MX = brand abbreviation (B1.a, brand N2) | 4 = brand series (B1.b) | 1308 = mark code (B1.c, mark M1) | 031 = model description code (B1.d)
    series: 1 = 10000 Series European Cars, 2 = 20000 USA Cars, 3 = 30000 Economy Cars, 4 = 40000 Exclusive Cars, 5 = (Sir: "etc")
FAMILY = prefix + series + mark (MX41308).  Procedure of Sir (B): for each family, look for the codes AFTER the last known one (his example: MX10201-061 is 20 codes after -041)
and, for each mark, the OTHER series digits (MX1 to MX5, from -011).  Sources (A): eBay (one search per code), the posts of diecastsociety.com (never a seller).

    python new_models.py plan   --xlsx PROD_db.xlsx                  no network: families, codes to look for, calls and cost
    python new_models.py b1     --xlsx PROD_db.xlsx                  B1.a to B1.d of every row (the new fields of the file), in a small Excel to paste
    python new_models.py selftest --xlsx PROD_db.xlsx --n 40         does the method find models that we KNOW? (eBay)
    python new_models.py probe  --xlsx PROD_db.xlsx --max-calls 4000 looks for the new codes in eBay (stops at the budget; the next run continues)
    python new_models.py diecast --xlsx PROD_db.xlsx --pages 3       reads the posts of diecastsociety.com
    python new_models.py export --xlsx PROD_db.xlsx                  NEW_FOUND.xlsx in the layout of PROD_db, ready to review and paste into PROD_db (nothing is written in any database)
Keys: EBAY_APP_ID, EBAY_CERT_ID in the terminal (never in a file).
"""
import argparse
import collections
import datetime
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE / "new_found"
CODE = re.compile(r"^(MX[A-Z]?)(\d)(\d{4})-(\d{3})$")
CODE_IN_TEXT = re.compile(r"\b(MX[A-Z]?\d{5})\s*-\s*(\d{3})\b", re.I)
SERIES = {"1": "10000 Series European Cars", "2": "20000 Series USA Cars", "3": "30000 Series Economy Cars", "4": "40000 Series Exclusive Cars", "5": "50000 Series (to define)"}


def flat(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def load_prod_db(xlsx):
    """The models of PROD_db (the Excel of Process 2): MPNs, mark names, and the header rows (to write the new models with the same layout)."""
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, data_only=True).worksheets[0]
    hdr = {c.value: c.column for c in ws[3] if c.value}
    rows, known = [], set()
    for r in range(6, ws.max_row + 1):
        g = lambda k: ws.cell(r, hdr[k]).value if k in hdr else None
        mpn = g("B1")
        if not mpn:
            continue
        rows.append({"row": r, "B1": str(mpn).strip(), "M1": g("M1"), "N2": g("N2"), "B8.b": g("B8.b")})
        for k in ("B1", "B2", "B3"):
            if g(k):
                known.add(flat(g(k)))
    return ws, hdr, rows, known


def parse(mpn):
    m = CODE.match(str(mpn).strip().upper())
    return m.groups() if m else None  # (prefix, series, mark, seq)


def plan_codes(rows, known, after=30, other_series=True):
    fam, marks, mark_name = collections.defaultdict(list), collections.defaultdict(set), collections.defaultdict(collections.Counter)
    for x in rows:
        p = parse(x["B1"])
        if p:
            pre, ser, mark, seq = p
            fam[(pre, ser, mark)].append(int(seq))
            marks[mark].add(ser)
            if x["M1"]:
                mark_name[mark][str(x["M1"])] += 1
    codes = {}
    for (pre, ser, mark), seqs in fam.items():
        for s in range(max(seqs) + 1, min(999, max(seqs) + after) + 1):
            c = f"{pre}{ser}{mark}-{s:03d}"
            if flat(c) not in known:
                codes[c] = {"why": f"after the last known of {pre}{ser}{mark} (-{max(seqs):03d})"}
    if other_series:
        for mark, have in marks.items():
            for ser in "12345":
                if ser in have:
                    continue
                for s in range(11, 11 + after):
                    c = f"MX{ser}{mark}-{s:03d}"
                    if flat(c) not in known:
                        codes[c] = {"why": f"series MX{ser} of the mark {mark} (known series: {','.join(sorted(have))})"}
    names = {m: c.most_common(1)[0][0] for m, c in mark_name.items()}
    return fam, marks, names, codes


def cmd_plan(a):
    _, _, rows, known = load_prod_db(a.xlsx)
    fam, marks, names, codes = plan_codes(rows, known, a.after, not a.no_other_series)
    odd = [x["B1"] for x in rows if not parse(x["B1"])]
    n_mk = len(a.markets.split(","))
    print(f"PROD_db: {len(rows)} models | with the pattern MX[R]-series-mark-seq: {len(rows) - len(odd)} | other formats: {len(odd)} (e.g. {odd[:5]})")
    print(f"families (prefix+series+mark): {len(fam)} | marks: {len(marks)} | marks with more than one series: {sum(1 for v in marks.values() if len(v) > 1)}")
    after = sum(1 for c, v in codes.items() if v["why"].startswith("after"))
    print(f"codes to look for: {len(codes)}  ({after} after the last known, {len(codes) - after} in the other series), {a.after} per family")
    print(f"eBay calls: {len(codes) * n_mk} ({len(codes)} codes x {n_mk} eBay site(s))  -> {len(codes) * n_mk / 5000:.1f} days with the free limit of 5,000 per day")
    WORK.mkdir(exist_ok=True)
    json.dump({"codes": codes, "names": names}, open(WORK / "plan.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"saved {WORK / 'plan.json'}")
    for c in list(codes)[:5]:
        print("  e.g.", c, "|", codes[c]["why"])


def cmd_b1(a):
    import openpyxl
    _, _, rows, _ = load_prod_db(a.xlsx)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "B1_parts"
    ws.append(["row in PROD_db", "B1 (MPN)", "B1.a Brand abbreviation", "B1.b Brand series", "B1.c Mark code", "B1.d Model description code", "series meaning", "check"])
    for x in rows:
        p = parse(x["B1"])
        ws.append([x["row"], x["B1"]] + (list(p[:1]) + [p[1], p[2], p[3], SERIES.get(p[1], "?"), "ok"] if p else [None, None, None, None, None, "other format: to review"]))
    out = HERE / "B1_parts.xlsx"
    wb.save(out)
    print(f"{out}: {len(rows)} rows, {sum(1 for x in rows if parse(x['B1']))} parsed, {sum(1 for x in rows if not parse(x['B1']))} to review")


def _probe_one(token, code, per):
    import s1_query as q
    got = q.ebay_search(token, code, limit=per)
    hits = [c for c in got if flat(code) in flat(c.get("title", ""))]
    return {"code": code, "n": len(got), "hits": [{"title": c["title"], "url": c.get("url"), "seller": c.get("seller"), "price": c.get("price"), "currency": c.get("currency")} for c in hits[:5]],
            "n_hits": len(hits), "date": datetime.date.today().isoformat()}


def cmd_probe(a):
    import s1_query as q
    _, _, rows, known = load_prod_db(a.xlsx)
    _, _, names, codes = plan_codes(rows, known, a.after, not a.no_other_series)
    WORK.mkdir(exist_ok=True)
    pf = WORK / "probes.json"
    done = json.load(open(pf, encoding="utf-8")) if pf.is_file() else {}
    todo = [c for c in codes if c not in done]
    q.set_markets(a.markets)
    token = q.ebay_token()
    calls, found = 0, 0
    per_code = len(q.MARKETS)
    print(f"{len(codes)} codes to look for, {len(done)} already done, {len(todo)} left. Budget: {a.max_calls} calls ({per_code} per code).")
    for c in todo:
        if calls + per_code > a.max_calls:
            print("budget reached: run it again tomorrow, it continues where it stopped.")
            break
        done[c] = _probe_one(token, c, a.per)
        calls += per_code
        if done[c]["n_hits"]:
            found += 1
            print(f"  FOUND {c}  {done[c]['hits'][0]['title'][:70]}")
        if calls % 100 == 0:
            json.dump(done, open(pf, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(done, open(pf, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{calls} calls, {found} codes found in this run, {sum(1 for v in done.values() if v['n_hits'])} in total. Next: python new_models.py export --xlsx ...")


def cmd_selftest(a):
    import s1_query as q
    _, _, rows, _ = load_prod_db(a.xlsx)
    mine = [x["B1"] for x in rows if parse(x["B1"])]
    random.seed(7)
    sample = random.sample(mine, min(a.n, len(mine)))
    q.set_markets(a.markets)
    token = q.ebay_token()
    ok = 0
    for c in sample:
        r = _probe_one(token, c, a.per)
        ok += 1 if r["n_hits"] else 0
        print(f"  {'found    ' if r['n_hits'] else 'NOT FOUND'} {c}")
    print(f"\nrecall of the method on codes that we KNOW exist: {ok} of {len(sample)} ({100 * ok // max(1, len(sample))}%).")
    print("A code that eBay does not show can still exist (it is not sold in eBay): that is why the posts of diecastsociety are the second source.")


def fetch_raw(url, timeout=20):
    import urllib.request
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}), timeout=timeout)
        return r.read(2_500_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Exception as e:
        print("  no page:", url, type(e).__name__)
        return None


def diecast_scan(known, base="https://diecastsociety.com", pages=3, max_posts=60, fetch=fetch_raw):
    """The posts of the category Matrix Scale Models: the codes that are NOT in PROD_db, with the name written next to them, the post and its pictures (links only)."""
    import s1_query as q
    cat = f"{base}/category/matrix-scale-models/"
    posts = []
    for u in [cat] + [f"{cat}page/{i}/" for i in range(2, pages + 1)]:
        raw = fetch(u)
        if raw:
            posts += re.findall(r'href="(' + re.escape(base) + r'/[a-z0-9-]+/)"', raw)
    posts = [p for p in dict.fromkeys(posts) if not re.search(r"/(category|tag|page|author|wp-)", p)][:max_posts]
    found = {}
    for u in posts:
        raw = fetch(u)
        if not raw:
            continue
        pg = q.html_to_page(raw, u)
        imgs = re.findall(r'src="(https?://[^"]+\.(?:jpg|jpeg|png))"', raw)
        imgs = [i for i in dict.fromkeys(imgs) if "wp-content/uploads" in i][:4]
        title = re.sub(r"\s*[-|].*$", "", pg["title"])
        for m in CODE_IN_TEXT.finditer(pg["text"]):
            code = f"{m.group(1).upper()}-{m.group(2)}"
            if flat(code) in known or code in found:
                continue
            tail = pg["text"][m.end(): m.end() + 90].split("\n")[0].strip(" -\u2013\u2014:|")
            if tail.startswith("/") or re.match(r"^[\s/]*X?(?:MX)?[A-Z]?\d{5}\s*-\s*\d{3}", tail, re.I):
                tail = ""  # the next thing is another code of the same list ("Product# A / B / C"), not a name: it stays empty for Sir
            found[code] = {"code": code, "name": tail, "source": "diecastsociety", "link": u, "post": title, "pictures": imgs, "date": datetime.date.today().isoformat()}
        # a typo in the post ("X51001-091" without the M) or a code that only appears in the name of the picture (MX51001-091.jpg)
        extra = [(f"MX{a}-{b}") for a, b in re.findall(r"(?<![A-Z0-9])X(\d{5})\s*-\s*(\d{3})\b", pg["text"])]
        extra += [f"{a.upper()}-{b}" for a, b in re.findall(r"(MX[A-Z]?\d{5})-(\d{3})\.(?:jpg|jpeg|png)", raw, re.I)]
        for code in dict.fromkeys(extra):
            if flat(code) in known or code in found:
                continue
            found[code] = {"code": code, "name": "", "source": "diecastsociety", "link": u, "post": title, "pictures": imgs, "date": datetime.date.today().isoformat()}
    return posts, found


def cmd_diecast(a):
    _, _, rows, known = load_prod_db(a.xlsx)
    WORK.mkdir(exist_ok=True)
    posts, found = diecast_scan(known, pages=a.pages, max_posts=a.max_posts)
    json.dump(found, open(WORK / "diecast.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(posts)} posts read, {len(found)} codes that are not in PROD_db. Saved {WORK / 'diecast.json'} (the pictures are saved as LINKS only)")
    for c, v in list(found.items())[:10]:
        print("  ", c, v["name"][:60], "|", v["link"])


# ---------------------------------------------------------------------------------------------------------------------
# Fields of the new models (Sir 261111: "try doing and if you have doubts, please let me know").
# Only the fields that a test on the 882 models of PROD_db showed as reliable are filled; the others stay empty for Sir.
#   B10 color  98% (it is what is written in the parentheses of the name)      M23 year  97.5% (a single year in the name)
#   M8 model   92% (a known model of the same mark, written in the name)      M15 coach builder  94% (same method)
#   M9, M10, M11 (version): 61% to 77%  -> NOT filled.
# ---------------------------------------------------------------------------------------------------------------------
COLOR_WORDS = set("red black blue green silver white grey gray yellow orange brown beige gold bronze maroon cream pink purple burgundy ivory turquoise azure tan bordeaux mango lilac violet salmon champagne copper teal navy wht yel blk metallic metal dark light pale bright deep".split())


MARK_CONVERTER = {"rolls-royce": "Rolls Royce"}  # Sir 261112: "Rolls Royce, but use a converter from Rolls-Royce into Rolls Royce". More names can be added here.


def mark_name(name):
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    return MARK_CONVERTER.get(n.lower(), n)


def learn(xlsx):
    """From PROD_db: mark code -> mark name, and the known models (M8) and coach builders (M15) of each mark."""
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, data_only=True).worksheets[0]
    H = {ws.cell(3, c).value: c for c in range(1, ws.max_column + 1) if ws.cell(3, c).value}
    L = {"mark_name": {}, "codes_of": {}, "M8": {}, "M15": {}}
    votes = collections.defaultdict(collections.Counter)
    for r in range(6, ws.max_row + 1):
        b1 = ws.cell(r, H["B1"]).value
        p = parse(b1) if b1 else None
        if not p:
            continue
        m1 = mark_name(ws.cell(r, H["M1"]).value)
        if not m1:
            continue
        votes[p[2]][m1] += 1
        L["codes_of"].setdefault(m1.lower(), set()).add(p[2])
        for f in ("M8", "M15"):
            v = ws.cell(r, H[f]).value
            v = "" if v is None else str(v).strip()
            if v and not v.startswith("<<"):
                L[f].setdefault(m1, set()).add(v)
    L["mark_name"] = {code: c.most_common(1)[0][0] for code, c in votes.items()}  # the name that most models of the mark have
    return L


def clean_name(name):
    return re.sub(r"\s+", " ", re.sub(r"^[\s\-\u2013\u2014:|]+", "", str(name or ""))).strip()


def _color(name):
    m = re.search(r"\(([^()]{2,40})\)\s*$", name)
    if m and any(w in COLOR_WORDS for w in re.split(r"[\s/\-]+", m.group(1).lower())):
        return m.group(1).strip()
    seg = name.split(",")[-1].strip() if "," in name else ""
    toks, out = seg.split(), []
    for t in reversed(toks):
        if all(x and x.lower() in COLOR_WORDS for x in re.split(r"[/\-]", t)):
            out.insert(0, t)
        else:
            break
    return " ".join(out) if out else None


def _year(name):
    if re.search(r"(?<!\d)(19|20)\d\d\s*-\s*(19|20)?\d\d(?!\d)", name):
        return None  # a range of years: not clear
    ys = set(re.findall(r"(?<![\d-])(19\d\d|20[0-3]\d)(?![\d-])", name))
    return int(ys.pop()) if len(ys) == 1 else None


def _dict_hit(name, cands):
    hits = [c for c in cands if re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", name, re.I)]
    if not hits:
        return None
    top = max(len(h) for h in hits)
    best = {h.lower(): h for h in hits if len(h) == top}
    return next(iter(best.values())) if len(best) == 1 else None


def enrich_fields(name, mark, L):
    """-> ({field: value}, [fields that were filled])."""
    name = clean_name(name)
    out = {}
    c = _color(name)
    if c:
        out["B10"] = c
    y = _year(name)
    if y:
        out["M23"] = y
    for f in ("M8", "M15"):
        h = _dict_hit(name, [x for x in L[f].get(mark, ()) if len(x) >= 3])  # a value of 1 or 2 letters ("S") is not reliable (88%)
        if h:
            out[f] = int(h) if f == "M8" and h.isdigit() else h
    return out


def fix_mark(code, name, L):
    """A mark code that is not in PROD_db (typo in the post, e.g. MX40693-053 for MX40603-053): it is changed only if the brand written in the name has
    exactly ONE mark code that differs in one digit. The original code is kept in a column and the row is marked to be verified."""
    p = parse(code)
    if not p or p[2] in L["mark_name"]:
        return code, None
    name_l = clean_name(name).lower()
    cands = set()
    for m1, codes in L["codes_of"].items():
        if name_l.startswith(m1 + " ") or name_l == m1:
            cands |= {c for c in codes if sum(a != b for a, b in zip(c, p[2])) == 1}
    if len(cands) == 1:
        new = f"{p[0]}{p[1]}{cands.pop()}-{p[3]}"
        return new, f"mark code {p[2]} is not in PROD_db; changed to {new[len(p[0]) + len(p[1]):len(p[0]) + len(p[1]) + 4]} (1 digit different, same brand): to verify"
    return code, f"mark code {p[2]} is not in PROD_db: to verify"


def cmd_export(a):
    import openpyxl
    ws, hdr, rows, known = load_prod_db(a.xlsx)
    L = learn(a.xlsx)
    names = plan_codes(rows, known, a.after, not a.no_other_series)[2]
    found = {}
    pf = WORK / "probes.json"
    if pf.is_file():
        for c, v in json.load(open(pf, encoding="utf-8")).items():
            if v["n_hits"]:
                h = v["hits"][0]
                found[c] = {"code": c, "name": h["title"], "source": "eBay", "link": h["url"], "n": v["n_hits"], "date": v["date"]}
    df = WORK / "diecast.json"
    if df.is_file():
        for c, v in json.load(open(df, encoding="utf-8")).items():
            if c in found:
                found[c]["source"] += " + diecastsociety"
                found[c]["link2"] = v["link"]
            else:
                found[c] = v
    out = openpyxl.Workbook()
    o = out.active
    o.title = "NEW_FOUND"
    cols = sorted(hdr.items(), key=lambda kv: kv[1])
    for r in (3, 4):  # the same header rows as PROD_db
        for k, c in cols:
            o.cell(r, c, ws.cell(r, c).value)
    extra = max(hdr.values()) + 2
    for i, h in enumerate(["SOURCE", "LINK of the source", "LINK 2", "found on", "listings seen", "status", "ORIGINAL CODE", "CHECK", "filled from the name"]):
        o.cell(3, extra + i, h)
    n = 0
    for c, v in sorted(found.items()):
        p = parse(c)
        if not p:
            continue
        n += 1
        r = 5 + n
        put = lambda k, val: o.cell(r, hdr[k], val) if k in hdr else None
        orig = c
        c, check = fix_mark(c, v.get("name"), L)
        p = parse(c)
        nm = clean_name(v.get("name"))
        mark = mark_name(names.get(p[2])) or L["mark_name"].get(p[2])
        put("B1", c); put("B1.a", p[0]); put("B1.b", p[1]); put("B1.c", p[2]); put("B1.d", p[3]); put("N2", "Matrix"); put("M1", mark); put("B8.b", nm)
        filled = enrich_fields(nm, mark, L)
        for k, val in filled.items():
            put(k, val)
        for i, val in enumerate([v.get("source"), v.get("link"), v.get("link2"), v.get("date"), v.get("n"), "NEW FOUND: to review", orig if orig != c else None, check, ", ".join(filled) or None]):
            o.cell(r, extra + i, val)
    out_path = HERE / "NEW_FOUND.xlsx"
    out.save(out_path)
    print(f"{out_path}: {n} new models (filled: B1, B1.a-d, N2, M1, B8.b and, when it is clear, B10, M23, M8, M15; M9-M11 are empty for you). Nothing was written in any database.")


def cmd_enrich(a):
    """Cleans and completes an existing NEW_FOUND.xlsx (no network): names, mark codes that are not in PROD_db, B10, M23, M8, M15."""
    import openpyxl, shutil
    L = learn(a.xlsx)
    src = Path(a.found)
    shutil.copy(src, src.with_name(src.stem + "_before_enrich.xlsx"))
    wb = openpyxl.load_workbook(src)
    ws = wb.worksheets[0]
    H = {ws.cell(3, c).value: c for c in range(1, ws.max_column + 1) if ws.cell(3, c).value}
    last = max(c for c in range(1, ws.max_column + 1) if ws.cell(3, c).value)
    for i, h in enumerate(["ORIGINAL CODE", "CHECK", "filled from the name"]):
        if h not in H:
            H[h] = last + 1 + i
            ws.cell(3, H[h], h)
    n = fixed = 0
    for r in range(6, ws.max_row + 1):
        code = ws.cell(r, H["B1"]).value
        if not code:
            continue
        n += 1
        name = clean_name(ws.cell(r, H["B8.b"]).value)
        ws.cell(r, H["B8.b"], name or None)
        new, check = fix_mark(code, name, L)
        if new != code:
            p = parse(new)
            ws.cell(r, H["ORIGINAL CODE"], code)
            for k, val in zip(("B1", "B1.a", "B1.b", "B1.c", "B1.d"), (new,) + tuple(p)):
                ws.cell(r, H[k], val)
            fixed += 1
        p = parse(new)
        mark = mark_name(ws.cell(r, H["M1"]).value) if new == code else None
        mark = mark or L["mark_name"].get(p[2])
        if mark:
            ws.cell(r, H["M1"], mark)
        filled = enrich_fields(name, mark, L)
        for k, val in filled.items():
            ws.cell(r, H[k], val)
        ws.cell(r, H["CHECK"], check)
        ws.cell(r, H["filled from the name"], ", ".join(filled) or None)
    wb.save(src)
    print(f"{src}: {n} models cleaned and completed; {fixed} mark code(s) corrected (to verify). A copy of the old file: {src.stem}_before_enrich.xlsx")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "b1", "selftest", "probe", "diecast", "export", "enrich"):
        sp = sub.add_parser(name)
        sp.add_argument("--xlsx", required=True)
        sp.add_argument("--found", default="NEW_FOUND.xlsx", help="enrich: the NEW_FOUND file to complete")
        sp.add_argument("--after", type=int, default=30, help="codes after the last known one (Sir's example: 20; I propose 30)")
        sp.add_argument("--no-other-series", action="store_true", help="do not look in the other series digits (MX1 to MX5) of each mark")
        sp.add_argument("--markets", default="US", help="eBay sites; every site multiplies the calls")
        sp.add_argument("--per", type=int, default=30, help="listings read per search")
        sp.add_argument("--max-calls", type=int, default=4000)
        sp.add_argument("--n", type=int, default=40)
        sp.add_argument("--pages", type=int, default=3)
        sp.add_argument("--max-posts", type=int, default=60)
    a = ap.parse_args()
    {"plan": cmd_plan, "b1": cmd_b1, "selftest": cmd_selftest, "probe": cmd_probe, "diecast": cmd_diecast, "export": cmd_export, "enrich": cmd_enrich}[a.cmd](a)