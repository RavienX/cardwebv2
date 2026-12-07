"""
pictures_pilot.py  (item 5.1 SOURCES, 5.2 STORAGE, 5.3 READY TO USE: pilot with 20 models)
------------------------------------------------------------------------------------------
Method "GET PICTURES" of Sir: search B1 + B8.b (+ B10); the pictures must be
  1 not pixelated, ideally high resolution
  2 without water seal
  3 at least one from the FRONT side
The 4 views go to B17.a (Front), B17.b (Back), B17.c (Right), B17.d (Left).
A model with fewer than 4 views only gets a mark, to check if a new source can complete them.

Steps (run them from the backend folder of card_web; the pages come from STORES.csv):
  python pictures_pilot.py plan       -> pictures_plan.csv   (the Google search text of each model + its pages)
  python pictures_pilot.py find       -> pictures_candidates/<MPN>/...  and  pictures_candidates.csv
  python pictures_pilot.py classify   -> (optional) Claude looks at each picture: view, water seal, pixelated
  python pictures_pilot.py clean      -> takes the watermarks out (originals are kept, copies in pictures_cleaned/): 1 template of the shop (alpimodel, tacot ...: no API),
                                          2 crop of an edge strip, 3 inpaint only on a flat background. Run it after classify. Needs: pip install opencv-python
  python pictures_pilot.py classify --rematch   -> ask again only the pictures thrown out as "not this model" or "trash" (Sir: the colour is the MPN; a display base or dark background is not trash)
  python pictures_pilot.py ebay --nofront       -> eBay pictures for ALL the models that still have no clean front (also the ones with watermarked candidates)
  python pictures_pilot.py find --only nofront  -> find again for those models
  python pictures_pilot.py pick       -> pictures_pick.csv   (Sir reviews: column use = YES / NO)
  python pictures_pilot.py upload     -> R2 (originals), links of ImageKit in B17.a-d of prod_db_with_pictures.xlsx
  python pictures_pilot.py cut MX40604-141 front   -> THE CUTTER: Win+Shift+S (Snipping Tool) to cut the picture on the screen, then this command
                                                      saves it in pictures_manual\\<MPN>\\ (the white margins are trimmed). Then run find again.
  python pictures_pilot.py html MX40604-141 page.html  -> a page that the shop blocks for the program: open it in your browser, Ctrl+S (Webpage, HTML only),
                                                      this command copies it to pictures_pages\\<MPN>\\ ; then run find again and it takes the pictures
                                                      from the saved page (the original files, not a screenshot).
  python pictures_pilot.py official <url> [<url> ...]  -> the OFFICIAL site of Matrix (matrixscalemodels.nl): reads the pages (list and archive), shows which
                                                      of the 20 models are there and saves the addresses in official_pages.txt; find uses them automatically.
  python pictures_pilot.py ebay [--min 2]   -> for the models with fewer than 2 candidates: the pictures of the eBay listings of that MPN (eBay Browse API, the keys of s1_query.py:
                                                      EBAY_APP_ID and EBAY_CERT_ID in .env). It writes pictures_ebay_urls.csv; find downloads them as candidates.
  python pictures_pilot.py find --only missing        -> find again ONLY for the models with fewer than 2 candidates (the others are kept)
  python pictures_pilot.py classify --only MX40604-012,MX50604-152   -> try classify on a few models first (needs ANTHROPIC_API_KEY); without --only: all
  python pictures_pilot.py find --only missing --browser   -> the pages that the program cannot read are opened in a real Chromium (Playwright: pip install playwright ; playwright install chromium)
  python pictures_pilot.py review   -> pictures_review.html: a page for the browser with the picked pictures of each model and the rejected ones (with the reason), to check the work of classify
  python pictures_pilot.py discover   -> FREE: the browser (Playwright) searches the web like a person (DuckDuckGo, Bing; no key); with --claude-search Claude searches instead (has a cost). Adds pages to pictures_extra_urls.csv. Old text: Claude searches the web for pages of the models without a clean front picture and adds them to pictures_extra_urls.csv
  python pictures_pilot.py pick --auto-approve  -> no hand check: classify decides, every model gets its best picture (pictures_report.csv has the quality)
  python pictures_pilot.py images     -> IMAGE SEARCH (Brave or Google key in .env) for the models without a clean front: the picture addresses come with the results, no shop page needed
  python pictures_pilot.py search     -> SEARCH ONLY for the models that have no picture at all (ebay + discover + find with browser, repeated); no classify/clean/pick/upload
  python pictures_pilot.py auto       -> EVERYTHING AUTOMATIC: ebay, discover, find (with browser), classify, clean, pick, review; repeated until all models have a front picture
  python pictures_pilot.py selftest   -> tests without internet and without keys

Private keys: file .env OUTSIDE the repository (or environment variables). Never in the code:
  R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET
  IMAGEKIT_URL_ENDPOINT   (for example https://ik.imagekit.io/xxxx)
  ANTHROPIC_API_KEY       (only for "classify")
Needs: pip install pillow openpyxl certifi   (and boto3 for "upload", anthropic for "classify" and "clean", opencv-python for "clean")
"""
import argparse, collections, csv, hashlib, io, json, os, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request
from html.parser import HTMLParser
from pathlib import Path

VIEWS = ("front", "back", "right", "left")
B17 = {"front": "B17.a", "back": "B17.b", "right": "B17.c", "left": "B17.d"}
PROD_SHEET = "PROD_DB_mapped_preview"
MIN_SIDE = 500                    # smaller pictures are pixelated for the card (Sir: "not pixelated")
JUNK = re.compile(r"(logo|icon|sprite|banner|flag|payment|visa|paypal|avatar|placeholder|loading|spinner|badge|social|thumb_?\d{2}x)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/*,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.9"}
INSECURE = False        # --insecure: only if a shop has an expired or self-signed certificate (read-only public pages)


# ------------------------------------------------------------------ helpers
def load_env(path=".env"):
    for p in (Path(path), Path(__file__).resolve().parent.parent / ".env"):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def clean(v):
    if v is None:
        return None
    if hasattr(v, "hour") and not hasattr(v, "year"):      # Excel reads the scale 1:43 as a time (01:43:00)
        return f"{v.hour}:{v.minute:02d}"
    v = str(v).strip()
    return None if not v or v.startswith("=") else v


def read_prod(prod_path):
    import openpyxl
    ws = openpyxl.load_workbook(prod_path, data_only=True, read_only=True)[PROD_SHEET]
    rows = list(ws.iter_rows(min_row=3, values_only=True))
    hdr = {v: i for i, v in enumerate(rows[0]) if v}
    out = {}
    for r in rows[4:]:
        b1 = clean(r[hdr["B1"]])
        if b1:
            out[b1] = {k: clean(r[hdr[k]]) for k in ("B8.b", "B10", "N1") if k in hdr}
    return out


def search_text(mpn, p, with_color=False):
    """Google search text of the sheet "GET PICTURES": B1 + MATRIX + scale + B8.b (without the color in parentheses)."""
    name = re.sub(r"\s*\([^)]*\)\s*$", "", p.get("B8.b") or "")      # "(Red)" out
    name = re.sub(r"\s+by\s+", " ", name)
    scale = (p.get("N1") or ("1:18" if mpn.startswith("MXL") else "1:43")).replace("/", ":")   # N1 is empty in many rows: the code says it (MXL = 1:18)
    txt = f"{mpn} MATRIX {scale} {name}".strip()
    return f"{txt} {p['B10']}" if with_color and p.get("B10") else txt


class _Imgs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.base = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "base" and a.get("href") and not self.base:       # <base href>: the relative pictures start from here, not from the page
            self.base = a["href"]
        if tag == "meta" and (a.get("property") in ("og:image", "og:image:secure_url") or a.get("name") == "twitter:image") and a.get("content"):
            self.urls.insert(0, a["content"])
        if tag == "img":
            for k in ("data-zoom-image", "data-large", "data-src", "data-original", "src"):
                if a.get(k):
                    self.urls.append(a[k])
            if a.get("srcset"):           # the biggest one of the srcset
                best = sorted((p.strip().split() for p in a["srcset"].split(",") if p.strip()),
                              key=lambda x: float(re.sub(r"\D", "", x[1]) or 0) if len(x) > 1 else 0)
                if best:
                    self.urls.append(best[-1][0])
        if tag == "a" and a.get("href") and re.search(r"\.(jpe?g|png|webp)(\?|$)", a["href"], re.I):
            self.urls.append(a["href"])


def image_urls(html, base):
    p = _Imgs()
    p.feed(html)
    found = list(p.urls)
    found += re.findall(r'"image"\s*:\s*"(https?:[^"]+)"', html)                 # JSON-LD
    found += re.findall(r'"image"\s*:\s*\[\s*"(https?:[^"]+)"', html)
    base = urllib.parse.urljoin(base, p.base) if p.base else base
    out, seen = [], set()
    for u in found:
        u = urllib.parse.urljoin(base, u.replace("\\/", "/"))
        u = re.sub(r"\{width\}|%7Bwidth%7D", "1600", u, flags=re.I)                 # Shopify: ..._{width}x.jpg is a template, not a file (404)
        u = re.sub(r"\{height\}|%7Bheight%7D", "1600", u, flags=re.I)
        if not re.search(r"\.(jpe?g|png|webp)(\?|$|/)", u, re.I) and "image" not in u.lower():
            continue
        if JUNK.search(u) or u in seen or u.startswith("data:"):
            continue
        seen.add(u)
        out.append(u)
    return out


def root_alt(page, u):
    """Some shops write src="files/x.jpg" (from the root) and the program joins it to the folder of the page: 404.
    Second try: the same path from the root of the site."""
    d = urllib.parse.urljoin(page, "./")
    if u.startswith(d) and len(d) > len(urllib.parse.urljoin(page, "/")):
        return urllib.parse.urljoin(page, "/") + u[len(d):]
    return None


def to_rgb(im):
    """Pictures with transparency (PNG, palette) are put on a white background: no black background and no warning of Pillow."""
    from PIL import Image
    if im.mode in ("P", "LA", "RGBA") or "transparency" in im.info:
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def ahash(im):
    g = im.convert("L").resize((8, 8))
    px = list(g.get_flattened_data()) if hasattr(g, "get_flattened_data") else list(g.getdata())
    avg = sum(px) / 64
    return "".join("1" if v > avg else "0" for v in px)


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


def _ctx(verify=True):
    import ssl
    if not verify:
        return ssl._create_unverified_context()
    try:
        import certifi                                  # pip install certifi: fixes "unable to get local issuer certificate" on Windows
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


GAP = 1.2               # seconds between two requests to the SAME shop (less 429 "Too Many Requests")
HOST_GAP = {}           # a shop that says 429 gets a longer pause for the rest of the run (it doubles each time, up to 30 s)
_LAST = {}


def _wait(host):
    d = _LAST.get(host, 0) + HOST_GAP.get(host, GAP) - time.time()
    if d > 0:
        time.sleep(d)
    _LAST[host] = time.time()


def fetch(url, timeout=25, tries=4, referer=None):
    """GET with a pause per shop. 429 and 503 are temporary: wait (Retry-After if the shop says it, up to 90 s), make the pause of that shop longer and try again.
    403 and 404 are NOT retried (the shop blocks the program or the link is dead)."""
    import ssl
    sp = urllib.parse.urlsplit(url)
    ref = urllib.parse.urlsplit(referer) if referer else sp          # a picture is asked with the page that shows it as referer (as a browser does)
    req = urllib.request.Request(url, headers=dict(UA, Referer=ref.scheme + "://" + ref.netloc + "/"))
    for i in range(tries):
        _wait(sp.netloc)
        try:
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
                    return r.read()
            except urllib.error.HTTPError:
                raise
            except urllib.error.URLError as e:
                if INSECURE and isinstance(getattr(e, "reason", None), ssl.SSLError):
                    with urllib.request.urlopen(req, timeout=timeout, context=_ctx(False)) as r:
                        return r.read()
                raise
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                HOST_GAP[sp.netloc] = min(max(HOST_GAP.get(sp.netloc, GAP) * 2, 4.0), 30.0)
                if i < tries - 1:
                    ra = e.headers.get("Retry-After") if e.headers else None
                    time.sleep(min(int(ra), 90) if ra and ra.isdigit() else 15 * (i + 1))
                    continue
            raise


def big_enough(w, h):
    """The card shows a picture up to 640 px wide (grid 240, thumbnails 320, detail 640). Sir 261202: "is it not enough under 500?":
    a wide picture of at least 640 x 300 is enough; otherwise the short side must be 500."""
    return min(w, h) >= MIN_SIDE or (max(w, h) >= 640 and min(w, h) >= 300)


def score(w, h, size):
    """Bigger is better (not pixelated); a very thin or very wide picture is not a model picture."""
    if not big_enough(w, h):
        return 0
    ratio = max(w, h) / max(1, min(w, h))
    return round(min(min(w, h), 2400) / 24 + min(size, 1_500_000) / 30_000 - (15 if ratio > 2.2 else 0), 1)


# ------------------------------------------------------------------ steps
MPN_RE = r"MX[RL]?\d{4,5}-\d{3}"


def official_items(html, base):
    """Page of matrixscalemodels.nl (list of models): {MPN: [picture addresses]}.
    In the page, the pictures of a model (/Images/Item_<id>_..._1000.jpg) come before its 'Artikel nummer' (the MPN)."""
    out, pend = {}, {}
    for m in re.finditer(r"[\"']([^\"']*Images/Item_(\d+)_[^\"']*\.(?:jpe?g|png|webp))[\"']|\b(" + MPN_RE + r")\b", html, re.I):
        if m.group(1):
            pend.setdefault(m.group(2), set()).add(urllib.parse.urljoin(base, m.group(1)))
        else:
            mpn = m.group(3).upper()
            urls = []
            for item in pend.values():
                big = sorted(u for u in item if re.search(r"_1000\.", u))
                urls += big or sorted(item)
            if urls:
                out.setdefault(mpn, [])
                out[mpn] += [u for u in urls if u not in out[mpn]]
            pend = {}
    return out


def load_official(path="official_pages.txt"):
    """Reads the official pages once. Returns {MPN: (page, [picture addresses])}."""
    res = {}
    for line in (Path(path).read_text(encoding="utf-8").splitlines() if Path(path).exists() else []):
        url = line.strip()
        if not url or not url.startswith("http"):
            continue
        try:
            items = official_items(fetch(url).decode("utf-8", "ignore"), url)
        except Exception as e:
            print("  official page not read:", url[:70], e)
            continue
        for mpn, urls in items.items():
            res.setdefault(mpn, (url, urls))
    if Path("official_cache.json").exists():                       # the pages that only a browser can page (official --browser)
        for mpn, urls in json.load(open("official_cache.json", encoding="utf-8")).items():
            res.setdefault(mpn, ("https://matrixscalemodels.nl/", urls))
    return res


OFFICIAL_HOST = "matrixscalemodels.nl"
OFFICIAL_LINK = re.compile(r"\.aspx|series|serie|archi|product|categor|collection|page=", re.I)      # the menu of the site: HOME, SERIES, ARCHIEF ...



def _collect_pages(page, url, max_pages=40):
    """Reads the list that the browser page shows, clicking the arrow (postback) until the last page. Returns {MPN: [pictures]}."""
    out = {}
    for _ in range(max_pages):
        html = ""
        for attempt in range(4):                                  # "the page is navigating": wait until it has loaded and ask again
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
                html = page.content()
                break
            except Exception:
                page.wait_for_timeout(2000 * (attempt + 1))
        if not html:
            break
        for mpn, us in official_items(html, url).items():
            out.setdefault(mpn, [])
            out[mpn] += [u for u in us if u not in out[mpn]]
        m = re.search(r"Pagina\s+(\d+)\s+van\s+(\d+)", html)
        if not m or int(m.group(1)) >= int(m.group(2)):
            break
        nxt = page.get_by_text("\u21e8").first
        if not nxt.count():
            break
        nxt.click()
        page.wait_for_timeout(2500)
    return out


def official_menu(start, headless=False):
    """The menu of the official site (SERIES, ARCHIEF) is a postback too. The browser clicks it like a person, reads every list (all pages) and, for SERIES,
    every series that it shows. It prints the address and the entries that it sees, so that we know the structure. Returns {MPN: [pictures]}."""
    from playwright.sync_api import sync_playwright
    if "ctx" not in _BROWSER:
        pw = sync_playwright().start()
        br = pw.chromium.launch(headless=headless)
        _BROWSER.update(pw=pw, br=br, ctx=br.new_context(locale="en-US"))
    ctx = _BROWSER["ctx"]
    total = {}

    def add(items, label):
        new = 0
        for mpn, us in items.items():
            if mpn not in total:
                new += 1
            total.setdefault(mpn, [])
            total[mpn] += [u for u in us if u not in total[mpn]]
        print(f"  {label}: {len(items)} models ({new} new)")

    def open_menu(label):
        page = ctx.new_page()
        _wait(urllib.parse.urlsplit(start).netloc)
        page.goto(start, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2000)
        loc = page.get_by_text(label, exact=True).first
        if not loc.count():
            print(f"  menu {label}: not found on the page")
            page.close()
            return None
        loc.click()
        page.wait_for_timeout(3000)
        return page

    for label in ("ARCHIEF", "SERIES"):
        try:
            page = open_menu(label)
            if page is None:
                continue
            print(f"  menu {label} -> {page.url}")
            add(_collect_pages(page, page.url), f"menu {label}")
            if label == "SERIES":                     # the entries of the series page: every one is opened
                entries = page.evaluate("""() => [...document.querySelectorAll('a,button,[onclick]')].map(e => (e.innerText||'').trim()).filter(t => t && t.length < 60)""")
                skip = {"HOME", "SERIES", "ARCHIEF", "DISCLAIMER", "CONTACT", "ZOEKEN", "INSCHRIJVEN", "1", "2", "3", "4", "5", "\u21e8", "\u21e6", "\u276e", "\u276f", "Automerk", "Beschikbaarheid", "Schaal", "Alle"}
                names = [t for t in dict.fromkeys(entries) if t not in skip and not t.isdigit()][:60]
                print("  series entries seen:", " | ".join(names[:40]))
                page.close()
                for name in names:
                    for attempt in range(3):
                        p2 = open_menu("SERIES")
                        if p2 is None:
                            break
                        try:
                            el = p2.get_by_text(name, exact=True).first
                            if not el.count():
                                break
                            el.click()
                            p2.wait_for_timeout(3500)
                            items = _collect_pages(p2, p2.url)
                            if items:
                                add(items, f"series '{name}'")
                            break
                        except Exception as e:
                            print(f"  series '{name}' failed (try {attempt + 1}):", str(e)[:70])
                        finally:
                            p2.close()
            else:
                page.close()
        except Exception as e:
            print(f"  menu {label} failed:", str(e)[:100])
    return total


def official_browse(url, headless=False, max_pages=40):
    """The list pages of the official site change page with a postback (the arrow), not with a link. A real browser (Playwright) clicks the arrow page by page,
    like a person, and returns {MPN: [pictures]} of all the pages. No check is passed: if the site asks for one, it stops."""
    from playwright.sync_api import sync_playwright
    if "ctx" not in _BROWSER:
        pw = sync_playwright().start()
        br = pw.chromium.launch(headless=headless)
        _BROWSER.update(pw=pw, br=br, ctx=br.new_context(locale="en-US"))
    _wait(urllib.parse.urlsplit(url).netloc)
    page = _BROWSER["ctx"].new_page()
    out = {}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)
        for _ in range(max_pages):
            html = page.content()
            for mpn, us in official_items(html, url).items():
                out.setdefault(mpn, [])
                out[mpn] += [u for u in us if u not in out[mpn]]
            m = re.search(r"Pagina\s+(\d+)\s+van\s+(\d+)", html)
            if not m or int(m.group(1)) >= int(m.group(2)):
                break
            nxt = page.get_by_text("\u21e8").first
            if not nxt.count():
                break
            nxt.click()
            page.wait_for_timeout(2500)
    finally:
        page.close()
    return out


def official_crawl(start, limit=80, use_browser=False, headless=False):
    """Follows the list pages of the official site (next page, archive, categories; same host only) and returns {page: {MPN: [pictures]}} for the pages that have models.
    Polite: one request at a time with the pause of fetch(); stops at `limit` pages."""
    host = urllib.parse.urlsplit(start).netloc
    seen, queue, found = set(), [start], {}
    while queue and len(seen) < limit:
        url = queue.pop(0).split("#")[0]
        if url in seen:
            continue
        seen.add(url)
        try:
            html = fetch(url).decode("utf-8", "ignore")
        except Exception as e:
            print("  not read:", url[:80], str(e)[:60])
            continue
        items = official_items(html, url)
        if use_browser and re.search(r"Pagina\s+\d+\s+van\s+(\d+)", html) and not re.search(r"Pagina\s+\d+\s+van\s+1\b", html):
            try:
                items = official_browse(url, headless)                                   # all the pages of this list
                print(f"  browser: {url[:70]} -> {len(items)} models in all its pages")
            except Exception as e:
                print("  browser paging failed:", url[:70], str(e)[:80])
        if items:
            found[url] = items
        for h in re.findall(r"href=[\"']([^\"'#]+)", html, re.I):
            u = urllib.parse.urljoin(url, h.replace("&amp;", "&"))
            sp = urllib.parse.urlsplit(u)
            if sp.netloc == host and OFFICIAL_LINK.search(u) and not re.search(r"\.(jpe?g|png|gif|webp|pdf|css|js)(\?|$)", u, re.I) and u not in seen and u not in queue:
                queue.append(u)
                print("  link to follow:", u[:90])
        if not queue and len(seen) == 1:
            print("  (this page has no menu links that the program can follow: SERIES / ARCHIEF may need the browser)")
    return found


def cmd_official(a):
    """Official site of Matrix: with no address it CRAWLS the list pages by itself (pages, archive, categories), shows which models of pictures_plan.csv are there
    and saves the pages that have models in official_pages.txt (find uses them). With addresses: only those pages."""
    pilot = []
    for f in ("pictures_plan.csv", "PILOT_20_MODELS.csv"):
        if Path(f).exists():
            pilot = [r["mpn"] for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
            break
    known = [l.strip() for l in (Path("official_pages.txt").read_text(encoding="utf-8").splitlines() if Path("official_pages.txt").exists() else []) if l.strip().startswith("http")]
    starts = a.args or ["https://" + OFFICIAL_HOST + "/products.aspx"]
    pages = {}
    for s in starts:
        if a.args:
            try:
                pages[s] = official_items(fetch(s).decode("utf-8", "ignore"), s)
            except Exception as e:
                print("not read:", s, e)
        else:
            pages.update(official_crawl(s, use_browser=a.browser, headless=a.headless))
            if a.browser:
                try:
                    menu = official_menu("https://" + OFFICIAL_HOST + "/index.aspx", a.headless)
                    if menu:
                        pages["menu (SERIES + ARCHIEF, browser)"] = menu
                except Exception as e:
                    print("  menu of the official site not read:", str(e)[:100])
    allitems = {}
    for url, items in pages.items():
        print(f"{url[:90]}\n  models with pictures found: {len(items)}")
        for mpn, us in items.items():
            allitems.setdefault(mpn, us)
        if items and url not in known and url.startswith("http"):
            known.append(url)
    hit = [m for m in pilot if m in allitems]
    print(f"official site: {len(allitems)} models in {len(pages)} pages; models of the plan found there: {len(hit)} of {len(pilot)}")
    if pilot and len(hit) < len(pilot):
        print("  not on the official site:", ", ".join(m for m in pilot if m not in allitems))
    cache = json.load(open("official_cache.json", encoding="utf-8")) if Path("official_cache.json").exists() else {}
    for mpn, us in allitems.items():
        cache[mpn] = us
    json.dump(cache, open("official_cache.json", "w", encoding="utf-8"))
    Path("official_pages.txt").write_text("\n".join(known) + ("\n" if known else ""), encoding="utf-8")
    if known:
        print("official_pages.txt has", len(known), "page(s). Run find again.")



def saved_pages(mpn, folder="pictures_pages"):
    """Pages that a person opened in the browser and saved (Ctrl+S): [(address, html)]. The address is in the .url file, or in the 'saved from url' comment of the browser."""
    out = []
    d = Path(folder) / mpn
    for f in sorted(x for x in d.glob("*") if x.suffix.lower() in (".htm", ".html")) if d.exists() else []:     # not the .url files
        html = f.read_text(encoding="utf-8", errors="ignore")
        side = Path(str(f) + ".url")
        m = re.search(r"saved from url=\(\d+\)\s*(\S+)", html[:3000])
        url = side.read_text(encoding="utf-8").strip() if side.exists() else (m.group(1) if m else "")
        out.append((url or "saved:" + f.name, html))
    return out


def cmd_html(a):
    """A page that the shop blocks for the program: you save it from your browser; find takes the pictures from it."""
    if len(a.args) < 2:
        sys.exit("Use: python pictures_pilot.py html <MPN> <saved_page.html> [--url https://address-of-the-page]\n"
                 "  1 open the shop page in your browser, 2 Ctrl+S and choose 'Webpage, HTML only', 3 run this command, 4 run find again.")
    mpn, src = a.args[0], Path(a.args[1])
    if not src.exists():
        sys.exit("File not found: " + str(src))
    d = Path("pictures_pages") / mpn
    d.mkdir(parents=True, exist_ok=True)
    dst = d / src.name
    shutil.copyfile(src, dst)
    if a.url:
        Path(str(dst) + ".url").write_text(a.url, encoding="utf-8")
    html = dst.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"saved from url=\(\d+\)\s*(\S+)", html[:3000])
    page = a.url or (m.group(1) if m else "")
    imgs = image_urls(html, page)
    absolute = [u for u in imgs if u.startswith("http")]
    print(f"saved: {dst}")
    print(f"  page address: {page or '(unknown)'}")
    print(f"  picture links found: {len(absolute)}")
    if not page:
        print("  note: no page address, so links that start without http cannot be used. Add --url with the address of the page.")
    if not absolute:
        print("  no picture links in this page. Maybe the page loads them with JavaScript: save it again after the pictures are visible, or use the cutter (cut).")
    else:
        print("  now run: python pictures_pilot.py find --prod prod_db_261124.xlsx")


_BROWSER = {}
CHALLENGE = ("just a moment", "verify you are human", "access denied", "captcha", "attention required", "are you a robot", "unusual traffic", "checking your browser")


def browser_page(url, headless=False):
    """Opens the page in a real Chromium (Playwright) like a person does: a normal browser, its own user agent, a normal pause, no tricks.
    If the shop shows a check (captcha, 'just a moment', access denied) or answers 403/429 to the browser too, it STOPS: the program does not try to pass it."""
    from playwright.sync_api import sync_playwright
    if "ctx" not in _BROWSER:
        pw = sync_playwright().start()
        br = pw.chromium.launch(headless=headless)
        _BROWSER.update(pw=pw, br=br, ctx=br.new_context(locale="en-US"))
    _wait(urllib.parse.urlsplit(url).netloc)
    page = _BROWSER["ctx"].new_page()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        status = resp.status if resp else 0
        page.wait_for_timeout(3000)
        page.mouse.wheel(0, 3000)                                   # lazy pictures
        page.wait_for_timeout(1500)
        html = page.content()
        title = page.title() or ""
    finally:
        page.close()
    low = (title + " " + html[:4000]).lower()
    if status in (403, 429) or any(k in low for k in CHALLENGE):
        raise RuntimeError(f"the shop blocks or checks the browser too (status {status}); stopped, no attempt to pass it")
    return html


def browser_image(url, referer=None):
    """A picture that the program cannot get (403 / connection closed): the real browser asks for the same file with its own session, as it does when a person opens the page.
    If the browser gets 403/429 too, it stops (no attempt to pass anything)."""
    ctx = _BROWSER.get("ctx")
    if ctx is None:
        raise RuntimeError("no browser open")
    _wait(urllib.parse.urlsplit(url).netloc)
    r = ctx.request.get(url, headers={"Referer": referer or url}, timeout=30000)
    if r.status != 200:
        raise RuntimeError(f"the browser got {r.status} too")
    return r.body()


def browser_close():
    for k in ("ctx", "br"):
        try:
            _BROWSER[k].close()
        except Exception:
            pass
    try:
        _BROWSER["pw"].stop()
    except Exception:
        pass
    _BROWSER.clear()


def trim_border(im, tol=14, pad=12):
    """Cuts the plain margin (white or the colour of the corners) of a screenshot, so the cut on the screen can be loose."""
    from PIL import Image, ImageChops
    im = to_rgb(im)
    bg = Image.new("RGB", im.size, im.getpixel((0, 0)))
    diff = ImageChops.difference(im, bg).convert("L").point(lambda v: 255 if v > tol else 0)
    box = diff.getbbox()
    if not box:
        return im
    l, t, r, b = box
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def save_manual(im, mpn, view="", folder="pictures_manual"):
    """Saves a cut picture in pictures_manual/<MPN>/<view>.jpg (or <view>_2.jpg, ...). Returns the path."""
    d = Path(folder) / mpn
    d.mkdir(parents=True, exist_ok=True)
    base = view if view in VIEWS else "other"
    fn, n = d / (base + ".jpg"), 2
    while fn.exists():
        fn, n = d / f"{base}_{n}.jpg", n + 1
    trim_border(im).save(fn, "JPEG", quality=95)
    return fn


def cmd_cut(a):
    """THE CUTTER (idea of Sir): you cut the picture on the screen (Win+Shift+S), this command saves it for the model."""
    from PIL import Image
    if not a.args:
        sys.exit("Use: python pictures_pilot.py cut <MPN> [front|back|right|left] [--file picture.png]\n"
                 "  1 open the shop page, 2 press Win+Shift+S and cut the picture of the model (it goes to the clipboard), 3 run this command.")
    mpn = a.args[0]
    view = a.args[1] if len(a.args) > 1 else ""
    if view and view not in VIEWS:
        sys.exit("The view must be one of: " + ", ".join(VIEWS))
    if a.file:
        im = Image.open(a.file)
    else:
        from PIL import ImageGrab
        im = ImageGrab.grabclipboard()
        if isinstance(im, list):                      # the clipboard has files, not a picture
            im = Image.open(im[0])
        if im is None:
            sys.exit("The clipboard has no picture. Cut it first with Win+Shift+S (or use --file picture.png).")
    fn = save_manual(im, mpn, view)
    w, h = Image.open(fn).size
    print("saved:", fn, f"({w}x{h})")
    if min(w, h) < MIN_SIDE:
        print(f"  warning: the picture is small (less than {MIN_SIDE} px); a bigger cut is better for the card.")
    if not view:
        print("  no view given: it is saved as 'other'. Next time add front, back, right or left.")


EBAY_API = "https://api.ebay.com"
EBAY_FILE = "pictures_ebay_urls.csv"


def _norm_mpn(t):
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def _big(url):
    """eBay gives a small picture (s-l225); the same file in s-l1600 is the big one."""
    return re.sub(r"/s-l\d+\.", "/s-l1600.", url or "")


def mpn_spellings(mpn):
    """Other ways that sellers write the same article number (the listing is accepted only if its title has THIS number: ebay_items_for)."""
    m = re.match(r"(MX[RL]?)(\d{4,5})-(\d{3})$", mpn)
    if not m:
        return [mpn.replace("-", ""), mpn.replace("-", " ")]
    a, b, c = m.groups()
    out = [f"{a} {b}-{c}", f"{a}{b}{c}", f"{a}{b} {c}", f"{a} {b} {c}", f"{b}-{c} matrix", f"{b}{c}"]
    return [x for x in dict.fromkeys(out) if x != mpn]


def mtx_spellings(mpn):
    """Shops like grandprixmodels write MTX40604-044 for the article MX40604-044."""
    m = re.match(r"MX([RL]?)(\d{4,5})-(\d{3})$", mpn)
    if not m:
        return []
    r, b, c = m.groups()
    return [f"MTX{r}{b}-{c}", f"MTX{r}{b}{c}", f"MTX{r} {b}-{c}"]


def ebay_items_for(mpn, items):
    """From the listings of the search: the ones of THIS model only (the MPN is in the title and no other MPN of Matrix is in it).
    Returns [(listing url, seller, market, title, [picture addresses])]."""
    want, out = _norm_mpn(mpn), []
    for it in items:
        t = _norm_mpn(it.get("title", ""))
        if want not in t:
            continue
        others = {_norm_mpn(x) for x in re.findall(MPN_RE.replace("-", "-?"), it.get("title", ""), re.I)} - {want}
        if others:                                              # a listing of several models: the picture may be of another one
            continue
        pics = [(it.get("image") or {}).get("imageUrl")] + [x.get("imageUrl") for x in (it.get("additionalImages") or [])[:2]]
        pics = [_big(u) for u in pics if u]
        if pics:
            out.append((it.get("itemWebUrl", ""), (it.get("seller") or {}).get("username", ""), it.get("_market", ""), it.get("title", ""), pics))
    return out


def cmd_ebay(a):
    """Pictures of the eBay listings of the models that have fewer than --min candidates. The eBay Browse API is used with the keys that s1_query.py already uses."""
    import base64
    appid, cert = os.environ.get("EBAY_APP_ID"), os.environ.get("EBAY_CERT_ID")
    if not (appid and cert):
        sys.exit("Set EBAY_APP_ID and EBAY_CERT_ID (the PRODUCTION keys of s1_query.py) in .env")
    have = collections.Counter(r["mpn"] for r in csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig"))) if Path("pictures_candidates.csv").exists() else {}
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))]
    if a.nofront:
        nof = models_without_clean_front()
        todo = [m for m in plan if m in nof]
        print(f"{len(todo)} of {len(plan)} models have no clean front picture yet")
    else:
        todo = [m for m in plan if have.get(m, 0) < a.min]
        print(f"{len(todo)} of {len(plan)} models have fewer than {a.min} candidates")
    markets = [{"US": "EBAY_US", "GB": "EBAY_GB", "DE": "EBAY_DE", "FR": "EBAY_FR", "IT": "EBAY_IT", "ES": "EBAY_ES"}.get(x.strip().upper(), x.strip().upper())
               for x in a.markets.split(",") if x.strip()]
    auth = base64.b64encode(f"{appid}:{cert}".encode()).decode()
    req = urllib.request.Request(EBAY_API + "/identity/v1/oauth2/token", headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
                                 data=urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"}).encode())
    try:
        token = json.load(urllib.request.urlopen(req, timeout=25, context=_ctx()))["access_token"]
    except urllib.error.HTTPError as e:
        sys.exit(f"eBay answered {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
    old = {}
    if Path(EBAY_FILE).exists():                                     # the models that are not searched now keep what they have
        for r in csv.DictReader(open(EBAY_FILE, encoding="utf-8-sig")):
            old.setdefault(r["mpn"], []).append(r)
    new, found = {}, 0
    def search(mpn, query):
        items = []
        for mk in markets:
            q = urllib.parse.urlencode({"q": query, "limit": 50})
            rq = urllib.request.Request(EBAY_API + "/buy/browse/v1/item_summary/search?" + q, headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": mk})
            try:
                for it in json.load(urllib.request.urlopen(rq, timeout=25, context=_ctx())).get("itemSummaries", []):
                    it["_market"] = mk
                    items.append(it)
            except urllib.error.HTTPError as e:
                print(f"  {mpn} {mk}: eBay answered {e.code}")
            time.sleep(0.3)
        return ebay_items_for(mpn, items)

    for mpn in todo:
        got = search(mpn, mpn)
        for alt in mpn_spellings(mpn):          # sellers write MX40604053, MX40604 053, MX 40604-053 ...
            if got:
                break
            got = search(mpn, alt)
        got = got[: a.listings]
        rows = []
        for url, seller, mk, title, pics in got:
            for pu in pics:
                rows.append({"mpn": mpn, "url": pu, "page": url, "seller": seller, "market": mk, "title": title})
        new[mpn] = rows
        found += bool(rows)
        print(f"{mpn}: {len(got)} listings of this model, {len(rows)} pictures")
    merged = {**old, **{m: r for m, r in new.items() if r}}
    with open(EBAY_FILE, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["mpn", "url", "page", "seller", "market", "title"])
        w.writeheader()
        for m in merged:
            w.writerows(merged[m])
    print(f"\n{EBAY_FILE}: models with eBay pictures {len(merged)} ({found} new). Now run: python pictures_pilot.py find --only missing")
    print("Note: these are the photos of the sellers. They can have watermarks or other things in the picture (classify marks them), and their rights are not ours.")


def load_ebay(path=EBAY_FILE):
    """{MPN: [(listing page, [picture addresses])]} from pictures_ebay_urls.csv (made by the command ebay)."""
    out = {}
    if Path(path).exists():
        for r in csv.DictReader(open(path, encoding="utf-8-sig")):
            lst = out.setdefault(r["mpn"], {})
            lst.setdefault(r["page"], []).append(r["url"])
    return {m: list(v.items()) for m, v in out.items()}


def cmd_review(a):
    """pictures_review.html: for each model the picked pictures (big) and the other candidates (small, with the reason why they were not picked). Open it from this folder."""
    import html as H
    cands = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig"))) if Path("pictures_candidates.csv").exists() else []
    picks = list(csv.DictReader(open("pictures_pick.csv", encoding="utf-8-sig"))) if Path("pictures_pick.csv").exists() else []
    if not picks:
        sys.exit("Run pick first.")
    byc, byp = {}, {}
    for r in cands:
        byc.setdefault(r["mpn"], []).append(r)
    for r in picks:
        byp.setdefault(r["mpn"], []).append(r)

    def src(f):
        return H.escape(Path(f).as_posix())

    def why(r):
        out = []
        for k, label in (("watermark", "watermark"), ("clutter", "trash"), ("real_car", "real car"), ("pixelated", "pixelated")):
            if r.get(k) == "True":
                out.append(label)
        if r.get("matches") == "False":
            out.append("not this model")
        if not r.get("view"):
            out.append("not classified")
        return out

    parts = []
    for mpn, ps in byp.items():
        chosen_files = {x["file"] for x in ps if x["file"]}
        cards = []
        for x in ps:
            if not x["file"]:
                cards.append('<div class="c none">NO PICTURE</div>')
                continue
            cards.append(f'<figure class="c"><img src="{src(x["file"])}" loading="lazy"><figcaption><b>{H.escape(x["view"] or "?")}</b> {H.escape(x["width"])}x{H.escape(x["height"])}'
                         f'<br>{H.escape(x["mark"])}<br><a href="{H.escape(x["page"])}" target="_blank" rel="noopener">source</a></figcaption></figure>')
        rest = []
        for r in sorted(byc.get(mpn, []), key=lambda x: -float(x["score"])):
            if r["file"] in chosen_files:
                continue
            w = why(r)
            rest.append(f'<figure class="s"><img src="{src(r["file"])}" loading="lazy"><figcaption>{H.escape(r.get("view") or "?")}<br><span class="bad">{H.escape(", ".join(w) if w else "not needed")}</span></figcaption></figure>')
        parts.append(f'<section><h2>{H.escape(mpn)}</h2><div class="row">{"".join(cards)}</div>'
                     + (f'<details><summary>{len(rest)} other candidates</summary><div class="row">{"".join(rest)}</div></details>' if rest else "") + "</section>")
    doc = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>Pictures review</title><style>"
           ":root{--bg:#fff;--fg:#1a1a1a;--mut:#666;--bd:#d8d8d8;--bad:#b3261e}@media(prefers-color-scheme:dark){:root{--bg:#161616;--fg:#eee;--mut:#aaa;--bd:#3a3a3a;--bad:#ff8a80}}"
           "body{background:var(--bg);color:var(--fg);font:14px system-ui,sans-serif;margin:16px}section{border-bottom:1px solid var(--bd);padding:8px 0 14px}"
           "h2{margin:8px 0}.row{display:flex;flex-wrap:wrap;gap:10px}.c{width:300px}.c img{width:300px;height:210px;object-fit:contain;background:#8882;border:1px solid var(--bd)}"
           ".s{width:130px;margin:0}.s img{width:130px;height:90px;object-fit:contain;background:#8882;border:1px solid var(--bd)}figure{margin:0}figcaption{font-size:12px;color:var(--mut)}"
           ".bad{color:var(--bad)}.none{padding:30px;border:2px dashed var(--bad);color:var(--bad)}summary{cursor:pointer;color:var(--mut);margin:6px 0}</style></head><body>"
           f"<h1>Pictures review</h1><p>{len(byp)} models. Big = picked. Small = not picked, with the reason. Sir: write NO in the column use of pictures_pick.csv for a picture that is not good.</p>"
           + "".join(parts) + "</body></html>")
    Path("pictures_review.html").write_text(doc, encoding="utf-8")
    print("pictures_review.html written: open it in the browser (from this folder, the pictures are read from pictures_candidates\\).")


def plan_models(a):
    """The models of the plan. --pilot <csv> = only that list. Otherwise: the union of pictures_pick.csv, pictures_plan.csv, pictures_report.csv and
    pictures_candidates.csv (so the full plan is never cut back to the 20 of PILOT_20_MODELS.csv)."""
    if getattr(a, "pilot", None):
        return [r["mpn"].strip() for r in csv.DictReader(open(a.pilot, encoding="utf-8-sig")) if r.get("mpn", "").strip()]
    order = {}
    for f in ("pictures_pick.csv", "pictures_plan.csv", "pictures_report.csv", "pictures_candidates.csv"):
        if Path(f).exists():
            for r in csv.DictReader(open(f, encoding="utf-8-sig")):
                m = (r.get("mpn") or "").strip().upper()
                if re.fullmatch(MPN_RE, m):
                    order.setdefault(m, 1)
    if not order and Path("PILOT_20_MODELS.csv").exists():
        return [r["mpn"].strip() for r in csv.DictReader(open("PILOT_20_MODELS.csv", encoding="utf-8-sig")) if r.get("mpn", "").strip()]
    cur = len(list(csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig")))) if Path("pictures_plan.csv").exists() else 0
    if len(order) > cur:
        print(f"plan: {len(order)} models (restored from the pick/candidates files; the plan had {cur})")
    return list(order)


def cmd_plan(a):
    prods = read_prod(a.prod)
    pilot = plan_models(a)
    stores = {}
    if Path(a.stores).exists():
        for r in csv.DictReader(open(a.stores, encoding="utf-8-sig")):
            if r.get("url"):
                stores.setdefault(r["model"], []).append(r["url"])
    extra = {}
    if Path("pictures_extra_urls.csv").exists():        # mpn,url (pages that you add by hand)
        for r in csv.DictReader(open("pictures_extra_urls.csv", encoding="utf-8-sig")):
            extra.setdefault(r["mpn"], []).append(r["url"])
    with open("pictures_plan.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["mpn", "google_search", "pages"])
        for m in pilot:
            w.writerow([m, search_text(m, prods.get(m, {}), a.with_color), " | ".join(stores.get(m, []) + extra.get(m, []))])
    print("pictures_plan.csv:", len(pilot), "models")


def models_without_clean_front():
    """Models of pictures_plan.csv without a front picture that is YES in pick (no watermark, no trash, not a real car)."""
    cands = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig"))) if Path("pictures_candidates.csv").exists() else []
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))]
    clean_ok = {r["mpn"] for r in pick_rows(cands, plan) if r["view"] == "front" and r["use"] == "YES"}
    return {m for m in plan if m not in clean_ok}


def _only_set(a):
    """The models to search with find --only: 'missing' (fewer than --min candidates), a list 'MPN,MPN' or a CSV with a column mpn. None = all."""
    if not a.only:
        return None
    if a.only.lower() == "nofront":                      # the models that still have no CLEAN front picture (pick says CHECK or NONE)
        return models_without_clean_front()
    if a.only.lower() == "missing":
        have = collections.Counter(r["mpn"] for r in csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig"))) if Path("pictures_candidates.csv").exists() else {}
        plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))]
        return {m for m in plan if have.get(m, 0) < a.min}
    if Path(a.only).exists():
        return {r["mpn"].strip() for r in csv.DictReader(open(a.only, encoding="utf-8-sig"))}
    return {m.strip() for m in a.only.split(",") if m.strip()}


def cmd_find(a):
    from PIL import Image
    out_dir = Path(a.folder)
    rows = []
    only = _only_set(a)
    kept, previous = [], []
    if only is not None:                                  # the models that are not searched now keep their candidates (and their classify answers)
        everything = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig"))) if Path("pictures_candidates.csv").exists() else []
        kept = [r for r in everything if r["mpn"] not in only]
        previous = [r for r in everything if r["mpn"] in only]
        print(f"find only for {len(only)} models; {len(kept)} candidates of the other models are kept")
    official = load_official()                      # official site of Matrix (official_pages.txt), read once
    if official:
        print(f"official site: {len(official)} models with pictures")
    ebay = load_ebay()
    searched = load_ebay(SEARCH_IMG_FILE)
    for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig")):
        mpn, hashes, small = r["mpn"], [], []
        if only is not None and mpn not in only:
            continue
        todo = [(u, None) for u in dict.fromkeys(u for u in r["pages"].split(" | ") if u)]      # the same page twice is read once
        todo += saved_pages(mpn)                                                          # pages saved by a person with Ctrl+S (command html)
        if mpn.upper() in official:                                                       # the official site of Matrix: exact model by its article number
            opage, ourls = official[mpn.upper()]
            todo.append((opage, "<html><body>" + "".join(f'<img src="{u}">' for u in ourls) + "</body></html>"))
        for lpage, lurls in ebay.get(mpn, []) + searched.get(mpn, []):                    # pictures of eBay listings (command ebay) and of the image search (command images)
            todo.append((lpage or "ebay", "<html><body>" + "".join(f'<img src="{u}">' for u in lurls) + "</body></html>"))
        for page, html in todo:
            from_web = html is None
            if html is None:
                try:
                    html = fetch(page).decode("utf-8", "ignore")
                except Exception as e:
                    nodns = isinstance(e, urllib.error.HTTPError) and e.code != 404 or "closed connection" in str(e)
                    if a.browser and nodns:                                  # 403 or 429 for the program: the same page in a real browser, like a person
                        try:
                            html = browser_page(page, a.headless)
                            print("  page read with the browser:", mpn, page[:70])
                        except Exception as e2:
                            print("  page not read (browser too):", mpn, page[:70], str(e2)[:90])
                            continue
                    else:
                        print("  page not read:", mpn, page[:70], e)
                        continue
            imgs = image_urls(html, page)
            if not imgs and a.browser and from_web and page.startswith("http"):       # the pictures may be loaded by JavaScript
                try:
                    html = browser_page(page, a.headless)
                    imgs = image_urls(html, page)
                    if imgs:
                        print("  pictures found with the browser:", mpn, page[:70])
                except Exception as e2:
                    print("  browser:", mpn, page[:70], str(e2)[:90])
            if not imgs:
                print("  page read but no pictures found:", mpn, page[:70])
            drop = collections.Counter()
            for u in imgs[:25]:
                try:
                    if not u.startswith("http"):
                        continue                                              # a relative link of a saved page without address
                    ref = page if page.startswith("http") else None
                    try:
                        raw = fetch(u, referer=ref)
                    except urllib.error.HTTPError as e:
                        alt = root_alt(page, u) if e.code == 404 else None
                        if alt:
                            raw, u = fetch(alt, referer=ref), alt
                        elif a.browser and e.code in (403, 429):
                            raw = browser_image(u, ref)
                        else:
                            raise
                    except OSError:                                   # connection closed by the shop (RemoteDisconnected ...)
                        if not a.browser:
                            raise
                        raw = browser_image(u, ref)
                    im = to_rgb(Image.open(io.BytesIO(raw)))      # RGB first: ahash/score never see a palette picture (no Pillow warning)
                except Exception as e:
                    if isinstance(e, urllib.error.HTTPError):
                        print("  picture not read:", mpn, u[:70], e)
                        drop["error " + str(e.code)] += 1
                    else:
                        drop["not a picture / " + type(e).__name__] += 1
                    continue
                h = ahash(im)
                if any(hamming(h, x) <= 4 for x in hashes):        # the same picture in another size
                    drop["same picture again"] += 1
                    continue
                hashes.append(h)
                w, ht = im.size
                s = score(w, ht, len(raw))
                if s <= 0:
                    drop[f"too small or pixelated ({w}x{ht})"] += 1
                    if min(w, ht) >= 250 and max(w, ht) >= 500:           # small but a real picture: kept only if the model has no other (see below)
                        small.append((w * ht, im, u, page, w, ht, len(raw)))
                    continue
                d = out_dir / mpn
                d.mkdir(parents=True, exist_ok=True)
                fn = d / (hashlib.md5(u.encode()).hexdigest()[:10] + ".jpg")
                im.save(fn, "JPEG", quality=95)
                rows.append([mpn, str(fn), u, page, w, ht, len(raw), s, "", "", "", "", ""])
            if drop and a.verbose:
                print(f"  {mpn}: pictures of {page[:50]} not kept:", dict(drop))
            elif drop and not any(r[0] == mpn for r in rows):
                print(f"  {mpn}: no picture kept from {page[:50]}:", dict(drop))
        if not any(x[0] == mpn for x in rows) and small:        # Sir 261201: every card must have a picture. A small one is better than none (pick marks it)
            d = out_dir / mpn
            d.mkdir(parents=True, exist_ok=True)
            for area, im, u, page, w, ht, nbytes in sorted(small, key=lambda x: -x[0])[:2]:
                fn = d / (hashlib.md5(u.encode()).hexdigest()[:10] + ".jpg")
                im.save(fn, "JPEG", quality=95)
                rows.append([mpn, str(fn), u, page, w, ht, nbytes, 0.5, "", "", "", "", ""])
            print(f"  {mpn}: only small pictures found, {min(2, len(small))} kept (small)")
        mdir = Path("pictures_manual") / mpn          # pictures that you save by hand (shops that block the program)
        for f in sorted(mdir.glob("*")) if mdir.exists() else []:
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                try:
                    im = to_rgb(Image.open(f))
                except Exception:
                    continue
                w, ht = im.size
                s = score(w, ht, f.stat().st_size)
                d = out_dir / mpn
                d.mkdir(parents=True, exist_ok=True)
                fn = d / ("manual_" + f.stem + ".jpg")
                im.save(fn, "JPEG", quality=95)
                mv = next((v for v in VIEWS if f.stem.lower().startswith(v)), "")      # front.jpg, front_2.jpg, back.jpg ...
                rows.append([mpn, str(fn), "manual", "manual", w, ht, f.stat().st_size, s + 1000, mv, "False", "False", "False", "False"])
        print(mpn, sum(1 for x in rows if x[0] == mpn), "candidates")
    browser_close()
    base = ["mpn", "file", "image_url", "page", "width", "height", "bytes", "score", "view", "watermark", "pixelated", "clutter", "real_car"]
    newrows = [dict(zip(base, r)) for r in rows]
    if only is not None and previous:                      # find --only: a candidate that was found before and is not found now (a page that failed this time) is kept
        have_urls = {(r["mpn"], r["image_url"]) for r in newrows}
        newrows += [r for r in previous if (r["mpn"], r["image_url"]) not in have_urls and r["mpn"] in only and Path(r["file"]).exists()]
    allrows = kept + newrows
    fields = base + [k for k in dict.fromkeys(k for r in allrows for k in r) if k not in base]      # classify may have added 'matches'
    with open("pictures_candidates.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(allrows)
    rows = [[r["mpn"]] for r in allrows]                  # for the list of models without candidates below
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))]
    few = [m for m in plan if sum(1 for x in rows if x[0] == m) < 1]
    if few:
        print("\nModels without any candidate:", ", ".join(few))
        print("  Add pages in pictures_extra_urls.csv (mpn,url) or save pictures by hand in pictures_manual\\<MPN>\\ and run find again.")


PRICES = {"haiku-5-5": (0.10, 0.50), "sonnet-5-5": (2.0, 10.0)}      # USD per million tokens (input, output) seen on 261130; check the console for the real cost


def _small_jpeg(path, side=1000):
    """The picture as a JPEG of at most `side` pixels (the view, the watermark and the rest are seen well, and it costs less)."""
    from PIL import Image
    im = to_rgb(Image.open(path))
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


CLASSIFY_PROMPT = (
    'This is a picture from a shop page of a die-cast SCALE MODEL car (1:43 or 1:18). Answer ONLY with the JSON, with no explanation and nothing else: '
    '{"view": "front|back|right|left|other", "watermark": true|false, "clutter": true|false, "real_car": true|false, "pixelated": true|false, "matches": true|false|null}. '
    '"front" = the car seen from the front (front three-quarter counts), "right"/"left" = side views. '
    'watermark = any text, logo or shop mark over the picture. '
    'clutter = ONLY if the picture is mostly something else than a clean photo of the one car: a retail box or plastic case around the car, other models next to it, people or hands, price tags, banners, collages of several pictures. '
    'NOT clutter (clutter=false): the display base or plinth, a plain or dark or blurred background, a shiny floor, race numbers and stickers on the car, a slightly tilted or amateur photo of the car alone. '
    'real_car = it looks like a photo of a real full-size car and not a scale model. pixelated = blurry or low resolution. '
    'matches = the car in the picture is the same car (same body, same era) as the model "{desc}". IGNORE the colour: it changes with the light and the article number decides it, not you. '
    'false only if it is clearly another car; null if you cannot tell.')


def _read_answer(resp):
    """The JSON of the answer (only the text blocks: a model that 'thinks' also sends thinking blocks), or None."""
    text = "".join(getattr(b, "text", "") or "" for b in resp.content)
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)), text
    except Exception:
        return None, text


def cmd_classify(a):
    """Claude looks at each picture (cost per picture): view, watermark, clutter, real car, pixelated, matches the model. Only the best 12 of each model.
    - Pictures already classified are not sent again (no double cost), unless --again.
    - --only MPN,MPN (or 'missing' or a CSV) to try it on a few models first.
    - The file is saved after every model, so a stop (no internet, a limit) does not lose what was paid.
    - The thinking of the model is switched off (it used all the tokens before writing the answer); if the model does not accept that, it is asked again with more room."""
    import base64
    import anthropic
    client = anthropic.Anthropic()
    model = os.environ.get("MODID_CLAUDE_MODEL", "claude-sonnet-5-5")
    rows = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig")))
    only = _only_set(a)
    by = {}
    for r in rows:
        if a.rematch and (r.get("matches") == "False" or r.get("clutter") == "True") and (only is None or r["mpn"] in only):
            r["view"] = ""                               # Sir 261202: the colour is the MPN, not the picture: ask again with the new rule (only these pictures)
        if only is None or r["mpn"] in only:
            by.setdefault(r["mpn"], []).append(r)
    desc = {r["mpn"]: r.get("google_search", "") for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))} if Path("pictures_plan.csv").exists() else {}

    def save():
        with open("pictures_candidates.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r.keys())), restval="")
            w.writeheader()
            w.writerows(rows)

    state = {"no_thinking": True}
    use = {"in": 0, "out": 0, "sent": 0}

    def ask(raw, mpn, big=False):
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(raw).decode()}},
                   {"type": "text", "text": CLASSIFY_PROMPT.replace("{desc}", desc.get(mpn, ""))}]
        kw = dict(model=model, messages=[{"role": "user", "content": content}], max_tokens=3000 if big else 300)
        for attempt in range(3):
            try:
                if state["no_thinking"] and not big:
                    try:
                        resp = client.messages.create(thinking={"type": "disabled"}, **kw)
                    except anthropic.BadRequestError as e:
                        if "credit" in str(e).lower():
                            raise
                        state["no_thinking"] = False                    # this model does not accept the switch: ask without it, with more room
                        kw["max_tokens"] = 3000
                        resp = client.messages.create(**kw)
                else:
                    kw["max_tokens"] = 3000
                    resp = client.messages.create(**kw)
                use["sent"] += 1
                use["in"] += getattr(resp.usage, "input_tokens", 0)
                use["out"] += getattr(resp.usage, "output_tokens", 0)
                return resp
            except anthropic.AuthenticationError:
                save()
                sys.exit("The API key is not accepted. Check ANTHROPIC_API_KEY in .env (and the credits in the console).")
            except anthropic.BadRequestError as e:
                save()
                sys.exit("The API answered: " + str(e)[:300] + "\n  (if it says the credit balance is low: add credits in the console)")
            except Exception as e:                      # a limit or a stop of the service: wait and try again
                print("  waiting (", type(e).__name__, ")")
                time.sleep(8 * (attempt + 1))
        return None

    unreadable = 0
    for mpn, lst in by.items():
        for r in [x for x in sorted(lst, key=lambda x: -float(x["score"])) if x["image_url"] != "manual"][:12]:     # manual cuts are already checked by a person
            if r.get("view") and not a.again:
                continue                                                                                         # already classified
            try:
                raw = _small_jpeg(r["file"])
            except Exception as e:
                print("  picture not read:", r["file"], e)
                continue
            resp = ask(raw, mpn)
            if resp is None:
                continue
            j, text = _read_answer(resp)
            if j is None and getattr(resp, "stop_reason", "") == "max_tokens":          # the answer was cut: again with more room
                resp = ask(raw, mpn, big=True)
                j, text = _read_answer(resp) if resp is not None else (None, "")
            if j is None:
                unreadable += 1
                print("  the answer could not be read:", r["file"], "| stop:", getattr(resp, "stop_reason", "?"), "|", text[:90].replace("\n", " "))
                continue
            r["view"], r["watermark"], r["pixelated"] = j.get("view", ""), str(j.get("watermark")), str(j.get("pixelated"))
            r["clutter"], r["real_car"], r["matches"] = str(j.get("clutter")), str(j.get("real_car")), str(j.get("matches"))
        save()
        done = [x for x in by[mpn] if x.get("view")]
        cnt = collections.Counter(x["view"] for x in done)
        bad = {k: sum(1 for x in done if x.get(k) == "True") for k in ("watermark", "clutter", "real_car", "pixelated")}
        bad["not this model"] = sum(1 for x in done if x.get("matches") == "False")
        print(f"{mpn}: {len(done)} classified | views {dict(cnt)} | problems {dict((k, v) for k, v in bad.items() if v)}")
    price = next((v for k, v in PRICES.items() if k in model), None)
    cost = f" = about ${(use['in'] * price[0] + use['out'] * price[1]) / 1e6:.3f}" if price else " (price of this model not in the program: see the console)"
    print(f"\n{use['sent']} requests to {model}: {use['in']} input tokens, {use['out']} output tokens{cost}.")
    if unreadable:
        print(f"WARNING: {unreadable} answers could not be read (those pictures stay without classification). Tell me the lines above.")
    print("Compare it with Spending & usage in the console. Next: python pictures_pilot.py pick")



WATERMARK_BOX_PROMPT = (
    'Inspect this image of a die-cast scale model car. Return ONLY valid JSON: '
    '{"watermark": true|false, "regions": [{"x1": 0, "y1": 0, "x2": 1000, "y2": 1000}]}. '
    'Find only visible overlay watermarks: semi-transparent shop names, seller text, logos, or stamped marks '
    'placed on top of the photo. Coordinates are normalized from 0 to 1000, origin at top-left. '
    'Boxes must tightly cover the watermark pixels, with a little margin. Do NOT include car details, '
    'license plates, manufacturer badges, natural reflections, or text that is physically part of the model. '
    'If no overlay watermark is visible, return watermark=false and an empty regions array. '
    'If uncertain, return watermark=false rather than guessing.'
)


def _watermark_regions(client, model, path):
    """Ask vision model for tight normalized boxes around overlay watermarks."""
    import base64
    raw = _small_jpeg(path, side=1400)
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(raw).decode()}},
               {"type": "text", "text": WATERMARK_BOX_PROMPT}]
    resp = client.messages.create(model=model, messages=[{"role": "user", "content": content}], max_tokens=1000)
    j, _ = _read_answer(resp)
    if not j or j.get("watermark") is not True:
        return []
    return j.get("regions") or []


# ---- watermark cleaning --------------------------------------------------------------------------------------------
# Three ways, from the best to the weakest (clean tries them in this order; originals are NEVER changed):
#  1 TEMPLATE  many shops (alpimodel, tacot, ...) stamp the SAME semi-transparent mark, at the same place, on every picture of the same size.
#              From 12+ pictures of one shop and size the program learns the mark (its shape and its transparency) and takes it out by
#              inverting the blend: no guess, no smear, the grille and the lights stay. No API needed.
#  2 CROP      the mark is in a strip at the edge of the picture (carmodel.com at the bottom ...): that strip is cut away.
#  3 INPAINT   only for small marks on a FLAT background. A mark over the car is NOT painted (it would smear the model): it stays CHECK for Sir.
TEMPLATE_MIN = 12          # 9 pictures gave stains on the cars; 50+ gives a clean result
TEMPLATE_DIR = "watermark_templates"


def _shop_key(r):
    return (urllib.parse.urlsplit(r.get("image_url", "")).netloc, str(r.get("width", "")), str(r.get("height", "")))


def _template_path(key):
    return Path(TEMPLATE_DIR) / (re.sub(r"[^A-Za-z0-9.]+", "_", key[0]) + f"_{key[1]}x{key[2]}.npz")


def _estimate_template(files):
    """Learn the mark of a shop from pictures of the same size that all have it. Returns {"m": mask, "a": keep, "c": add} or None.
    Model: picture = a * clean + c   (a < 1 = how much of the car still shows through the mark, c = the colour of the mark).
    The mask comes from the median of the edges of all pictures (the cars change, the mark stays); a and c from a robust fit per pixel."""
    import cv2
    import numpy as np
    imgs = []
    for f in files:
        im = cv2.imread(str(f))
        if im is not None and (not imgs or im.shape == imgs[0].shape):
            imgs.append(im)
    if len(imgs) < TEMPLATE_MIN:
        return None
    h, w = imgs[0].shape[:2]
    grays = [cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for i in imgs]
    mag = np.zeros((h, w), np.float32)
    for y0 in range(0, h, 128):                                  # by bands: little memory also for big pictures
        y1, a0, a1 = min(h, y0 + 128), max(0, y0 - 1), min(h, y0 + 129)
        gx = np.stack([cv2.Sobel(g[a0:a1].astype(np.float32), cv2.CV_32F, 1, 0, ksize=3) for g in grays])
        gy = np.stack([cv2.Sobel(g[a0:a1].astype(np.float32), cv2.CV_32F, 0, 1, ksize=3) for g in grays])
        band = np.sqrt(np.median(gx, 0) ** 2 + np.median(gy, 0) ** 2)
        mag[y0:y1] = band[y0 - a0:y0 - a0 + (y1 - y0)]
    thr = max(30.0, 0.25 * float(np.percentile(mag, 99.9)))      # 30: without a real mark there is only noise
    m = (mag > thr).astype(np.uint8) * 255
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    big = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= 12]
    keep = (np.isin(lab, big) * 255).astype(np.uint8)
    closed = cv2.morphologyEx(keep, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    holes = cv2.bitwise_not(closed)
    cv2.floodFill(holes, np.zeros((h + 2, w + 2), np.uint8), (0, 0), 0)      # what stays = the inside of the letters
    m = cv2.dilate(cv2.bitwise_or(closed, holes), np.ones((3, 3), np.uint8))
    if np.count_nonzero(m) < 200 or np.count_nonzero(m) > 0.12 * h * w:
        return None
    ys, xs = np.nonzero(m)
    wgt = (cv2.dilate(m, np.ones((9, 9), np.uint8)) == 0).astype(np.float32)
    den = cv2.GaussianBlur(wgt, (0, 0), 14) + 1e-6
    I = np.empty((len(imgs), len(ys), 3), np.float32)
    R = np.empty_like(I)
    for k, im in enumerate(imgs):
        f = im.astype(np.float32)
        I[k] = f[ys, xs]
        for ch in range(3):                                       # what the car would be without the mark: the pixels around it
            R[k, :, ch] = (cv2.GaussianBlur(f[:, :, ch] * wgt, (0, 0), 14) / den)[ys, xs]
    order = np.argsort(R, axis=0)
    t3 = max(1, len(imgs) // 3)
    lo, hi = order[:t3], order[-t3:]
    mean_of = lambda A, idx: np.take_along_axis(A, idx, axis=0).mean(axis=0)
    dr = mean_of(R, hi) - mean_of(R, lo)
    ok = dr > 25
    s = np.where(ok, (mean_of(I, hi) - mean_of(I, lo)) / np.where(ok, dr, 1), np.nan)
    if not np.isfinite(s).any():
        return None
    med = float(np.nanmedian(s))
    if med > 0.97 or med < 0.6:                                   # no mark at all, or opaque (it cannot be inverted: inpaint/crop instead)
        return None
    s = np.where(np.isfinite(s), s, med)
    s = np.repeat(np.nanmedian(s, axis=1, keepdims=True), 3, axis=1)          # a watermark has no colour of its own (white or grey): the same in B, G, R.
    a = np.ones((h, w, 3), np.float32)                                         # Per channel estimates gave green and red stains on cars of another colour.
    a[ys, xs] = s
    a = np.clip(cv2.GaussianBlur(a, (0, 0), 1.5), 0.6, 1.0)
    add = np.median(I - a[ys, xs][None] * R, axis=0)                           # median: one odd picture does not move it
    add = np.repeat(add.mean(axis=1, keepdims=True), 3, axis=1)
    c = np.zeros((h, w, 3), np.float32)
    c[ys, xs] = add
    return {"m": m, "a": a, "c": c}


def _apply_template(img_bgr, t):
    import cv2
    import numpy as np
    f = img_bgr.astype(np.float32)
    out = (f - t["c"]) / np.maximum(t["a"], 0.3)
    mm = cv2.GaussianBlur(t["m"].astype(np.float32) / 255, (0, 0), 1.0)[..., None]
    return np.clip(f * (1 - mm) + out * mm, 0, 255).astype(np.uint8)


def clean_with_templates(rows, only=None, again=False):
    """Way 1. Returns the number of pictures cleaned. Needs only opencv (no API key)."""
    import cv2
    import numpy as np
    groups = collections.defaultdict(list)
    for r in rows:
        if (r.get("watermark") == "True" or r.get("original_watermark") == "True") and r.get("image_url") not in ("", "manual") and Path(r.get("file", "")).is_file():
            groups[_shop_key(r)].append(r)
    cleaned = 0
    for key, grp in groups.items():
        todo = [r for r in grp if r.get("watermark") == "True" and (only is None or r["mpn"] in only) and (a_ok(r) or again)]
        if not todo:
            continue
        tp = _template_path(key)
        t = None
        if tp.exists() and not again:
            z = np.load(tp)
            t = {k: z[k] for k in ("m", "a", "c")}
        elif len(grp) >= TEMPLATE_MIN:
            t = _estimate_template([r["file"] for r in grp])
            if t is not None:
                tp.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(tp, **t)
        if t is None:
            continue
        print(f"{key[0]} {key[1]}x{key[2]}: mark learned ({100 * (1 - float(np.median(t['a'][t['m'] > 0]))):.0f}% opaque), {len(todo)} pictures to clean")
        for r in todo:
            im = cv2.imread(r["file"])
            if im is None or im.shape[:2] != t["m"].shape:
                continue
            dest = Path("pictures_cleaned") / r["mpn"] / (Path(r["file"]).stem + "_cleaned.jpg")
            dest.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(dest), _apply_template(im, t), [cv2.IMWRITE_JPEG_QUALITY, 95])
            r["original_watermark"], r["cleaned_file"], r["clean_status"], r["watermark"] = "True", str(dest), "CLEANED (template)", "False"
            cleaned += 1
    return cleaned


def a_ok(r):
    return r.get("clean_status", "").split(" ")[0] != "CLEANED"


def _boxes(regions, w, h):
    out = []
    for box in regions:
        try:
            x1, y1, x2, y2 = (max(0.0, min(1000.0, float(box[k]))) for k in ("x1", "y1", "x2", "y2"))
        except (KeyError, TypeError, ValueError):
            continue
        if x2 > x1 and y2 > y1:
            out.append((x1, y1, x2, y2))
    return out


def _crop_watermark(source, destination, regions):
    """Way 2: all the marks are in a strip at one edge (18% or less): the strip is cut away (at least 70% of the picture must stay)."""
    from PIL import Image
    im = to_rgb(Image.open(source))
    w, h = im.size
    bx = _boxes(regions, w, h)
    if not bx:
        return False, "no reliable watermark region returned"
    x1, y1, x2, y2 = min(b[0] for b in bx), min(b[1] for b in bx), max(b[2] for b in bx), max(b[3] for b in bx)
    box = [0, 0, w, h]
    if y1 >= 820:
        box[3] = max(1, int(h * y1 / 1000) - 3)
    elif y2 <= 180:
        box[1] = int(h * y2 / 1000) + 3
    elif x1 >= 820:
        box[2] = max(1, int(w * x1 / 1000) - 3)
    elif x2 <= 180:
        box[0] = int(w * x2 / 1000) + 3
    else:
        return False, "the mark is inside the picture, not in an edge strip"
    cut = im.crop(tuple(box))
    if cut.width * cut.height < 0.7 * w * h or not big_enough(*cut.size):
        return False, "the cut would leave a picture too small"
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    cut.save(destination, "JPEG", quality=95)
    return True, f"cropped to {cut.width}x{cut.height}"


def _inpaint_watermark(source, destination, regions):
    """Way 3: small marks on a FLAT background only. A mark over the model is not painted (a smear is worse than the mark): it stays for Sir (CHECK)."""
    import cv2
    import numpy as np
    from PIL import Image
    im = to_rgb(Image.open(source))
    w, h = im.size
    mask = np.zeros((h, w), dtype=np.uint8)
    for x1, y1, x2, y2 in _boxes(regions, w, h):
        mask[int(y1 * h / 1000):int(y2 * h / 1000), int(x1 * w / 1000):int(x2 * w / 1000)] = 255
    if not mask.any():
        return False, "no reliable watermark region returned"
    fraction = float(np.count_nonzero(mask)) / float(w * h)
    if fraction > 0.12:
        return False, f"watermark mask is too large ({fraction:.1%}); manual review required"
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    arr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    ring = (cv2.dilate(mask, np.ones((25, 25), np.uint8)) > 0) & (mask == 0)
    if float(np.std(gray[ring])) > 22:
        return False, "the mark is over the model (busy background): not painted, it would smear the car; use CHECK, a clean picture or the cutter"
    result = cv2.inpaint(arr, mask, 5, cv2.INPAINT_TELEA)
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(cv2.cvtColor(result, cv2.COLOR_BGR2RGB)).save(destination, quality=95)
    return True, "inpainted on a flat background; inspect result before use"


def cmd_clean(a):
    """Takes the watermarks out of the candidates that classify marked (originals stay). Order: 1 template of the shop (no API), 2 crop, 3 inpaint on flat background.
    The result goes to pictures_cleaned/<MPN>/ and pick uses it. Open pictures_review.html (python pictures_pilot.py review) and look at them before upload."""
    try:
        import cv2  # noqa: F401
    except ImportError as e:
        sys.exit(f"Missing dependency: {e}. Install with: pip install opencv-python")
    if not Path("pictures_candidates.csv").exists():
        sys.exit("Run find and classify first; pictures_candidates.csv was not found.")
    rows = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig")))
    only = _only_set(a)

    def save():
        fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
        with open("pictures_candidates.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields, restval="")
            w.writeheader()
            w.writerows(rows)

    changed = clean_with_templates(rows, only, a.again)
    save()
    print(f"Way 1 (template of the shop): {changed} pictures cleaned.")
    left = [r for r in rows if r.get("watermark") == "True" and (only is None or r.get("mpn") in only) and a_ok(r) and (a.again or not r.get("clean_status", "").startswith(("NOT CLEANED", "REVIEW", "FAILED")))
            and Path(r.get("file", "")).is_file()]
    if left and not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"{len(left)} pictures have another watermark: for those, ANTHROPIC_API_KEY is needed (ways 2 and 3).")
        left = []
    if left:
        try:
            import anthropic
        except ImportError:
            sys.exit("Missing dependency: anthropic. Install with: pip install anthropic")
        client = anthropic.Anthropic()
        model = os.environ.get("MODID_CLAUDE_MODEL", "claude-sonnet-5-5")
        print(f"{len(left)} pictures with another watermark: Claude finds where it is (cost: one request each).")
        for r in left:
            source = Path(r["file"])
            try:
                regions = _watermark_regions(client, model, str(source))
                if not regions:
                    r["clean_status"] = "NOT CLEANED: no reliable overlay region detected"
                    print(r["mpn"], source.name, "-> no reliable watermark region")
                    continue
                dest = Path("pictures_cleaned") / r["mpn"] / (source.stem + "_cleaned.jpg")
                ok, note = _crop_watermark(source, dest, regions)
                way = "crop"
                if not ok:
                    ok, note = _inpaint_watermark(source, dest, regions)
                    way = "inpaint"
                if ok:
                    r["original_watermark"], r["cleaned_file"], r["clean_status"], r["watermark"] = "True", str(dest), f"CLEANED ({way})", "False"
                    changed += 1
                else:
                    r["clean_status"] = "REVIEW: " + note
                print(r["mpn"], source.name, "->", note)
            except Exception as e:
                r["clean_status"] = "FAILED: " + str(e)[:180]
                print(r["mpn"], source.name, "-> FAILED:", str(e)[:180])
            save()
    save()
    print(f"\nCleaned copies: {changed}. Originals remain unchanged in their original folders.")
    print("Next: python pictures_pilot.py pick   then   python pictures_pilot.py review   (look at pictures_cleaned/ before upload)")


def pick_rows(rows, all_mpns=()):
    """Best picture of each view; without the classification the 4 best different pictures are proposed with the view empty."""
    by, out = {}, []
    for m in all_mpns:                                  # a model without candidates also gets its row (NO PICTURE)
        by.setdefault(m, [])
    for r in rows:
        by.setdefault(r["mpn"], []).append(r)
    for mpn, lst in by.items():
        lst = sorted(lst, key=lambda x: -float(x["score"]) + (25 if str(x.get("clean_status", "")).startswith("CLEANED") else 0))      # a picture that never had a mark is better than a cleaned one
        ok = [r for r in lst if r.get("watermark") != "True" and r.get("pixelated") != "True"
              and r.get("clutter") != "True" and r.get("real_car") != "True" and r.get("matches") != "False"]       # Sir 261126: no watermark, no logos, no trash, no real car
        chosen = {}
        if any(r.get("view") for r in lst):
            for v in VIEWS:
                c = next((r for r in ok if r.get("view") == v), None)
                if c:
                    chosen[v] = c
        else:
            for v, c in zip(VIEWS, ok[:4]):
                chosen[v] = c
        # Sir 261126: ONE picture is enough (the front, the main one); the others (back, right, left) are additional, only if they are ok
        mark = "" if "front" in chosen or (chosen and not any(r.get("view") for r in lst)) else "NO FRONT PICTURE: it needs a new source"
        relaxed = None
        if "front" not in chosen and any(r.get("view") for r in lst):
            # Sir 261202: every card must have a picture. No clean front: the best front WITH problems is proposed, marked, and Sir decides (use = CHECK).
            def problems(r):
                return [t for k, t in (("watermark", "watermark"), ("clutter", "trash"), ("real_car", "real car"), ("pixelated", "pixelated")) if r.get(k) == "True"] \
                       + (["not this model?"] if r.get("matches") == "False" else [])
            for views in (("front",), ("left", "right"), ("back", "other")):
                cs = [r for r in lst if r.get("view") in views and r.get("real_car") != "True" and r.get("pixelated") != "True"]
                if cs:
                    best = min(cs, key=lambda r: (len(problems(r)), "watermark" in problems(r), -float(r["score"])))
                    relaxed = (best, problems(best), views[0])
                    break
        if relaxed:
            r, pr, vw = relaxed
            chosen = {**{k: v for k, v in chosen.items()}}
            selected_file = r.get("cleaned_file") if r.get("clean_status") == "CLEANED" and Path(r.get("cleaned_file", "")).is_file() else r["file"]
            out.append({"mpn": mpn, "view": r.get("view", vw), "file": selected_file, "image_url": r["image_url"], "page": r["page"], "width": r["width"], "height": r["height"],
                        "watermark": r.get("watermark", ""), "use": "CHECK",
                        "mark": f"NO CLEAN FRONT: best available, with: {', '.join(pr) or 'nothing found, but it is not a front'}. Sir decides, or Matrix pictures."})
        if not chosen and not relaxed:
            out.append({"mpn": mpn, "view": "", "file": "", "image_url": "", "page": "", "width": "", "height": "", "watermark": "", "use": "NO", "mark": "NO PICTURE: it needs a new source"})
        for v, r in chosen.items():
            guessed = "" if any(x.get("view") for x in lst) else " (view not classified: check)"
            try:
                small_mark = f" SMALL PICTURE ({r['width']}x{r['height']}): a bigger one is needed." if not big_enough(int(r["width"]), int(r["height"])) else ""
            except (TypeError, ValueError):
                small_mark = ""
            selected_file = r.get("cleaned_file") if r.get("clean_status") == "CLEANED" and Path(r.get("cleaned_file", "")).is_file() else r["file"]
            cleaned_mark = " WATERMARK CLEANED by the program: look at it in pictures_review.html." if selected_file != r["file"] else ""
            out.append({"mpn": mpn, "view": v, "file": selected_file, "image_url": r["image_url"], "page": r["page"], "width": r["width"], "height": r["height"],
                        "watermark": r.get("watermark", ""), "use": "YES", "mark": (mark + small_mark + guessed + cleaned_mark).strip()})
    return out


def add_placeholders(out, plan_text):
    """LAST RESORT (Sir: every model must have a picture). A model with NO picture (use = NO) gets the front picture of a SISTER model: the same car (same name and scale in
    the plan), another colour. It is marked use = CHECK and PLACEHOLDER, so it is NOT uploaded until Sir writes YES; the real photo replaces it when a source appears (find/auto run again)."""
    def car_key(m):
        t = plan_text.get(m, "")
        return " ".join(_name_tokens(t, m)) + "|" + ("1:18" if m.startswith("MXL") else "1:43")
    fronts = {}
    for r in out:
        if r["view"] == "front" and r["use"] in ("YES", "CHECK") and r["file"] and "PLACEHOLDER" not in r["mark"]:
            cur = fronts.get(car_key(r["mpn"]), {})
            if r["mpn"] not in cur or (cur[r["mpn"]]["use"] != "YES" and r["use"] == "YES"):
                cur[r["mpn"]] = r
            fronts[car_key(r["mpn"])] = cur
    done = []
    for r in out:
        if r["use"] != "NO" or r["file"]:
            continue
        sis = fronts.get(car_key(r["mpn"]), {})
        pick = sorted(sis.values(), key=lambda x: (x["use"] != "YES", x["mpn"]))
        if not pick or not plan_text.get(r["mpn"]):
            continue
        s = pick[0]
        r.update(view="front", file=s["file"], image_url=s["image_url"], page=s["page"], width=s["width"], height=s["height"], watermark=s.get("watermark", ""), use="CHECK",
                 mark=f"PLACEHOLDER: same car, OTHER COLOUR (picture of {s['mpn']}). Not uploaded until Sir writes YES. The real photo of this colour is still needed.")
        done.append((r["mpn"], s["mpn"]))
    return done


def auto_approve(out):
    """NO HAND CHECK: the answers of classify decide. Every model gets its picture, in this order of quality:
       CLEAN                  no watermark, no trash, the right model (already YES)
       WATERMARK / TRASH      the best picture of the model with a mark or clutter, but the right car, not pixelated, not a real car -> accepted
       NO FRONT (MAIN)        the model has no front at all: its best side picture becomes the main picture (B17.a)
       PLACEHOLDER            the sister model (same car, other colour), only for a model with nothing else (see add_placeholders)
    A picture that classify says is 'not this model' is never accepted. The quality of each row is written in the column quality (and in pictures_report.csv) so a better
    photo can replace it later (run auto again)."""
    for r in out:
        r.setdefault("quality", "")
        r["mark"] = r["mark"].replace(" Sir decides, or Matrix pictures.", "").replace(" Not uploaded until Sir writes YES.", "")      # nobody decides by hand in this mode
        if r["use"] == "YES":
            r["quality"] = "CLEAN"
    for r in out:
        if r["use"] == "CHECK" and "PLACEHOLDER" in r["mark"]:
            r["quality"], r["use"] = "PLACEHOLDER (other colour)", "YES"
            continue
        if r["use"] != "CHECK":
            continue
        if "not this model?" in r["mark"]:                   # the wrong car: rejected; the model falls to the placeholder
            r.update(use="NO", file="", image_url="", page="", width="", height="", mark="NO PICTURE: the only candidate is not this model")
            continue
        r["quality"] = "WATERMARK / TRASH" if r["view"] == "front" else "NO FRONT (MAIN)"
        if r["view"] != "front":
            r["mark"] += f" Used as the main picture (it was the {r['view']} view)."
            r["view"] = "front"
        r["use"] = "YES"
    return out


def cmd_pick(a):
    rows = list(csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig")))
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))] if Path("pictures_plan.csv").exists() else []
    out = pick_rows(rows, plan)
    auto = getattr(a, "auto_approve", False)
    if auto:                                                  # the wrong car is out BEFORE the placeholder looks for a sister
        for r in out:
            if r["use"] == "CHECK" and "not this model?" in r["mark"]:
                r.update(use="NO", file="", image_url="", page="", width="", height="", mark="NO PICTURE: the only candidate is not this model")
    models = list(dict.fromkeys(plan or [r["mpn"] for r in out]))
    clean = {r["mpn"] for r in out if r["view"] == "front" and r["use"] == "YES"}
    check = {r["mpn"] for r in out if r["use"] == "CHECK"} - clean
    none = [m for m in models if m not in clean and m not in check]
    if not a.no_placeholder and Path("pictures_plan.csv").exists():
        plan_text = {r["mpn"]: r.get("google_search", "") for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))}
        ph = add_placeholders(out, plan_text)
        if ph:
            print("PLACEHOLDERS (same car, other colour): " + ", ".join(f"{m}<-{src}" for m, src in ph))
    if auto:
        auto_approve(out)
    for r in out:
        r.setdefault("quality", "")
    with open("pictures_pick.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["mpn", "view", "file", "image_url", "page", "width", "height", "watermark", "use", "mark", "quality"])
        w.writeheader()
        w.writerows(out)
    print("pictures_pick.csv:", len(out), "rows." + ("" if auto else " Sir: write NO in the column use for a picture that is not good."))
    print(f"\nModels with a clean front picture: {len(clean)} of {len(models)}")
    print(f"Models with only a picture WITH problems: {len(check)}")
    print(f"Models with no picture at all (before the placeholder): {len(none)}")
    if check:
        print("  CHECK:", ", ".join(sorted(check)))
    if none:
        print("  NONE: ", ", ".join(sorted(none)))
    if auto:
        q = collections.Counter(r["quality"] for r in out if r["use"] == "YES" and r["view"] == "front")
        main = {r["mpn"] for r in out if r["use"] == "YES" and r["view"] == "front"}
        miss = [m for m in models if m not in main]
        print(f"\nAUTOMATIC DECISION: {len(main)} of {len(models)} models have a main picture: " + ", ".join(f"{k} {v}" for k, v in q.items()))
        if miss:
            print(f"  Still no picture at all (no source, no sister model): {', '.join(sorted(miss))}")
        with open("pictures_report.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["mpn", "quality", "source_page", "note"])
            for m in models:
                r = next((x for x in out if x["mpn"] == m and x["view"] == "front" and x["use"] == "YES"), None)
                w.writerow([m, r["quality"] if r else "NONE", r["page"] if r else "", (r["mark"] if r else "no picture found anywhere")])
        print("  pictures_report.csv: the quality of every model (to replace the weak ones later).")
    ph = sorted(r["mpn"] for r in out if "PLACEHOLDER" in r.get("mark", ""))
    if ph and not auto:
        print(f"  Of the CHECK models, {len(ph)} have only a PLACEHOLDER (another colour of the same car): {', '.join(ph)}")


def write_links(prod_path, out_path, links):
    """links: {mpn: {view: url}} -> B17.a to B17.d of the sheet (the file of PROD_db 261119 or later has these columns)."""
    import openpyxl
    wb = openpyxl.load_workbook(prod_path)
    ws = wb[PROD_SHEET]
    col = {c.value: c.column for c in ws[3] if c.value}
    for need in B17.values():
        if need not in col:
            raise SystemExit(f"The column {need} is not in the PROD_db. Use the file PROD_db 261119 (with B17.a to B17.d).")
    rows = {ws.cell(r, col["B1"]).value: r for r in range(7, ws.max_row + 1) if ws.cell(r, col["B1"]).value}
    n = 0
    for mpn, v in links.items():
        if mpn in rows:
            for view, url in v.items():
                ws.cell(rows[mpn], col[B17[view]]).value = url
                n += 1
    wb.save(out_path)
    return n


def models_without_main_picture():
    """Models of pictures_plan.csv that have no row use = YES with a front picture in pictures_pick.csv."""
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))] if Path("pictures_plan.csv").exists() else []
    have = set()
    if Path("pictures_pick.csv").exists():
        have = {r["mpn"] for r in csv.DictReader(open("pictures_pick.csv", encoding="utf-8-sig"))
                if r["use"].strip().upper() == "YES" and r["view"] == "front" and r["file"] and Path(r["file"]).is_file()}
    return [m for m in plan if m not in have], len(plan)


def cmd_upload(a):
    missing, total = models_without_main_picture()                 # Sir: upload ONLY when all the models have a picture
    if missing and not getattr(a, "force_upload", False):
        print(f"UPLOAD NOT DONE: {total - len(missing)} of {total} models have a main picture. Nothing is uploaded until ALL have one.")
        print("  Missing: " + ", ".join(missing))
        print("  Run auto again (new sources) or add pages in pictures_extra_urls.csv. (--force-upload to upload the others anyway.)")
        return
    from PIL import Image
    import boto3
    ep = os.environ["IMAGEKIT_URL_ENDPOINT"].rstrip("/")
    s3 = boto3.client("s3", endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
                      aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"], aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"], region_name="auto")
    bucket, links = os.environ["R2_BUCKET"], {}
    for r in csv.DictReader(open("pictures_pick.csv", encoding="utf-8-sig")):
        if r["use"].strip().upper() != "YES" or not r["file"]:
            continue
        key = f"{r['mpn']}/{r['mpn']}_{r['view']}.jpg"                 # MPN_front.jpg, MPN_back.jpg, MPN_right.jpg, MPN_left.jpg
        buf = io.BytesIO()
        to_rgb(Image.open(r["file"])).save(buf, "JPEG", quality=92)
        s3.put_object(Bucket=bucket, Key=key, Body=buf.getvalue(), ContentType="image/jpeg")
        links.setdefault(r["mpn"], {})[r["view"]] = f"{ep}/{key}"
        print("uploaded", key)
    n = write_links(a.prod, "prod_db_with_pictures.xlsx", links)
    print(f"prod_db_with_pictures.xlsx: {n} links written. Check in ImageKit that the path of the R2 origin is the same as the key.")


# ------------------------------------------------------------------ self test
def selftest():
    from PIL import Image, ImageDraw
    import tempfile, openpyxl
    ok = True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print(("OK   " if cond else "FAIL ") + name)

    html = ('<html><head><meta property="og:image" content="/img/big/car-front.jpg"></head><body>'
            '<img src="/img/logo.png"><img src="/img/thumb/car-back.jpg" srcset="/img/a.jpg 300w, /img/car-back-2000.jpg 2000w">'
            '<a href="/zoom/side.webp">x</a><img src="data:image/png;base64,AAA"></body></html>')
    urls = image_urls(html, "https://shop.example/p/1")
    check("html: og:image first", urls[0] == "https://shop.example/img/big/car-front.jpg")
    check("html: logo and data: out", not any("logo" in u or u.startswith("data:") for u in urls))
    check("html: biggest of srcset", "https://shop.example/img/car-back-2000.jpg" in urls)
    check("html: link to a picture", "https://shop.example/zoom/side.webp" in urls)
    p = {"B8.b": "Alfa Romeo 2000S Coupe by Michelotti - Vignale (Silver)", "B10": "SILVER", "N1": "1:43"}
    check("scale from the code when N1 is empty (MXL = 1:18)", search_text("MXL0604-051", {"B8.b": "Ferrari 250 GT (Red)"}).startswith("MXL0604-051 MATRIX 1:18 "))
    check("search text = example of Sir", search_text("MX40102-051", p) == "MX40102-051 MATRIX 1:43 Alfa Romeo 2000S Coupe Michelotti - Vignale")
    import datetime
    check("scale 1:43 read by Excel as a time", clean(datetime.time(1, 43)) == "1:43" and clean(datetime.time(1, 18)) == "1:18")
    check("score: pixelated = 0", score(300, 200, 20000) == 0 and score(1200, 800, 300000) > score(800, 500, 100000) > 0)
    pal = Image.new("P", (10, 10)); pal.info["transparency"] = 0
    check("transparent picture on white background", to_rgb(pal).mode == "RGB" and to_rgb(Image.new("RGBA", (4, 4), (0, 0, 0, 0))).getpixel((0, 0)) == (255, 255, 255))
    im1 = Image.new("RGB", (900, 600), (200, 30, 30)); ImageDraw.Draw(im1).rectangle([100, 100, 500, 400], fill=(10, 10, 10))
    im2 = im1.resize((450, 300))
    check("ahash: the same picture in another size", hamming(ahash(im1), ahash(im2)) <= 4)
    im3 = Image.new("RGB", (900, 600), (255, 255, 255)); ImageDraw.Draw(im3).ellipse([300, 100, 800, 500], fill=(0, 0, 0))
    check("ahash: another picture", hamming(ahash(im1), ahash(im3)) > 4)
    cand = [
        {"mpn": "A", "file": "a1", "score": "50", "view": "front", "watermark": "False", "pixelated": "False", "image_url": "", "page": "", "width": "", "height": ""},
        {"mpn": "A", "file": "a2", "score": "70", "view": "front", "watermark": "True", "pixelated": "False", "image_url": "", "page": "", "width": "", "height": ""},
        {"mpn": "A", "file": "a3", "score": "40", "view": "back", "watermark": "False", "pixelated": "False", "image_url": "", "page": "", "width": "", "height": ""},
        {"mpn": "B", "file": "b1", "score": "60", "view": "", "watermark": "", "pixelated": "", "image_url": "", "page": "", "width": "", "height": ""},
        {"mpn": "B", "file": "b2", "score": "55", "view": "", "watermark": "", "pixelated": "", "image_url": "", "page": "", "width": "", "height": ""},
    ]
    pk = pick_rows(cand)
    a_rows = {r["view"]: r["file"] for r in pk if r["mpn"] == "A"}
    check("pick: front without water seal (a1, not a2)", a_rows.get("front") == "a1" and a_rows.get("back") == "a3")
    check("pick: one front picture is enough (no mark)", all(r["mark"] == "" for r in pk if r["mpn"] == "A"))
    cand2 = [{"mpn": "C", "file": "c1", "score": "90", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "True", "real_car": "False", "image_url": "", "page": "", "width": "", "height": ""},
             {"mpn": "C", "file": "c2", "score": "80", "view": "right", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "image_url": "", "page": "", "width": "", "height": ""},
             {"mpn": "D", "file": "d1", "score": "90", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "True", "image_url": "", "page": "", "width": "", "height": ""}]
    pk3 = pick_rows(cand2)
    check("pick: trash and real car are not YES; no clean front gets a mark; a real car is never proposed",
          [r["file"] for r in pk3 if r["mpn"] == "C" and r["use"] == "YES"] == ["c2"] and any(r["mpn"] == "C" and r["use"] == "CHECK" and r["file"] == "c1" for r in pk3)
          and all("NO FRONT" in r["mark"] for r in pk3 if r["mpn"] == "C" and r["use"] == "YES")
          and any(r["mpn"] == "D" and r["use"] == "NO" for r in pk3))
    check("pick: without classification, view must be checked", all("not classified" in r["mark"] for r in pk if r["mpn"] == "B"))
    h2 = '<html><head><base href="https://shop.example/"></head><body><img src="files/Foto/a-1200.jpg"></body></html>'
    check("html: Shopify template {width} becomes a size", image_urls('<img data-src="//cdn.shop/products/a_{width}x.jpg"><img src="/p/b_%7Bwidth%7Dx.jpg">', "https://shop.example/p")
          == ["https://cdn.shop/products/a_1600x.jpg", "https://shop.example/p/b_1600x.jpg"])
    check("big enough: 800x387 yes (wide), 560x300 no, 800x252 no, 600x600 yes", big_enough(800, 387) and not big_enough(560, 300) and not big_enough(800, 252) and big_enough(600, 600))
    check("html: <base href> is used", "https://shop.example/files/Foto/a-1200.jpg" in image_urls(h2, "https://shop.example/en/cars/model-1"))
    check("404 fallback: path from the root", root_alt("https://shop.example/en/cars/m1", "https://shop.example/en/cars/files/a.jpg") == "https://shop.example/files/a.jpg"
          and root_alt("https://shop.example/m1", "https://shop.example/files/a.jpg") is None)
    pk2 = pick_rows(cand, ["A", "B", "Z"])
    check("pick: model without candidates gets a NO PICTURE row", any(r["mpn"] == "Z" and r["use"] == "NO" and "NO PICTURE" in r["mark"] for r in pk2))
    eb = [{"title": "Matrix MX40604-042 Ferrari 400 Superamerica 1:43", "itemWebUrl": "https://ebay/1", "seller": {"username": "a"}, "image": {"imageUrl": "https://i.ebayimg.com/images/g/x/s-l225.jpg"}, "additionalImages": [{"imageUrl": "https://i.ebayimg.com/images/g/y/s-l225.jpg"}]},
          {"title": "Matrix MX40604-043 Ferrari 400", "itemWebUrl": "https://ebay/2", "image": {"imageUrl": "https://i.ebayimg.com/images/g/z/s-l225.jpg"}},
          {"title": "Lot MX40604-042 and MX40604-041 Ferrari", "itemWebUrl": "https://ebay/3", "image": {"imageUrl": "https://i.ebayimg.com/images/g/w/s-l225.jpg"}},
          {"title": "matrix mx40604042 ferrari", "itemWebUrl": "https://ebay/4", "image": {"imageUrl": "https://i.ebayimg.com/images/g/v/s-l500.jpg"}}]
    eo = ebay_items_for("MX40604-042", eb)
    check("ebay: only the listings of this model (not 043, not a lot of two models); big picture size",
          [x[0] for x in eo] == ["https://ebay/1", "https://ebay/4"] and eo[0][4][0].endswith("/s-l1600.jpg") and len(eo[0][4]) == 2)
    shot = Image.new("RGB", (1000, 700), (255, 255, 255)); ImageDraw.Draw(shot).rectangle([300, 200, 700, 450], fill=(180, 20, 20))
    tr = trim_border(shot)
    check("cutter: the plain margin is trimmed", tr.width < 450 and tr.height < 300 and tr.width >= 400)
    oh = ('<div><img src="https://matrixscalemodels.nl/Images/Item_5962_Site_1_a_1000.jpg"><img src="https://matrixscalemodels.nl/Images/Item_5962_Site_1_b_1000.png">'
          '<img src="https://matrixscalemodels.nl/Images/Item_5962_Site_1_a_300.jpg"><p>Artikel nummer</p><p>MX10402-023</p></div>'
          '<div><img src="Images/Item_6888_Site_1_c_1000.jpg"><img src="Images/Item_6888_Site_1_c_300.jpg"><p>Artikel nummer</p><p>MXL0604-022</p></div>')
    oi = official_items(oh, "https://matrixscalemodels.nl/products.aspx")
    check("official site: pictures go with the next article number", oi.get("MX10402-023") == ["https://matrixscalemodels.nl/Images/Item_5962_Site_1_a_1000.jpg", "https://matrixscalemodels.nl/Images/Item_5962_Site_1_b_1000.png"]
          and oi.get("MXL0604-022") == ["https://matrixscalemodels.nl/Images/Item_6888_Site_1_c_1000.jpg"])
    tp = tempfile.mkdtemp()
    sp = Path(tp) / "pictures_pages" / "Q1"
    sp.mkdir(parents=True)
    (sp / "a.html").write_text('<!-- saved from url=(0040)https://shop.example/en/p/m1 -->\n<html><body><img src="/img/car-big.jpg"></body></html>', encoding="utf-8")
    (sp / "b.html").write_text("<html></html>", encoding="utf-8"); (sp / "b.html.url").write_text("https://other.example/x", encoding="utf-8")
    sv = saved_pages("Q1", str(Path(tp) / "pictures_pages"))
    check("saved page: address from the browser comment and from the .url file", [u for u, h in sv] == ["https://shop.example/en/p/m1", "https://other.example/x"]
          and image_urls(sv[0][1], sv[0][0]) == ["https://shop.example/img/car-big.jpg"])
    tmpc = tempfile.mkdtemp()
    f1, f2 = save_manual(shot, "ZZ", "front", tmpc), save_manual(shot, "ZZ", "front", tmpc)
    check("cutter: saved as front.jpg and front_2.jpg", f1.name == "front.jpg" and f2.name == "front_2.jpg" and save_manual(shot, "ZZ", "", tmpc).name == "other.jpg")
    cand3 = [{"mpn": "E", "file": "m1", "score": "1500", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "image_url": "manual", "page": "manual", "width": "", "height": ""},
             {"mpn": "E", "file": "e2", "score": "300", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "image_url": "u", "page": "p", "width": "", "height": ""}]
    cand4 = [{"mpn": "F", "file": "f1", "score": "90", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "matches": "False", "image_url": "u", "page": "p", "width": "", "height": ""},
             {"mpn": "F", "file": "f2", "score": "80", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "matches": "True", "image_url": "u", "page": "p", "width": "", "height": ""}]
    check("pick: a picture of another car or colour is out", [r["file"] for r in pick_rows(cand4) if r["mpn"] == "F"] == ["f2"])
    cand5 = [{"mpn": "G", "file": "g1", "score": "90", "view": "front", "watermark": "True", "pixelated": "False", "clutter": "False", "real_car": "False", "matches": "True", "image_url": "u", "page": "p", "width": "800", "height": "600"},
             {"mpn": "G", "file": "g2", "score": "80", "view": "front", "watermark": "True", "pixelated": "False", "clutter": "True", "real_car": "False", "matches": "True", "image_url": "u", "page": "p", "width": "800", "height": "600"}]
    pk5 = [r for r in pick_rows(cand5) if r["mpn"] == "G"]
    check("pick: no clean front -> the best one with problems, use = CHECK", len(pk5) == 1 and pk5[0]["file"] == "g1" and pk5[0]["use"] == "CHECK" and "watermark" in pk5[0]["mark"])
    check("pick: the manual cut wins", [r["file"] for r in pick_rows(cand3) if r["mpn"] == "E"] == ["m1"])
    check("ebay: other spellings of the MPN (MX 40604-053, MX40604053, MXL 0604-031)", {"MX 40604-053", "MX40604053"} <= set(mpn_spellings("MX40604-053")) and "MXL 0604-031" in mpn_spellings("MXL0604-031") and "MX40604-053" not in mpn_spellings("MX40604-053"))
    cand6 = [{"mpn": "H", "file": "h1", "score": "90", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "matches": "True", "image_url": "u", "page": "p", "width": "800", "height": "600", "clean_status": "CLEANED (template)", "cleaned_file": ""},
             {"mpn": "H", "file": "h2", "score": "80", "view": "front", "watermark": "False", "pixelated": "False", "clutter": "False", "real_car": "False", "matches": "True", "image_url": "u2", "page": "p", "width": "800", "height": "600"}]
    check("pick: a picture that never had a mark is better than a cleaned one", [r["file"] for r in pick_rows(cand6) if r["mpn"] == "H"] == ["h2"])
    try:
        import cv2, numpy as np
        rng = np.random.default_rng(1)
        hh, ww = 300, 400
        wmask = np.zeros((hh, ww), np.uint8)
        cv2.putText(wmask, "SHOP", (110, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.8, 255, 5)
        alpha = (wmask > 0)[..., None] * 0.22
        td, files, clean_imgs, marked_imgs = tempfile.mkdtemp(), [], [], []
        for k in range(16):
            bg = np.full((hh, ww, 3), int(rng.integers(60, 200)), np.uint8)
            for _ in range(6):
                x0, y0 = int(rng.integers(0, ww - 120)), int(rng.integers(0, hh - 90))
                cv2.rectangle(bg, (x0, y0), (x0 + int(rng.integers(50, 120)), y0 + int(rng.integers(30, 90))), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
            bg = cv2.GaussianBlur(bg, (0, 0), 1.2)
            mk = np.clip(bg.astype(np.float32) * (1 - alpha) + 255 * alpha, 0, 255).astype(np.uint8)
            fn = str(Path(td) / f"{k}.png")
            cv2.imwrite(fn, mk)
            files.append(fn); clean_imgs.append(bg); marked_imgs.append(mk)
        t = _estimate_template(files)
        check("template: the mark of a shop is learned from 16 pictures", t is not None and 150 < np.count_nonzero(t["m"]) < 0.12 * hh * ww)
        if t is not None:
            inside = t["m"] > 0
            before = np.mean([np.abs(m_.astype(float) - c_.astype(float))[inside].mean() for m_, c_ in zip(marked_imgs, clean_imgs)])
            after = np.mean([np.abs(_apply_template(m_, t).astype(float) - c_.astype(float))[inside].mean() for m_, c_ in zip(marked_imgs, clean_imgs)])
            check(f"template: the error inside the mark goes down ({before:.1f} -> {after:.1f})", after < 0.6 * before)
        check("template: 5 pictures are not enough, no mark learned", _estimate_template(files[:5]) is None)
        plain = []
        for k in range(14):
            fn = str(Path(td) / f"p{k}.png"); cv2.imwrite(fn, cv2.GaussianBlur(np.clip(rng.normal(120, 40, (hh, ww, 3)), 0, 255).astype(np.uint8), (0, 0), 1.5)); plain.append(fn)
        check("template: pictures without a common mark give no template (no invented mark)", _estimate_template(plain) is None)
        cr_src = Path(td) / "strip.png"
        pic = np.full((600, 800, 3), 255, np.uint8); cv2.rectangle(pic, (200, 120), (600, 400), (30, 30, 200), -1); cv2.putText(pic, "shop.com", (600, 580), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
        cv2.imwrite(str(cr_src), pic)
        ok_c, note_c = _crop_watermark(str(cr_src), str(Path(td) / "strip_c.jpg"), [{"x1": 600, "y1": 900, "x2": 1000, "y2": 990}])
        ok_in, _ = _crop_watermark(str(cr_src), str(Path(td) / "strip_i.jpg"), [{"x1": 400, "y1": 300, "x2": 600, "y2": 500}])
        check("crop: a mark in the bottom strip is cut away; a mark inside the picture is not cropped", ok_c and Image.open(Path(td) / "strip_c.jpg").height < 590 and not ok_in)
        busy = Path(td) / "busy.png"
        cv2.imwrite(str(busy), np.clip(rng.normal(120, 70, (300, 400, 3)), 0, 255).astype(np.uint8))
        ok_b, note_b = _inpaint_watermark(str(busy), str(Path(td) / "busy_c.jpg"), [{"x1": 400, "y1": 400, "x2": 600, "y2": 500}])
        ok_f, _ = _inpaint_watermark(str(cr_src), str(Path(td) / "flat_c.jpg"), [{"x1": 600, "y1": 900, "x2": 1000, "y2": 990}])
        check("inpaint: only on a flat background (a mark over a busy area is not painted)", ok_f and not ok_b and "smear" in note_b)
        shutil.rmtree(td, ignore_errors=True)
    except ImportError:
        print("SKIP template/crop tests: pip install opencv-python numpy")
    tmp = tempfile.mkdtemp()
    src = Path(__file__).with_name("prod_db.xlsx")
    if src.exists():
        wb = openpyxl.load_workbook(src)
        ws = wb[PROD_SHEET]
        if "B17.a" not in [c.value for c in ws[3]]:
            print("SKIP write_links test: prod_db.xlsx has no B17.a (use the file PROD_db 261119)")
        else:
            col = {c.value: c.column for c in ws[3] if c.value}
            mpn = next(ws.cell(r, col["B1"]).value for r in range(7, ws.max_row) if ws.cell(r, col["B1"]).value)
            n = write_links(str(src), f"{tmp}/o.xlsx", {mpn: {"front": "https://ik.example/f.jpg", "left": "https://ik.example/l.jpg"}})
            w2 = openpyxl.load_workbook(f"{tmp}/o.xlsx")[PROD_SHEET]
            r = next(r for r in range(7, w2.max_row + 1) if w2.cell(r, col["B1"]).value == mpn)
            check("write_links: B17.a and B17.d", n == 2 and w2.cell(r, col["B17.a"]).value.endswith("f.jpg") and w2.cell(r, col["B17.d"]).value.endswith("l.jpg"))
    shutil.rmtree(tmp, ignore_errors=True)
    print("all tests passed" if ok else "SOME TESTS FAILED")
    sys.exit(0 if ok else 1)



# ------------------------------------------------------------------ AUTOMATIC: discover + auto (no hand work)

BAD_HOSTS = ("bing.com", "duckduckgo.com", "microsoft.com", "pinterest.", "facebook.", "instagram.", "youtube.", "tiktok.", "wikipedia.", "reddit.", "aliexpress.")


def _extract_search_hits(resp):
    """The pages (url, title) that the web_search tool of Claude returned in one answer."""
    hits = []
    for blk in getattr(resp, "content", []) or []:
        if getattr(blk, "type", "") != "web_search_tool_result":
            continue
        res = getattr(blk, "content", None)
        if not isinstance(res, list):                       # an error object: no pages
            continue
        for it in res:
            u = getattr(it, "url", None)
            if u:
                hits.append((u, getattr(it, "title", "") or ""))
    return hits


def _name_tokens(search_text, mpn):
    """The words of the car in the search text of the plan ('MX50604-111 MATRIX 1:43 Ferrari 330 GT Shooting Brake 1965'): 330, gt, shooting, brake, 1965 ..."""
    t = search_text.replace(mpn, " ")
    t = re.sub(r"\b1[:/]\d+\b", " ", t)
    words = [w for w in re.split(r"[^A-Za-z0-9]+", t.lower()) if w]
    return [w for w in dict.fromkeys(words) if w not in ("ferrari", "matrix", "by", "the", "and", "scale", "models", "model", "coupe", "red", "blue", "black", "white", "silver", "green", "yellow", "grey", "gray") and (len(w) >= 3 or w.isdigit())]


def _filter_hits(mpn, hits, known, search_text="", extra_ok=0):
    """1) pages whose title or address has the MPN (any spelling); 2) pages of MATRIX whose title or address has the NAME of the car (many shops never write the code): at least 3 of its words
    (or all, if the name is short). classify throws away the wrong model later."""
    keys = [_norm_mpn(x) for x in [mpn] + mpn_spellings(mpn) + mtx_spellings(mpn)]
    toks = _name_tokens(search_text, mpn)
    need = min(3, len(toks))
    good, named, rest = [], [], []
    for u, t in hits:
        host = urllib.parse.urlsplit(u).netloc.lower()
        if u in known or any(b in host for b in BAD_HOSTS):
            continue
        blob = (u + " " + t).lower()
        if any(k in _norm_mpn(u + " " + t) for k in keys):
            good.append(u)
        elif toks and "matrix" in blob and sum(1 for w in toks if w in blob) >= need and not re.search(r"MT?X[RL]?\d{4,5}-?\d{3}", u + " " + t, re.I):
            named.append(u)
        else:
            rest.append(u)
    return list(dict.fromkeys(good + named + rest[:extra_ok]))


def _strip_tags(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t or "")).strip()


def _unbing(url):
    """Bing result links are redirects (bing.com/ck/a?...&u=a1<base64 of the real address>). Returns the real address."""
    import base64
    try:
        sp = urllib.parse.urlsplit(url)
        if sp.netloc.endswith("bing.com") and sp.path.startswith("/ck/"):
            u = urllib.parse.parse_qs(sp.query).get("u", [""])[0]
            if u.startswith("a1"):
                b = u[2:]
                return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore")
    except Exception:
        pass
    return url


def parse_search_results(html, engine):
    """[(url, title)] from the result page of DuckDuckGo (html version) or Bing."""
    out = []
    if engine == "duckduckgo":
        for m in re.finditer(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
            href = m.group(1).replace("&amp;", "&")
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
            url = urllib.parse.unquote(q["uddg"][0]) if "uddg" in q else href
            if url.startswith("//"):
                url = "https:" + url
            out.append((url, _strip_tags(m.group(2))))
    else:
        for m in re.finditer(r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>.*?<h2[^>]*>\s*<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
            out.append((_unbing(m.group(1).replace("&amp;", "&")), _strip_tags(m.group(2))))
    return out


SEARCH_BLOCKED = {}


def browser_search(query, headless=False):
    """FREE web search, no key: the real browser (Playwright) opens DuckDuckGo, and Bing if DuckDuckGo shows a check, like a person who types the code in a search box.
    If an engine asks a check (captcha, 'unusual traffic') it is left for the rest of the run: no attempt to pass it. Returns [(url, title)]."""
    from playwright.sync_api import sync_playwright
    if "ctx" not in _BROWSER:
        pw = sync_playwright().start()
        br = pw.chromium.launch(headless=headless)
        _BROWSER.update(pw=pw, br=br, ctx=br.new_context(locale="en-US"))
    engines = [("duckduckgo", "https://html.duckduckgo.com/html/?q="), ("bing", "https://www.bing.com/search?setlang=en&q=")]
    for name, base in engines:
        if SEARCH_BLOCKED.get(name):
            continue
        _wait(urllib.parse.urlsplit(base).netloc)
        time.sleep(2.5)                                          # a person does not search 100 times a minute
        page = _BROWSER["ctx"].new_page()
        try:
            page.goto(base + urllib.parse.quote_plus(query), wait_until="domcontentloaded", timeout=40000)
            page.wait_for_timeout(2500)
            html = ""
            for _try in range(4):                                  # "the page is navigating": wait and ask again
                try:
                    page.wait_for_load_state("load", timeout=15000)
                    html = page.content()
                    break
                except Exception:
                    page.wait_for_timeout(2000)
            if not html:
                raise RuntimeError("the page kept navigating")
        except Exception as e:
            print(f"  {name}: {str(e)[:70]}")
            continue
        finally:
            page.close()
        low = html[:6000].lower()
        if any(k in low for k in CHALLENGE + ("anomaly", "unusual traffic", "not a robot")):
            SEARCH_BLOCKED[name] = True
            print(f"  {name} asks a check: left alone for this run (no attempt to pass it)")
            continue
        res = parse_search_results(html, name)
        if res:
            return res
    return []


def _append_extra(new_rows, a):
    extra_path = Path("pictures_extra_urls.csv")
    if new_rows:
        write_header = not extra_path.exists()
        with open(extra_path, "a", newline="", encoding="utf-8-sig" if write_header else "utf-8") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["mpn", "url"])
            w.writerows(new_rows)
        cmd_plan(a)                                           # the plan takes the new pages
    print(f"discover: {len(new_rows)} pages added to pictures_extra_urls.csv")
    return len(new_rows)


def discover_free(a):
    """FREE page search (no API key, no cost): the browser searches the web by code, by code + Matrix and by the name + colour of the car, for every model without a clean front.
    The pages whose title or address has the code, or MATRIX + the name of the car, go to pictures_extra_urls.csv; find reads them (with the browser if the shop answers 403)."""
    only = _only_set(a) if a.only else models_without_clean_front()
    plan = {r["mpn"]: r for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))}
    try:
        colors = {m: (v.get("B10") or "") for m, v in read_prod(a.prod).items()}
    except Exception:
        colors = {}
    extra_path = Path("pictures_extra_urls.csv")
    known = {r["url"] for r in csv.DictReader(open(extra_path, encoding="utf-8-sig"))} if extra_path.exists() else set()
    for r in plan.values():
        known |= {u for u in r["pages"].split(" | ") if u}
    todo = sorted(m for m in only if m in plan)
    print(f"discover (free, browser search): {len(todo)} models")
    new_rows = []
    for mpn in todo:
        text = plan[mpn]["google_search"]
        name = re.sub(r"^\S+\s+MATRIX\s+", "", text)
        queries = [f'"{mpn}"', f'"{(mtx_spellings(mpn) or [mpn])[0]}"', f"{mpn_spellings(mpn)[0]} Matrix",
                   f"Matrix {name} {colors.get(mpn, '')}".strip(), f"Matrix {name} {'1:18' if mpn.startswith('MXL') else '1:43'} resin"]
        hits = []
        for q in queries:
            try:
                hits += browser_search(q, a.headless)
            except ImportError:
                sys.exit("Playwright is needed: pip install playwright ; python -m playwright install chromium")
            except Exception as e:
                print(f"  {mpn}: search failed: {str(e)[:80]}")
            if all(SEARCH_BLOCKED.get(x) for x in ("duckduckgo", "bing")):
                break
        urls = _filter_hits(mpn, hits, known, text)[: a.per_model]
        for u in urls:
            known.add(u)
            new_rows.append((mpn, u))
        print(f"  {mpn}: {len(urls)} new pages")
        if all(SEARCH_BLOCKED.get(x) for x in ("duckduckgo", "bing")):
            print("  both search engines ask a check: stopped. Try again later, or use --claude-search.")
            break
    browser_close()
    return _append_extra(new_rows, a)


def cmd_discover(a):
    """AUTOMATIC page search: for every model without a clean front picture, Claude (web search tool, same ANTHROPIC_API_KEY as classify) looks for shop / collector / auction
    pages of that exact MPN and appends them to pictures_extra_urls.csv; then pictures_plan.csv is rebuilt. Nobody has to find or paste an URL.
    Cost: about one web search request per model (a few cents for all). --only MPN,MPN to limit it."""
    if not a.claude_search:
        return discover_free(a)                               # no key, no cost (default)
    import anthropic
    client = anthropic.Anthropic()
    model = os.environ.get("DISCOVER_MODEL", "claude-haiku-5-5")
    only = _only_set(a) if a.only else models_without_clean_front()
    plan = {r["mpn"]: r for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))}
    try:
        colors = {m: (v.get("B10") or "") for m, v in read_prod(a.prod).items()}
    except Exception:
        colors = {}
    extra_path = Path("pictures_extra_urls.csv")
    known = set()
    if extra_path.exists():
        known |= {r["url"] for r in csv.DictReader(open(extra_path, encoding="utf-8-sig"))}
    for r in plan.values():
        known |= {u for u in r["pages"].split(" | ") if u}
    todo = sorted(m for m in only if m in plan)
    print(f"discover: {len(todo)} models to search on the web")
    added = collections.Counter()
    new_rows = []
    for mpn in todo:
        spell = ", ".join(f'"{s}"' for s in [mpn] + mpn_spellings(mpn)[:3])
        color = (colors.get(mpn) or "").strip()
        prompt = (f"Find web pages that show product photos of this exact diecast model: Matrix Scale Models article {mpn} ({plan[mpn]['google_search']}" + (f", colour: {color}" if color else "") + "). "
                  f"The article number can be written as {spell}, but MANY shops never write it, so ALSO search by the car: brand Matrix, the Ferrari model name, the year and the colour "
                  "(for example: Matrix 1:43 <Ferrari model name> <year> <colour>), in English and in the language of the shop (German, Italian, French, Japanese, Dutch). "
                  "Search diecast shops, hobbyDB, collector sites, forums and sold auction listings. Prefer pages with several large photos of exactly this model and colour. "
                  "Answer only with the list of page addresses, one per line.")
        hits = []
        for attempt in range(3):
            try:
                resp = client.messages.create(model=model, max_tokens=1500,
                                              tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": a.searches}],
                                              messages=[{"role": "user", "content": prompt}])
                hits = _extract_search_hits(resp)
                hits += [(u, "") for u in re.findall(r"https?://[^\s)\]>\"']+", " ".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text"))]
                break
            except anthropic.AuthenticationError:
                sys.exit("The API key is not accepted. Check ANTHROPIC_API_KEY in .env.")
            except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.APIStatusError) as e:
                print(f"  {mpn}: {type(e).__name__}, waiting"); time.sleep(10 * (attempt + 1))
        urls = _filter_hits(mpn, hits, known, plan[mpn]['google_search'])[: a.per_model]
        for u in urls:
            known.add(u)
            new_rows.append((mpn, u))
        added[mpn] = len(urls)
        print(f"  {mpn}: {len(urls)} new pages")
    if new_rows:
        write_header = not extra_path.exists()
        with open(extra_path, "a", newline="", encoding="utf-8-sig" if write_header else "utf-8") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["mpn", "url"])
            w.writerows(new_rows)
        cmd_plan(a)                                           # the plan takes the new pages
    print(f"discover: {len(new_rows)} pages added to pictures_extra_urls.csv")
    return len(new_rows)


SEARCH_IMG_FILE = "pictures_search_urls.csv"


def _api_get(url, headers=None, timeout=25, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(5 * (i + 1))
                continue
            raise
    return {}


def image_search(query, a=None, count=30):
    """Pictures from an IMAGE SEARCH (like looking in Google Images by hand): [(image_url, page_url, title, width, height)].
    The image address comes with the result, so the shop page does not have to be read (many shops answer 403 to the program but let the picture file go).
    Needs one key in .env: BRAVE_API_KEY (Brave Search API) or GOOGLE_API_KEY + GOOGLE_CX (Google Programmable Search, 'search the entire web' + image search on)."""
    out = []
    if os.environ.get("BRAVE_API_KEY"):
        d = _api_get("https://api.search.brave.com/res/v1/images/search?" + urllib.parse.urlencode({"q": query, "count": min(count, 50), "safesearch": "off"}),
                     {"Accept": "application/json", "X-Subscription-Token": os.environ["BRAVE_API_KEY"]})
        for r in d.get("results", []):
            p = r.get("properties") or {}
            img = p.get("url") or (r.get("thumbnail") or {}).get("src")
            if img:
                out.append((img, r.get("url", ""), r.get("title", ""), p.get("width") or 0, p.get("height") or 0))
    elif os.environ.get("GOOGLE_API_KEY") and os.environ.get("GOOGLE_CX"):
        for start in (1, 11, 21)[: max(1, count // 10)]:
            d = _api_get("https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(
                {"key": os.environ["GOOGLE_API_KEY"], "cx": os.environ["GOOGLE_CX"], "q": query, "searchType": "image", "num": 10, "start": start}))
            for r in d.get("items", []):
                im = r.get("image") or {}
                out.append((r.get("link", ""), im.get("contextLink", ""), r.get("title", ""), im.get("width") or 0, im.get("height") or 0))
    else:
        raise RuntimeError("no search key")
    return out


def _relevant_image(mpn, search_text, title, page, img):
    """The result is for THIS model: the code (any spelling) is in the title, the page address or the picture address; or it is a MATRIX result with the name of the car."""
    blob = f"{title} {page} {img}"
    if any(k in _norm_mpn(blob) for k in [_norm_mpn(x) for x in [mpn] + mpn_spellings(mpn)]):
        return True
    toks = _name_tokens(search_text, mpn)
    low = blob.lower()
    return bool(toks) and "matrix" in low and sum(1 for w in toks if w in low) >= min(3, len(toks))


def cmd_images(a):
    """IMAGE SEARCH for the models without a clean front picture (or --only): 3 searches per model (the code, the code with spaces + Matrix, the name + colour of the car).
    It writes pictures_search_urls.csv; find downloads those pictures as candidates (classify then checks them)."""
    if not (os.environ.get("BRAVE_API_KEY") or (os.environ.get("GOOGLE_API_KEY") and os.environ.get("GOOGLE_CX"))):
        print("images: skipped (optional; it needs a paid search key: BRAVE_API_KEY or GOOGLE_API_KEY + GOOGLE_CX). The free browser search of discover is used.")
        return 0
    only = _only_set(a) if a.only else models_without_clean_front()
    plan = {r["mpn"]: r for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))}
    try:
        colors = {m: (v.get("B10") or "") for m, v in read_prod(a.prod).items()}
    except Exception:
        colors = {}
    old = list(csv.DictReader(open(SEARCH_IMG_FILE, encoding="utf-8-sig"))) if Path(SEARCH_IMG_FILE).exists() else []
    keep = [r for r in old if r["mpn"] not in only]
    rows = []
    for mpn in sorted(m for m in only if m in plan):
        text = plan[mpn]["google_search"]
        name = re.sub(r"^\S+\s+MATRIX\s+", "", text)
        queries = [f'"{mpn}"', f"{mpn_spellings(mpn)[0]} Matrix", f"{name} {colors.get(mpn, '')}".strip()]
        seen, got = set(), []
        for q in queries:
            try:
                for img, page, title, w, h in image_search(q, a):
                    if img in seen or not img.startswith("http"):
                        continue
                    seen.add(img)
                    if (w and h and min(int(w), int(h)) < 300) or not _relevant_image(mpn, text, title, page, img):
                        continue
                    got.append((mpn, img, page or "image-search", title[:120], w, h))
            except Exception as e:
                print(f"  {mpn}: search '{q[:40]}' failed: {str(e)[:80]}")
            time.sleep(1.1)
        rows += got[:30]
        print(f"  {mpn}: {len(got[:30])} pictures from the image search")
    with open(SEARCH_IMG_FILE, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["mpn", "url", "page", "title", "width", "height"], restval="")
        w.writeheader()
        w.writerows(keep + [dict(zip(["mpn", "url", "page", "title", "width", "height"], r)) for r in rows])
    print(f"images: {len(rows)} pictures in {SEARCH_IMG_FILE}. Now: python pictures_pilot.py find --only nofront --browser")
    return len(rows)


def models_without_candidates():
    """Models of pictures_plan.csv with NO picture file at all in pictures_candidates.csv."""
    plan = [r["mpn"] for r in csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))]
    have = set()
    if Path("pictures_candidates.csv").exists():
        have = {r["mpn"] for r in csv.DictReader(open("pictures_candidates.csv", encoding="utf-8-sig")) if r.get("file") and Path(r["file"]).is_file()}
    return [m for m in plan if m not in have]


def cmd_search(a):
    """SEARCH ONLY: finds pictures for the models that have none (no classify, no clean, no pick, no upload: no cost for those). Each round: eBay, then Claude finds pages
    (by code, by name, colour, year), then find downloads the pictures (browser for the shops that answer 403/429). Rounds repeat while a round finds something new.
    At the end: the list of models that still have no picture at all."""
    import copy
    prev = None
    for rnd in range(1, a.rounds + 1):
        todo = models_without_candidates()
        print(f"\n===== SEARCH ROUND {rnd}: {len(todo)} models without any picture =====")
        if not todo or (prev is not None and len(todo) >= prev):
            print("All have a picture." if not todo else "This round found nothing new: stopping.")
            break
        prev = len(todo)
        b = copy.copy(a)
        b.only, b.browser, b.nofront, b.min = ",".join(todo), True, False, 1
        if os.environ.get("EBAY_APP_ID") and os.environ.get("EBAY_CERT_ID"):
            cmd_ebay(b)
        cmd_images(b)
        cmd_discover(b)
        cmd_find(b)
    left = models_without_candidates()
    total = len(list(csv.DictReader(open("pictures_plan.csv", encoding="utf-8-sig"))))
    print(f"\nSEARCH DONE: {total - len(left)} of {total} models have at least one picture.")
    if left:
        print(f"  Still NO picture ({len(left)}): " + ", ".join(left))
        print("  Next: python pictures_pilot.py search again later (new pages appear), or python pictures_pilot.py auto (placeholder of the sister model for these).")
    else:
        print("  Next: python pictures_pilot.py auto   (classify, clean, pick and upload when all are ok)")


def cmd_auto(a):
    """EVERYTHING AUTOMATIC, no hand work: repeat  ebay -> discover -> find (with browser) -> classify -> clean -> pick  for the models that still have no clean front picture,
    until all have one, or a round brings nothing new (--rounds, default 3). Shops that block even the real browser are skipped, not forced: another page is searched instead."""
    import copy
    prev = None
    print("\n===== OFFICIAL SITE of Matrix: reading all its list pages =====")
    try:
        c = copy.copy(a)
        c.args, c.browser = [], True
        cmd_official(c)
    except Exception as e:
        print("official site not read:", str(e)[:100])
    for rnd in range(1, a.rounds + 1):
        todo = models_without_clean_front()
        print(f"\n===== ROUND {rnd}: {len(todo)} models without a clean front picture =====")
        if not todo or todo == prev:
            print("Nothing more to do." if not todo else "Same models as the last round: stopping (no new source found).")
            break
        prev = set(todo)
        b = copy.copy(a)
        b.nofront, b.only, b.browser = True, "nofront", True
        if os.environ.get("EBAY_APP_ID") and os.environ.get("EBAY_CERT_ID"):
            cmd_ebay(b)
        else:
            print("(no EBAY_APP_ID / EBAY_CERT_ID: eBay step skipped)")
        cmd_images(b)
        cmd_discover(b)
        cmd_find(b)
        cmd_classify(b)
        cmd_clean(b)
        b.auto_approve = True
        cmd_pick(b)
    left = sorted(models_without_clean_front())
    print(f"\nDONE. Still without a clean front picture: {len(left)}" + (": " + ", ".join(left) if left else ""))
    if left:
        print("These have no page with a usable photo anywhere that the program can reach (see pictures_pick.csv: NONE / CHECK).")
    cmd_review(a)
    if not a.no_upload:
        need = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "IMAGEKIT_URL_ENDPOINT")
        if all(os.environ.get(k) for k in need):
            print("\n===== UPLOAD (automatic, only when ALL models have a picture) =====")
            cmd_upload(a)
        else:
            print("\nUpload skipped: missing in .env: " + ", ".join(k for k in need if not os.environ.get(k)))


def main():
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "find", "classify", "clean", "pick", "upload", "cut", "html", "official", "ebay", "review", "discover", "images", "search", "auto", "selftest"])
    ap.add_argument("args", nargs="*", help="for cut: <MPN> [front|back|right|left]; for html: <MPN> <saved_page.html>")
    ap.add_argument("--url", help="for html: the address of the page that you saved")
    ap.add_argument("--only", help="for find: 'missing', a list MPN,MPN or a CSV with a column mpn (the other models keep their candidates)")
    ap.add_argument("--min", type=int, default=2, help="for ebay and find --only missing: models with fewer candidates than this (default 2)")
    ap.add_argument("--markets", default="US,GB,DE,IT,FR,ES,CA,AU,NL,AT,BE,IE,PL,CH", help="for ebay: the eBay sites to search")
    ap.add_argument("--browser", action="store_true", help="for find: pages that answer 403/429 to the program, or that have no pictures (JavaScript), are opened in a real browser (Playwright)")
    ap.add_argument("--headless", action="store_true", help="for find --browser: without a visible window (more shops refuse it)")
    ap.add_argument("--verbose", action="store_true", help="for find: say why pictures are not kept")
    ap.add_argument("--again", action="store_true", help="for classify/clean: repeat already processed pictures")
    ap.add_argument("--nofront", action="store_true", help="for ebay: all the models that still have no CLEAN front picture (not only the ones with few candidates)")
    ap.add_argument("--rematch", action="store_true", help="for classify: ask again ONLY the pictures marked 'not this model' or 'trash' (the colour is no longer a reason; a display base or a dark background is not trash)")
    ap.add_argument("--listings", type=int, default=6, help="for ebay: listings of the model to keep (default 6)")
    ap.add_argument("--file", help="for cut: a saved picture instead of the clipboard")
    ap.add_argument("--auto-approve", dest="auto_approve", action="store_true", help="for pick: NO hand check; the answers of classify decide and the weak pictures are accepted by quality (see pictures_report.csv)")
    ap.add_argument("--force-upload", dest="force_upload", action="store_true", help="for upload / auto: upload even if some models still have no picture (normally nothing is uploaded until ALL have one)")
    ap.add_argument("--no-upload", dest="no_upload", action="store_true", help="for auto: do not upload at the end (only pick and the report)")
    ap.add_argument("--no-placeholder", dest="no_placeholder", action="store_true", help="for pick: do not propose the picture of a sister model (same car, other colour) for a model with no picture")
    ap.add_argument("--claude-search", dest="claude_search", action="store_true", help="for discover: search the web with Claude (web search tool of the API: it has a cost per search) instead of the free browser search")
    ap.add_argument("--rounds", type=int, default=3, help="for auto: how many times to repeat the whole cycle (default 3)")
    ap.add_argument("--searches", type=int, default=5, help="for discover: web searches per model (default 5)")
    ap.add_argument("--per-model", dest="per_model", type=int, default=8, help="for discover: new pages kept per model (default 8)")
    ap.add_argument("--prod", default="prod_db.xlsx")
    ap.add_argument("--pilot", default=None, help="for plan: a CSV with a column mpn = ONLY these models (default: the models already in the plan/pick files)")
    ap.add_argument("--stores", default="STORES.csv")
    ap.add_argument("--folder", default="pictures_candidates")
    ap.add_argument("--with-color", action="store_true")
    ap.add_argument("--insecure", action="store_true", help="accept shops with an expired or self-signed certificate (only for reading public pages)")
    a = ap.parse_args()
    global INSECURE
    INSECURE = a.insecure
    {"plan": cmd_plan, "find": cmd_find, "classify": cmd_classify, "clean": cmd_clean, "pick": cmd_pick, "upload": cmd_upload, "cut": cmd_cut, "html": cmd_html, "official": cmd_official, "ebay": cmd_ebay, "review": cmd_review, "discover": cmd_discover, "images": cmd_images, "search": cmd_search, "auto": cmd_auto}.get(a.cmd, lambda x: selftest())(a)


if __name__ == "__main__":
    main()