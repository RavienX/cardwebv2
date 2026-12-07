"""Model pictures, named by MPN as Sir asked: MX40604-012_1.jpg, MX40604-012_2.jpg ... in IMAGES_DIR.
The API gives each model its list of pictures (/pics/<file>); /pics/<file>?w=240 returns a small WebP copy (kept in a cache).
If PROD_db later gets a picture column, set PROD_PICTURE_FIELD: its file names (separated by ; or ,) come first."""
import os
import re
import tempfile
from pathlib import Path

IMAGES = Path(os.getenv("IMAGES_DIR", Path(__file__).resolve().parent.parent / "images"))
PICTURE_FIELD = os.getenv("PROD_PICTURE_FIELD", "")
WIDTHS = {160, 240, 320, 640, 1200}
_FILE = re.compile(r"(.+)_(\d+)\.(jpe?g|png|webp)", re.I)
_cache = {"stamp": None, "by_mpn": {}, "names": set()}


def _index():
    """MPN -> picture file names (by number), rebuilt when the folder changes."""
    try:
        stamp = IMAGES.stat().st_mtime
    except OSError:
        return _cache["by_mpn"]
    if stamp != _cache["stamp"]:
        found = {}
        for f in IMAGES.iterdir():
            if (m := _FILE.fullmatch(f.name)):
                found.setdefault(m.group(1).upper(), []).append((int(m.group(2)), f.name))
        _cache.update(stamp=stamp, by_mpn={k: [n for _, n in sorted(v)] for k, v in found.items()},
                      names={f.name for f in IMAGES.iterdir() if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}})
    return _cache["by_mpn"]


def for_mpn(mpn, db_value=None, urls=()):
    """The pictures of a model: first the full links of PROD_db (B17.a front, B17.b back, B17.c right, B17.d left: ImageKit), then the local files."""
    out = [u.strip() for u in urls if isinstance(u, str) and u.strip().lower().startswith(("http://", "https://"))]
    names = [n.strip() for n in re.split(r"[;,]", str(db_value or "")) if n.strip()]
    names += [n for n in _index().get(str(mpn or "").upper(), []) if n not in names]
    return out + [f"/pics/{n}" for n in names]


def path(name):
    _index()
    return IMAGES / name if name in _cache["names"] else None


def resized(src, w):
    """A small WebP copy of a picture (cached); the original if it cannot be resized."""
    out_dir = Path(tempfile.gettempdir()) / "modid-pics"
    out = out_dir / f"{w}_{src.name}.webp"
    try:
        if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
            from PIL import Image
            out_dir.mkdir(exist_ok=True)
            with Image.open(src) as im:
                im = im.convert("RGB")
                if im.width > w:
                    im = im.resize((w, round(im.height * w / im.width)))
                im.save(out, "WEBP", quality=80)
        return out
    except Exception:
        return src
