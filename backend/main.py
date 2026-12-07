import logging
import os
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pymongo import MongoClient
from pymongo.errors import PyMongoError

import card_web_queries as q
import pictures
import s1_query
import seo
import threading
import uuid
import re
import time
import json as _json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pydantic import BaseModel

log = logging.getLogger("card_web")

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")  # the Atlas connection string (read-only user)
DB_NAME = os.getenv("DB_NAME", "prod_db")                         # database that holds products + sell_db
CLICKS_DB = os.getenv("CLICKS_DB", "card_web")                    # where "Get it" clicks are written (never prod_db)
TURNSTILE_SECRET = os.getenv("TURNSTILE_SECRET", "")               # Cloudflare Turnstile (contact form); empty = only the hidden trap field
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")                  # public address, e.g. https://modid.example.com (canonical links, sitemap)

client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=8000)
db = client[DB_NAME]


@asynccontextmanager
async def lifespan(_):
    try:
        client.admin.command("ping")
        log.warning("MongoDB connected: database %s, %s products", DB_NAME, db[q.PRODUCTS].estimated_document_count())
    except PyMongoError as e:
        log.error("MongoDB NOT reachable: %s", type(e).__name__)
    yield


app = FastAPI(title="CARD_web API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    r = await call_next(request)
    if request.url.path.startswith("/assets/"):  # file names carry a content hash, so they never change
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif "cache-control" not in r.headers and not request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-cache"
    return r


def site_url(request: Request) -> str:
    return SITE_URL or str(request.base_url).rstrip("/")


TOPICS = {"General question", "Report an error in a model", "Seller or link problem", "Suggestion", "Other"}
_hits: dict[str, list[float]] = {}  # visitor address -> times of its latest messages (5 per hour)


class ContactIn(BaseModel):
    topic: str = ""
    name: str = ""
    email: str = ""
    message: str = ""
    consent: bool = False
    token: str = ""
    website: str = ""  # hidden trap field: only bots fill it


def _turnstile_ok(token: str, ip: str) -> bool:
    data = urllib.parse.urlencode({"secret": TURNSTILE_SECRET, "response": token, "remoteip": ip}).encode()
    try:
        with urllib.request.urlopen("https://challenges.cloudflare.com/turnstile/v0/siteverify", data, timeout=6) as r:
            return _json.load(r).get("success") is True
    except Exception:
        return False


@app.post("/api/contact")
def contact(body: ContactIn, request: Request):
    """Contact form: saved in CLICKS_DB.contacts (nothing is sent by e-mail)."""
    if body.website.strip():
        return {"ok": True}  # a bot: pretend it worked
    ip = request.client.host if request.client else "?"
    now = time.time()
    recent = [t for t in _hits.get(ip, []) if now - t < 3600]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many messages, try again later")
    name, email, message = body.name.strip(), body.email.strip(), body.message.strip()
    if body.topic not in TOPICS or not 1 <= len(name) <= 80 or not re.fullmatch(r"\S+@\S+\.\S+", email) or len(email) > 120 \
            or not 10 <= len(message) <= 3000 or not body.consent:
        raise HTTPException(422, "Please complete the form")
    if TURNSTILE_SECRET and not _turnstile_ok(body.token, ip):
        raise HTTPException(400, "Verification failed")
    try:
        client[CLICKS_DB]["contacts"].insert_one({"topic": body.topic, "name": name, "email": email, "message": message,
                                                  "at": datetime.now(timezone.utc)})
    except PyMongoError:
        log.error("contact message could not be saved")
        raise HTTPException(503, "Try again later")
    _hits[ip] = recent + [now]
    return {"ok": True}


@app.get("/api/products/by-mpn/{mpn}")
def product_by_mpn(mpn: str):
    """The id of the model with this MPN (for the box 'enter a model')."""
    doc = q._p(db).find_one({q.F["mpn"]: mpn.strip()})
    if not doc:
        raise HTTPException(404, "Not found")
    return {"id": doc[q.F["pid"]], "mpn": doc[q.F["mpn"]]}


@app.get("/api/s1")
def s1_list():
    """The models that have a saved S1 QUERY run (for the box 'enter a model')."""
    if os.getenv("S1_PUBLIC") != "1":
        raise HTTPException(404, "Not found")
    out = []
    for f in sorted(s1_query.S1_DIR.glob("*.json")):
        if f.name.endswith(".history.json"):
            continue
        run = _json.loads(f.read_text(encoding="utf-8"))
        pid = run.get("pid")
        if not pid:  # a run saved before the pid was kept: find the model by its MPN
            try:
                doc = q._p(db).find_one({q.F["mpn"]: run["mpn"]})
                pid = doc[q.F["pid"]] if doc else None
            except PyMongoError:
                pid = None
        m = run["model"]
        if pid:
            out.append({"mpn": run["mpn"], "pid": pid, "generated_at": run["generated_at"], "example": run["example"],
                        "label": " ".join(v for v in (m["mark"], m["model"], m["version"], m["body_style"], m["year"], m["color"]) if v)})
    return out


_jobs: dict = {}
_job_lock = threading.Lock()


class S1RunIn(BaseModel):
    mpn: str
    exact: bool = False


def _s1_ready():
    """The preliminary website tools: only when turned on (S1_PUBLIC=1) and with the eBay keys on the server."""
    if os.getenv("S1_PUBLIC") != "1":
        raise HTTPException(404, "Not found")
    if not (os.getenv("EBAY_APP_ID") and os.getenv("EBAY_CERT_ID")):
        raise HTTPException(503, "The eBay keys are not set on the server")


def _model_by_mpn(mpn: str):
    doc = q._p(db).find_one({q.F["mpn"]: mpn.strip()})
    if not doc:
        raise HTTPException(404, "Model not found")
    return q.product(db, doc[q.F["pid"]])


@app.post("/api/s1/run")
def s1_run_start(body: S1RunIn):
    """Runs the S1 search of a model in the background (one at a time) and saves it; read the progress with /api/s1/job/<id>."""
    _s1_ready()
    model = _model_by_mpn(body.mpn)
    with _job_lock:
        if any(j["status"] == "running" for j in _jobs.values()):
            raise HTTPException(409, "A search is running. Wait for it to finish.")
        jid = uuid.uuid4().hex[:8]
        job = {"status": "running", "mpn": model["mpn"], "log": []}
        _jobs[jid] = job

    def work():
        try:
            run = s1_query.search_model(model, s1_query.ebay_token(), exact=body.exact, log=job["log"].append)
            s1_query.save(run, model["id"], add=True)
            job["log"].append(f'saved. {run["stats"]}')
            job["status"] = "done"
        except BaseException as e:  # the eBay helpers stop with SystemExit and a clear message
            job["log"].append(f"error: {e}")
            job["status"] = "error"

    threading.Thread(target=work, daemon=True).start()
    return {"job": jid}


@app.get("/api/s1/job/{jid}")
def s1_job(jid: str):
    _s1_ready()
    if jid not in _jobs:
        raise HTTPException(404, "Not found")
    return _jobs[jid]


@app.get("/api/s1/check")
def s1_check(mpn: str, item: str):
    """Why is an eBay listing in our results or not (the tool for Sir): reads it by its item number and applies the rules."""
    _s1_ready()
    if not re.fullmatch(r"\d{9,15}", item.strip()):
        raise HTTPException(422, "The item number has 9 to 15 digits")
    model = _model_by_mpn(mpn)
    try:
        return s1_query.check_listing(model, item.strip(), s1_query.ebay_token())
    except SystemExit as e:
        raise HTTPException(502, str(e))


@app.get("/api/s1/{product_id}")
def s1_run(product_id: str):
    """The saved S1 QUERY run of a model (made by s1_query.py)."""
    if os.getenv("S1_PUBLIC") != "1":  # internal page: off on the public site unless turned on
        raise HTTPException(404, "Not found")
    p = q.product(db, product_id)
    f = s1_query.S1_DIR / f'{p["mpn"]}.json' if p else None
    if not f or not f.is_file():
        raise HTTPException(404, "No run for this model")
    return JSONResponse(_json.loads(f.read_text(encoding="utf-8")))


@app.get("/pics/{name}", include_in_schema=False)
def pic(name: str, w: int = 0):
    """A model picture (named by MPN, e.g. MX40604-012_1.jpg); ?w=240 gives a small WebP copy."""
    src = pictures.path(name)
    if src is None:
        raise HTTPException(404, "Not found")
    out = pictures.resized(src, w) if w in pictures.WIDTHS else src
    return FileResponse(out, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/robots.txt", include_in_schema=False)
def robots(request: Request):
    return PlainTextResponse(seo.robots(site_url(request)))


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request):
    return Response(seo.sitemap(db, site_url(request)), media_type="application/xml")


@app.exception_handler(PyMongoError)
async def mongo_down(_: Request, __: PyMongoError):
    return JSONResponse({"detail": "Database unavailable"}, status_code=503)


@app.get("/api/health")
def health():
    return {"ok": True, "database": DB_NAME, "products": db[q.PRODUCTS].estimated_document_count(),
            "sell_db": db[q.SELL].estimated_document_count()}


@app.get("/api/scales")
def scales():
    return q.scales_brands(db)


@app.get("/api/marks")
def marks(scale: str, brand: str):
    return q.marks(db, scale, brand)


@app.get("/api/series")
def series(scale: str, brand: str, mark: str):
    return q.series(db, scale, brand, mark)


@app.get("/api/subseries")
def subseries(scale: str, brand: str, mark: str, series: str):
    return q.subseries(db, scale, brand, mark, series)


@app.get("/api/models")
def models(scale: str, brand: str, mark: str, series: str, subseries: Optional[str] = None):
    return q.models(db, scale, brand, mark, series, subseries)


@app.get("/api/products/{product_id}")
def product(product_id: str):
    p = q.product(db, product_id)
    if not p:
        raise HTTPException(404, "Not found")
    return p


@app.get("/api/products/{product_id}/sellers")
def sellers(product_id: str):
    return q.sellers(db, product_id)


@app.get("/api/go/{listing_id}")
def go(listing_id: str):
    """"Get it": remember which seller was selected (SC7), then send the prospector straight to the seller."""
    l = q.listing(db, listing_id)
    url = (l or {}).get("SC1") or ""
    if not url.startswith(("http://", "https://")):
        raise HTTPException(404, "Not found")
    try:
        client[CLICKS_DB]["clicks"].insert_one(q.click_doc(l))
    except Exception as e:  # a failed click log must never stop the redirect
        log.warning("click not recorded: %s", type(e).__name__)
    return RedirectResponse(url, status_code=302)


# ── One service serves the website too (the built React app in ../dist), so the site and /api share one URL ──
DIST = Path(__file__).resolve().parent.parent / "dist"
if (DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str, request: Request):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:  # favicon.svg, icons.svg ...
            return FileResponse(f)
        index = (DIST / "index.html").read_text(encoding="utf-8")
        segs = [x for x in path.split("/") if x]
        here = seo.u(*segs) if segs else "/"  # encoded exactly like the sitemap and the links in the app
        try:
            pg = seo.page(db, segs)
        except PyMongoError:  # database down: still open the app, just without page-specific SEO
            log.error("SEO lookup failed: database unreachable")
            return HTMLResponse(index)
        if pg is None:  # unknown card: a real 404 (not a "soft 404") that search engines will not index
            return HTMLResponse(index.replace("<!--SEO_HEAD-->", '<meta name="robots" content="noindex" />'), status_code=404)
        return HTMLResponse(seo.render(index, pg, site_url(request), here))  # every card URL opens the React app
