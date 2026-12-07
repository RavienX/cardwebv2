"""SEO for the live site. The React app is a single page, so the server writes what crawlers and link previews read
BEFORE any JavaScript runs: a page-specific <title>, description, canonical link, JSON-LD, and plain links/text inside #root
(React replaces them as soon as it starts). Also robots.txt and sitemap.xml. Everything comes from card_web_queries."""
import html
import os
import re as _re
import json
import re
import time
from urllib.parse import quote

import card_web_queries as q

NAME = "MODid"
HOME = ("1:43", "Matrix", "Ferrari")  # same as HOME in src/api.js
enc = lambda s: quote(str(s), safe="")
u = lambda *parts: "/" + "/".join(enc(p) for p in parts if p)
heading = lambda *parts: " / ".join(str(p) for p in parts if p)  # same path-style heading as src/labels.js


INFO = {  # footer pages: title, description, noindex (the legal texts are not written yet)
    "about": ("About us", "MODid is a digital catalog of scale model cars: marks, models and versions, with sellers worldwide.", False),
    "contact": ("Contact us", "Send us a message about a model, a seller or a link.", False),
    "privacy": ("Privacy Policy", "Privacy policy of MODid: what information we collect, how we use it and cookies.", False),
    "disclaimer": ("Disclaimer", "Disclaimer of MODid: general information, product information, affiliate disclosure and external links.", False),
}


def _models_path(t):
    return u("models", t["scale"], t["brand"], t["mark"], t["series"], t.get("subseries"))


def _crumbs(t, last=None):
    """[(label, path)] from the trail of q.product / the route; the last item is the page itself."""
    out = [(f"{t['scale']} {t['brand']}", "/"), (t["brand"], u("browse", t["scale"], t["brand"]))]
    if t.get("mark"):
        out.append((t["mark"], u("browse", t["scale"], t["brand"], t["mark"])))
    if t.get("series"):
        out.append((t["series"], u("browse", t["scale"], t["brand"], t["mark"], t["series"]) if t.get("subseries")
                    else _models_path(t)))
    if t.get("subseries"):
        out.append((t["subseries"], _models_path(t)))
    return out + ([last] if last else [])


def _page(title, description, h1, links=(), text=(), crumbs=(), extra=()):
    return {"title": title, "description": description, "h1": h1, "links": list(links), "text": list(text),
            "crumbs": list(crumbs), "jsonld": list(extra), "status": 200}


def page(db, segs):
    """The SEO data for a URL (list of path segments), or None when the card does not exist (-> HTTP 404)."""
    n, k = len(segs), (segs[0] if segs else "")
    if n == 1 and k in INFO:
        title, desc, noindex = INFO[k]
        pg = _page(f"{title} | {NAME}", desc, title)
        pg["noindex"] = noindex
        return pg
    if n == 0:
        home = page(db, ["browse", HOME[0], HOME[1]])  # the home page is the 1:43 Matrix card (marks)
        if home:
            return home
        data = q.scales_brands(db)
        links = [(f"{b['brand']} {s['scale']} ({b['count']} models)", u("browse", s["scale"], b["brand"]))
                 for s in data for b in s["brands"]]
        return _page(f"Scale model finder | {NAME}",
                     "Find scale models (" + ", ".join(s["scale"] for s in data) + ") by brand, series and model, "
                     "and see where to buy each one.", "Choose a scale and brand", links)
    if k == "browse" and 3 <= n <= 5:
        s, b, m, se = (segs[1:] + [None] * 4)[:4]
        t = {"scale": s, "brand": b, "mark": m, "series": se}
        if n == 3:
            rows = q.marks(db, s, b)
            links = [(f"{r['mark']} ({r['models']} models)", u("browse", s, b, r["mark"])) for r in rows]
        elif n == 4:
            rows = q.series(db, s, b, m)
            links = [(f"{r['series']} ({r['models']} models)",
                      u("browse", s, b, m, r["series"]) if r["has_subseries"] else u("models", s, b, m, r["series"]))
                     for r in rows]
        else:
            rows = q.subseries(db, s, b, m, se)
            links = [(f"{r['subseries']} ({r['models']} models)", u("models", s, b, m, se, r["subseries"])) for r in rows]
        if not rows:
            return None
        h = heading(f"{s} {b}", m, se)
        what = {3: "marks", 4: "series", 5: "subseries"}[n]
        pg = _page(f"{h} | {NAME}", f"Browse the {what} of {h}: {len(rows)} to choose from, "
                     f"{sum(r.get('models') or r.get('count', 0) for r in rows)} models in total.",
                     h, links, crumbs=_crumbs(t)[:-1] + [(_crumbs(t)[-1][0], "")])
        if n == 3 and (s, b) == HOME[:2]:
            pg["canonical"] = "/"  # the home page shows this same card
        return pg
    if k == "models" and 5 <= n <= 6:
        s, b, m, se = segs[1:5]
        sub = segs[5] if n == 6 else None
        rows = q.models(db, s, b, m, se, sub)
        if not rows:
            return None
        t = {"scale": s, "brand": b, "mark": m, "series": se, "subseries": sub}
        h = heading(f"{s} {b}", m, se, sub)
        go = sum(1 for r in rows if r["status"] == "GO")
        return _page(f"{h} | {NAME}", f"{len(rows)} scale models in {h}" + (f", {go} available to buy now." if go else "."),
                     h, [(f"{r['title']} ({r['status']})", u("product", r["id"])) for r in rows], crumbs=_crumbs(t))
    if k == "s1" and n == 1 and os.getenv("S1_PUBLIC") == "1":  # the box "enter a model": not indexed, off unless turned on
        pg = _page(f"S1 QUERY | {NAME}", "Enter a model to see its S1 QUERY and S2 FILTER.", "S1 QUERY + S2 FILTER")
        pg["noindex"] = True
        return pg
    if k == "s1" and n == 2 and os.getenv("S1_PUBLIC") == "1":  # S1 QUERY run of a model: not indexed, off unless turned on
        p = q.product(db, segs[1])
        if not p:
            return None
        pg = _page(f"S1 QUERY: {p['title']} | {NAME}", f"How the sellers of {p['title']} were found.", p["title"],
                   [("Sellers", u("product", p["id"], "sellers"))])
        pg["noindex"] = True
        return pg
    if k == "product" and n == 4 and segs[2] == "seller":  # SC7: depends on the visitor's choice, so it is not indexed
        p = q.product(db, segs[1])
        if not p:
            return None
        pg = _page(f"Seller selected: {p['title']} | {NAME}", f"Seller selected for {p['title']}.", p["title"],
                   [("Fact sheet", u("product", p["id"])), ("Sellers", u("product", p["id"], "sellers"))])
        pg["noindex"] = True
        return pg
    if k == "product" and n in (2, 3) and (n == 2 or segs[2] == "sellers"):
        p = q.product(db, segs[1])
        if not p:
            return None
        sellers = n == 3
        live = [x for x in q.sellers(db, p["id"]) if x["status"] == "available"] if sellers else []
        pr = p["prices"]
        facts = ", ".join(f"{a} {b}" for a, b in (("MPN", p["mpn"]), ("year", p["year_label"]), ("color", p["color"]),
                                                  ("coach builder", p["coachbuilder"])) if b)
        price = f"{pr['sellers']} seller(s) from US$ {pr['min']:.2f}" if pr["sellers"] and pr["min"] is not None \
            else "No seller listed right now"
        t = p["trail"]
        h1 = f"Where to buy {p['title']}" if sellers else p["title"]
        low = f" – from US$ {pr['min']:.2f}" if pr["sellers"] and pr["min"] is not None else ""
        mpn = f" {p['mpn']}" if p["mpn"] else ""
        seo_title = f"{'Buy ' if sellers else ''}{p['title']}{mpn}{low}"  # same rule as productTitle / sellersTitle in src/seo.js
        crumbs = _crumbs(t, (p["title"], u("product", p["id"]))) + ([("Sellers", "")] if sellers else [])
        if not sellers:
            crumbs[-1] = (p["title"], "")
        desc = (f"Where to buy {p['title']} ({p['scale']} {p['brand']}). {price}. {facts}." if sellers
                else f"{p['title']}: {p['scale']} {p['brand']} scale model. {facts}. {price}.")
        ld = [_product_ld(p, pr)]
        text = _facts(p) + [f"{x['name']}: {x['price_label']} on {x['channel']}, {x['condition']}" for x in live]
        if live:
            day = _day(live)
            text.append("Prices come from the sellers' own pages (eBay and other stores) and can change." + (f" Last checked: {day}." if day else ""))
        links = [("Find sellers", u("product", p["id"], "sellers"))] if not sellers else [("Fact sheet", u("product", p["id"]))]
        pg = _page(f"{seo_title} | {NAME}", desc, h1, links, text, crumbs, ld)
        if p.get("pictures"):
            pg["image"] = p["pictures"][0] + "?w=1200"
        return pg
    return None


def _day(sellers):
    """YYYY-MM-DD of the latest price check among these sellers (from _search_run_timestamp), or None."""
    days = [m.group(0) for x in sellers if (m := _re.match(r"\d{4}-\d{2}-\d{2}", str(x.get("checked_at") or "")))]
    return max(days) if days else None


def _facts(p):
    """The model facts as plain text (many AI crawlers do not run JavaScript)."""
    rows = (("Scale", p["scale"]), ("Brand", p["brand"]), ("Mark", p["mark"]), ("Series", p["series"]), ("Subseries", p["subseries"]),
            ("MPN", p["mpn"]), ("Casting name", p["title"]), ("Year", p["year_label"]), ("Color", p["color"]),
            ("Coach builder", p["coachbuilder"]))
    return [f"{k}: {v}" for k, v in rows if v]


def _product_ld(p, pr):
    d = {"@context": "https://schema.org", "@type": "Product", "name": p["title"], "sku": p["mpn"], "mpn": p["mpn"],
         "brand": {"@type": "Brand", "name": p["mark"] or p["brand"]}, "category": f"{p['scale']} scale model"}
    if p["color"]:
        d["color"] = p["color"]
    if p.get("pictures"):
        d["image"] = p["pictures"]  # relative here; render() makes them absolute
    if pr["sellers"] and pr["min"] is not None:
        d["offers"] = {"@type": "AggregateOffer", "priceCurrency": "USD", "lowPrice": pr["min"],
                       "highPrice": pr["max"], "offerCount": pr["sellers"]}
    return d


def _breadcrumb_ld(pg, site, here):
    items = [{"@type": "ListItem", "position": i + 1, "name": label, "item": site + (path or here)}
             for i, (label, path) in enumerate(pg["crumbs"])]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items} if items else None


def _ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def render(index_html, pg, site, here):
    """Put a page's SEO into the built index.html: head tags, JSON-LD and crawlable content inside #root."""
    e = html.escape
    here = pg.get("canonical", here)
    t, d, url = e(pg["title"]), e(pg["description"], quote=True), e(site + here, quote=True)
    out = re.sub(r"<title>.*?</title>", f"<title>{t}</title>", index_html, flags=re.S)
    for pattern, tag in ((r'<meta name="description"[^>]*>', f'<meta name="description" content="{d}" />'),
                         (r'<meta property="og:title"[^>]*>', f'<meta property="og:title" content="{t}" />'),
                         (r'<meta property="og:description"[^>]*>', f'<meta property="og:description" content="{d}" />')):
        out = re.sub(pattern, tag, out)
    ld = [x for x in pg["jsonld"] + [_breadcrumb_ld(pg, site, here)] if x]
    robots = '<meta name="robots" content="noindex" />\n' if pg.get("noindex") else ""
    head = robots + f'<link rel="canonical" href="{url}" />\n<meta property="og:url" content="{url}" />\n' + "\n".join(map(_ld, ld))
    head = head.replace('"/pics/', f'"{site}/pics/')
    if pg.get("image"):
        out = out.replace('content="/og-image.png"', f'content="{e(site + pg["image"], quote=True)}"')
    out = out.replace("<!--SEO_HEAD-->", head).replace('content="/og-image.png"', f'content="{e(site, quote=True)}/og-image.png"')
    links = "".join(f'<li><a href="{e(h, quote=True)}">{e(label)}</a></li>' for label, h in pg["links"])
    text = "".join(f"<li>{e(x)}</li>" for x in pg["text"])
    body = (f'<main class="ssr" style="max-width:960px;margin:0 auto;padding:24px;font-family:system-ui,sans-serif">'
            f'<h1>{e(pg["h1"])}</h1><p>{d}</p>' + (f"<ul>{text}</ul>" if text else "") + (f"<ul>{links}</ul>" if links else "")
            + "</main>")
    return out.replace('<div id="root"></div>', f'<div id="root">{body}</div>')


# Sir allowed the AI crawlers (261015). A crawler named here follows ONLY its own group, so the rules are repeated for each one.
AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User", "Google-Extended",
           "ClaudeBot", "Claude-User", "Claude-SearchBot"]


def robots(site):
    agents = "User-agent: *\n" + "".join(f"User-agent: {b}\n" for b in AI_BOTS)
    return (f"# Search engines and AI crawlers (ChatGPT, Perplexity, Google AI, Claude) are allowed; only the API is closed.\n"
            f"{agents}Allow: /\nDisallow: /api/\n\nSitemap: {site}/sitemap.xml\n")


_cache = {"at": 0.0, "xml": ""}
MAX_URLS = 50000  # one sitemap file may hold 50,000 URLs; beyond that this needs a sitemap index


def sitemap(db, site, ttl=3600):
    """Every card with content. Sellers pages only for models that are GO (a seller exists to show)."""
    if _cache["xml"] and time.time() - _cache["at"] < ttl and _cache.get("site") == site:
        return _cache["xml"]
    urls = ["/", "/about", "/contact"]
    imgs = {}
    for s in q.scales_brands(db):
        for b in s["brands"]:
            sc, br = s["scale"], b["brand"]
            urls.append(u("browse", sc, br))
            rows = q._rows(db, sc, br)
            uses = q._uses_subseries(rows)
            avail = q._availability(db, {r["mpn"] for r in rows})
            seen = set()
            for r in rows:
                m, se, sub = r["mark"], r["series"], r["subseries"] if uses else None
                if m and ("m", m) not in seen:
                    seen.add(("m", m)); urls.append(u("browse", sc, br, m))
                if m and se and ("s", m, se) not in seen:
                    seen.add(("s", m, se))
                    urls.append(u("browse", sc, br, m, se) if uses and r["subseries"] else u("models", sc, br, m, se))
                if m and se and sub and ("u", m, se, sub) not in seen:
                    seen.add(("u", m, se, sub)); urls.append(u("models", sc, br, m, se, sub))
                if r["id"]:
                    urls.append(u("product", r["id"]))
                    if r.get("pictures"):
                        imgs[u("product", r["id"])] = r["pictures"]
                    if avail.get(r["mpn"]) == "GO":
                        urls.append(u("product", r["id"], "sellers"))
    urls = list(dict.fromkeys(urls))[:MAX_URLS]
    body = "".join(f"<url><loc>{html.escape(site + p)}</loc>"
                   + "".join(f"<image:image><image:loc>{html.escape(site + i)}</image:loc></image:image>" for i in imgs.get(p, []))
                   + "</url>" for p in urls)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           f'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">{body}</urlset>')
    _cache.update(at=time.time(), xml=xml, site=site)
    return xml
