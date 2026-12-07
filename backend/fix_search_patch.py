"""
fix_search_patch.py - patch #2 ng pictures_pilot.py (isang beses lang, sa backend folder; may backup pictures_pilot.py.bak2)

  python fix_search_patch.py

1 MTX na spelling: ang grandprixmodels at iba pang shop ay nagsusulat ng MTX50604-091, hindi MX50604-091.
2 Pangalan ng kotse kapag walang MPN: tinatanggap ang pahina ng MATRIX na may pangalan ng kotse sa title/URL,
  PERO hindi kung may ibang MPN na nakasulat doon (ibang kulay iyon). Mas maraming paraan ng paghahanap (MTX, pangalan + kulay, pangalan + 1:43).
3 Bing redirect (bing.com/ck/a...) ay dine-decode na sa totoong URL; hindi na kinukuha ang pahina ng search engine mismo.
4 Bing "page is navigating": inuulit hanggang 4 beses.
5 Larawang 403 / RemoteDisconnected sa program: ang browser (Playwright) mismo ang humihingi ng parehong file (kung 403/429 din, laktaw).
6 Nililinis ang mga maling candidates na galing sa Bing (MX50604-071 ay may 7 na basura).
"""
import csv, sys
from pathlib import Path

F = Path("pictures_pilot.py")
if not F.exists():
    sys.exit("Patakbuhin ito sa folder kung nasaan ang pictures_pilot.py")
src = F.read_text(encoding="utf-8")
if "def mtx_spellings(" in src:
    sys.exit("Na-patch na ito dati.")

MTX = '''def mtx_spellings(mpn):
    """Shops like grandprixmodels write MTX40604-044 for the article MX40604-044."""
    m = re.match(r"MX([RL]?)(\\d{4,5})-(\\d{3})$", mpn)
    if not m:
        return []
    r, b, c = m.groups()
    return [f"MTX{r}{b}-{c}", f"MTX{r}{b}{c}", f"MTX{r} {b}-{c}"]


def ebay_items_for(mpn, items):'''

UNBING = '''def _unbing(url):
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


def parse_search_results(html, engine):'''

BROWSER_IMAGE = '''def browser_image(url, referer=None):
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


def browser_close():'''

EDITS = [
 ("def ebay_items_for(mpn, items):", MTX),
 ("    keys = [_norm_mpn(x) for x in [mpn] + mpn_spellings(mpn)]",
  "    keys = [_norm_mpn(x) for x in [mpn] + mpn_spellings(mpn) + mtx_spellings(mpn)]"),
 ('elif toks and "matrix" in blob and sum(1 for w in toks if w in blob) >= need:',
  'elif toks and "matrix" in blob and sum(1 for w in toks if w in blob) >= need and not re.search(r"MT?X[RL]?\\d{4,5}-?\\d{3}", u + " " + t, re.I):'),
 ('BAD_HOSTS = ("pinterest.",', 'BAD_HOSTS = ("bing.com", "duckduckgo.com", "microsoft.com", "pinterest.",'),
 ("def parse_search_results(html, engine):", UNBING),
 ('out.append((m.group(1).replace("&amp;", "&"), _strip_tags(m.group(2))))',
  'out.append((_unbing(m.group(1).replace("&amp;", "&")), _strip_tags(m.group(2))))'),
 ('''            page.wait_for_timeout(1500)
            html = page.content()
        except Exception as e:
            print(f"  {name}: {str(e)[:70]}")''',
  '''            page.wait_for_timeout(2500)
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
            print(f"  {name}: {str(e)[:70]}")'''),
 ('''queries = [f'"{mpn}"', f"{mpn_spellings(mpn)[0]} Matrix", f"Matrix {name} {colors.get(mpn, '')}".strip()]''',
  '''queries = [f'"{mpn}"', f'"{(mtx_spellings(mpn) or [mpn])[0]}"', f"{mpn_spellings(mpn)[0]} Matrix",
                   f"Matrix {name} {colors.get(mpn, '')}".strip(), f"Matrix {name} {'1:18' if mpn.startswith('MXL') else '1:43'} resin"]'''),
 ("def browser_close():", BROWSER_IMAGE),
 ('''                    except urllib.error.HTTPError as e:
                        alt = root_alt(page, u) if e.code == 404 else None
                        if not alt:
                            raise
                        raw, u = fetch(alt, referer=ref), alt''',
  '''                    except urllib.error.HTTPError as e:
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
                        raw = browser_image(u, ref)'''),
]
for old, new in EDITS:
    if src.count(old) != 1:
        sys.exit(f"Hindi nahanap nang eksakto (nahanap {src.count(old)}x): {old[:80]!r}\nIpadala ito sa akin; walang binago.")
    src = src.replace(old, new)
Path("pictures_pilot.py.bak2").write_text(F.read_text(encoding="utf-8"), encoding="utf-8")
F.write_text(src, encoding="utf-8")
print("OK: pictures_pilot.py patched (backup: pictures_pilot.py.bak2)")

# 6 junk from Bing
for fn, col in (("pictures_extra_urls.csv", "url"), ("pictures_candidates.csv", "page")):
    p = Path(fn)
    if not p.exists():
        continue
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    keep = [r for r in rows if "bing.com" not in (r.get(col) or "")]
    if len(keep) != len(rows) and rows:
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), restval="")
            w.writeheader()
            w.writerows(keep)
        print(f"{fn}: {len(rows) - len(keep)} rows from bing.com removed")
print("Next:  python pictures_pilot.py plan   then   python pictures_pilot.py search")