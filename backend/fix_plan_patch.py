"""
fix_plan_patch.py  -  patch ng pictures_pilot.py (isang beses lang patakbuhin, sa backend folder)

  python fix_plan_patch.py

Ginagawa nito (may backup: pictures_pilot.py.bak):
 1 Ang plan ay HINDI na babalik sa PILOT_20_MODELS.csv. Ang listahan ng modelo ay kinukuha mula sa
   pictures_pick.csv / pictures_plan.csv / pictures_report.csv / pictures_candidates.csv (union), kaya bumabalik ang 78.
   Kung gusto mo talagang file ng listahan: plan --pilot <file.csv>
 2 Ang official_pages.txt ay URL lang (http...) ang tinatanggap, sa pagsulat at pagbasa. Nalilinis ang maling linya.
"""
import sys
from pathlib import Path

F = Path("pictures_pilot.py")
if not F.exists():
    sys.exit("Patakbuhin ito sa folder kung nasaan ang pictures_pilot.py")
src = F.read_text(encoding="utf-8")

PLAN_MODELS = '''def plan_models(a):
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


def cmd_plan(a):'''

EDITS = [
    ("def cmd_plan(a):", PLAN_MODELS),
    ('    pilot = [r["mpn"] for r in csv.DictReader(open(a.pilot, encoding="utf-8-sig"))]\n    stores = {}',
     '    pilot = plan_models(a)\n    stores = {}'),
    ('ap.add_argument("--pilot", default="PILOT_20_MODELS.csv")',
     'ap.add_argument("--pilot", default=None, help="for plan: a CSV with a column mpn = ONLY these models (default: the models already in the plan/pick files)")'),
    ('known = Path("official_pages.txt").read_text(encoding="utf-8").splitlines() if Path("official_pages.txt").exists() else []',
     'known = [l.strip() for l in (Path("official_pages.txt").read_text(encoding="utf-8").splitlines() if Path("official_pages.txt").exists() else []) if l.strip().startswith("http")]'),
    ('if items and url not in known:', 'if items and url not in known and url.startswith("http"):'),
    ('if not url or url.startswith("#"):', 'if not url or not url.startswith("http"):'),
]
if "def plan_models(a):" in src:
    sys.exit("Na-patch na ito dati.")
for old, new in EDITS:
    if src.count(old) != 1:
        sys.exit(f"Hindi nahanap nang eksakto (nahanap {src.count(old)}x): {old[:70]!r}\nIpadala ito sa akin.")
    src = src.replace(old, new)
Path("pictures_pilot.py.bak").write_text(F.read_text(encoding="utf-8"), encoding="utf-8")
F.write_text(src, encoding="utf-8")
# the bad line in official_pages.txt
p = Path("official_pages.txt")
if p.exists():
    good = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip().startswith("http")]
    p.write_text("\n".join(good) + ("\n" if good else ""), encoding="utf-8")
    print("official_pages.txt cleaned:", len(good), "page(s)")
print("OK: pictures_pilot.py patched (backup: pictures_pilot.py.bak)")
print("Next:  python pictures_pilot.py plan      (should say 78 models)")