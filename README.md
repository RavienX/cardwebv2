# ModID

React (Vite) + FastAPI + MongoDB Atlas. One shared card design (`src/components/Card.jsx`), the cards on top of it:

| Card | Route | Component | API |
|---|---|---|---|
| Scale + Brand | `/` | `ScaleBrandSelector` | `GET /api/scales` |
| Marks | `/browse/:scale/:brand` | `MarkList` | `GET /api/marks` |
| Series | `/browse/:scale/:brand/:mark` | `SeriesList` | `GET /api/series` |
| Subseries (only when the data has it and the series has more than 20 models) | `/browse/:scale/:brand/:mark/:series` | `SubseriesList` | `GET /api/subseries` |
| Models (cards or list) | `/models/:scale/:brand/:mark/:series[/:subseries]` | `ModelGrid` / `ModelCard` | `GET /api/models` |
| Model fact sheet | `/product/:id` | `ProductDetail` | `GET /api/products/:id` |
| **SC3 · Sellers** (main card, from SELL_db) | `/product/:id/sellers` | `SellersCard` / `SellersTable` | `GET /api/products/:id/sellers` |

"Get it" (SC3) opens the SC7 card (Seller selected: the same model data with only that seller). The "Get it" on SC7 opens `GET /api/go/:listingId`: the API records the selected seller and redirects straight to the
seller's page. Every card has a path heading and a `BACK to ...` link.

## Three ways to run it

### 1. Demo, no backend (GitHub Pages)
The API answers for one mark (Ferrari) are saved in `src/data/static.json`; the site reads them instead of calling an API.
```powershell
npm install
npm run dev:demo          # try it locally -> http://localhost:5173
npm run build:pages       # what GitHub Actions builds (.github/workflows/pages.yml)
```
Links look like `#/browse/...` (HashRouter), so reloading any card works on GitHub Pages. "Get it" goes straight to the seller.
Refresh the data from Atlas: `pip install mongomock`, set `MONGO_URL` (read-only user), `python backend/export_static.py Ferrari`,
then commit `src/data/static.json`.

### 2. Live, with the API and MongoDB Atlas
```powershell
cd backend
pip install -r requirements.txt
$env:MONGO_URL = "<read-only Atlas connection string>"
python -m uvicorn main:app --reload     # check: http://localhost:8000/api/health

# second terminal, in the project folder
npm install
npm run dev                              # http://localhost:5173 (vite proxies /api to :8000)
```
Optional env: `DB_NAME` (default `prod_db`), `CLICKS_DB` (default `card_web`, where "Get it" clicks are saved; needs a user with write on it),
`SUBSERIES_MIN_MODELS` (default 20). Run `backend/create_indexes.py` once with an admin user to keep lookups fast.

### 3. One service for website + API (Docker, e.g. Render)
`Dockerfile` builds the website and FastAPI serves it together with `/api`. Set `MONGO_URL` and `SITE_URL` in the host's dashboard, never in a file (`render.yaml` is a ready blueprint for Render).

Home page = C6 (1:43 Matrix / Ferrari); other scales, brands and marks come later. The Shipping column shows the coverage, never the cost: set `SELL_COVERAGE_FIELD` to the SELL_db field that holds it (the cost stays in the API as `shipping_cost`).

### Page frame (Specific workbook, W3 261013)
Every page has the MODid logo (`src/assets/logo-modid.webp`), the path lines at the top right, the heading text with its picture,
and the black footer (copyright and only 4 references: Privacy Policy, Disclaimer, About us, Contact us). C5, C6 and C7 show their two pictures
(`src/assets/c5-*.webp` ... from the workbook). C20 uses the whole width and has no sideways scroll above 1100 px.
About us, Disclaimer and Privacy Policy have their texts (src/legalText.js). The contact form saves each message in
`CLICKS_DB.contacts` (nothing is e-mailed); set `VITE_TURNSTILE_SITEKEY` (build) and `TURNSTILE_SECRET` (run) to turn on Cloudflare Turnstile.

### S1 QUERY (sellers of a model, workbook 260917)
`backend/s1_query.py` builds the queries A to L of the workbook for one model, searches the eBay Browse API, checks each title with the
rules (75% of the 9 parameters, Brand, Code OR (Color AND Scale)) and saves the run in `backend/s1_runs/<MPN>.json`; the site shows it at
`/s1/<product id>` (link on the Sellers card). `python s1_query.py demo-sample` makes the EXAMPLE run of the demo model; `python s1_query.py queries --mpn MX50604-151 --from-static` shows the 12 search texts; `python s1_query.py run --mpn MX50604-151 --from-static --update-demo`
is the real run in the eBay Browse API (needs `EBAY_APP_ID` and `EBAY_CERT_ID` of the production keyset; the eBay part is not tested against eBay yet). eBay Menu and Google are not built. The page is for the demo and for Sir: on the live site it is off unless `VITE_SHOW_S1=1` (build) and `S1_PUBLIC=1` (server) are set.

### Model pictures
Sir 261015: each picture is named by its MPN, `MX40604-012_1.jpg`, `_2`, `_3` ... (underscore, not hyphen). Put them in the `images/` folder
(on the server it is mounted at `/app/images`, see `deploy/docker-compose.prod.yml`; add it to the JetBackup paths). The API gives each model
its pictures (`pictures`), `/pics/<file>?w=240` serves a small WebP copy, and the pictures are in the Product JSON-LD, the share picture and
the sitemap. `python backend/make_picture_column.py` writes `pictures_by_mpn.csv` to complete PROD_DB with a picture column;
once PROD_db has it, set `PROD_PICTURE_FIELD`. No pictures yet: the grey placeholders stay.

### SEO (live site only)
The React app is one page, so `backend/seo.py` writes what crawlers and link previews read before JavaScript runs: a title,
description, canonical link and JSON-LD (BreadcrumbList, plus Product with price range) for every card, and plain links inside
`#root` that React replaces on start. Unknown cards return a real `404`. Also served: `/robots.txt` (search engines and the AI crawlers are allowed, as Sir decided) and `/sitemap.xml`
(built from the database, cached 1 hour; sellers pages only for models that are GO; one file holds up to 50,000 URLs).
Set `SITE_URL` (e.g. `https://modid.example.com`) so canonical links and the sitemap use the public address.
The GitHub Pages demo is marked `noindex` (its `#/` links cannot be indexed anyway). After deploying, submit
`<SITE_URL>/sitemap.xml` in Google Search Console.

### Series / Subseries (C6, C7) and the Subseries rule
- Series and Subseries come from `M30` / `M31` (Model Grouping / SUB-Grouping from the Mark's own catalogue) when PROD_db has them
  (today: Alfa Romeo only).
- Ferrari has no `M30` / `M31` yet, so `GROUPING_RULES` in `backend/card_web_queries.py` derives them from the model number
  (212 -> SERIES 200 / 212, 250 -> SERIES 200 / 250). Delete the rule once PROD_db has the values: the data always wins.
- Any other mark keeps the brand's own series (`C6` / `C7`).
- The Subseries card (C7) appears for a MARK with more than 20 models (`SUBSERIES_MIN_MODELS`), as in the Specific workbook.

### SC3 Sellers
A search run can find the same eBay item several times, so SC3 shows one row per listing (item number `SC2`).

## Data (MongoDB Atlas, db `prod_db`)
| Collection | What | Used for |
|---|---|---|
| `products` | PROD_db, one doc per MPN Mark (`B5`) | every card; the URL id of a model is its `B5` |
| `sell_db` | SELL_db, insert-only history of every search run | SC3 sellers, model status (GO / N/A ...), trending prices |

The only place that knows the field codes is `F` in `backend/card_web_queries.py` (scale `N1`, brand `N2`, mark `M1`,
series `C6`, subseries `C7`, model `M8`, version `M9` / `M10` / `M11`, body style `M19`, coach builder `M15`,
year `M23`, color `B10`, MPN `B1`, title = casting name `B8_b`).

SELL_db rules: only `_status = "Approved"` listings from the LATEST search run of each MPN (older runs are history and only
feed the trending prices). `PR3 = ACTIVE` means available ("Get it"); anything else shows its own status.

Never put passwords or connection strings in this repository.
