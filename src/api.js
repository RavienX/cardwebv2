import { useEffect, useState } from 'react'

const enc = encodeURIComponent

/* Demo mode (npm run build:pages): no backend. The answers of the API are saved in src/data/static.json
   (made by backend/export_static.py) and looked up here instead of fetched. */
export const STATIC = import.meta.env.MODE === 'pages'

/** Same canonical key as key() in backend/export_static.py: path + sorted [name, value] pairs as compact JSON. */
export function canon(url) {
  const u = new URL(url, 'http://x')
  const pairs = [...u.searchParams.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
  return decodeURIComponent(u.pathname) + (pairs.length ? `?${JSON.stringify(pairs)}` : '')
}

export function buildUrl(path, params = {}) {
  const qs = new URLSearchParams(params).toString()
  return `/api${path}${qs ? `?${qs}` : ''}`
}

async function get(url) {
  if (STATIC) {
    const { default: data } = await import('./data/static.json')
    const hit = data[canon(url)]
    if (hit === undefined) throw new Error('404')
    return hit
  }
  const r = await fetch(url)
  if (!r.ok) throw new Error(r.status)
  return r.json()
}

/* In-memory cache + de-duplication: revisiting a card (or going back through the
   breadcrumb) shows its data instantly instead of reloading it. */
const cache = new Map()
const inflight = new Map()

function load(url) {
  if (inflight.has(url)) return inflight.get(url)
  const p = get(url)
    .then((data) => { cache.set(url, data); return data })
    .finally(() => inflight.delete(url))
  inflight.set(url, p)
  return p
}

/** One-off GET (for example the lookup of a model by its MPN). */
export const getJson = (path, params = {}) => load(buildUrl(path, params))

/** POST (the preliminary website: run the search of a model). */
export async function postJson(path, body) {
  const r = await fetch(buildUrl(path), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.detail || r.status)
  return data
}

/** Warm the cache before the click (hover / focus / touch). */
export const prefetch = (url) => { if (!cache.has(url)) load(url).catch(() => { }) }

/** { data, error, loading } for a GET. Cached data shows immediately and is refreshed quietly. */
export function useApi(path, params = {}) {
  const url = buildUrl(path, params)
  const [res, setRes] = useState({ url: null, data: null, error: false })

  useEffect(() => {
    let live = true
    load(url)
      .then((data) => live && setRes({ url, data, error: false }))
      .catch(() => live && setRes({ url, data: null, error: true }))
    return () => { live = false }
  }, [url])

  const fresh = res.url === url // ignore a stale answer while the next one loads
  const data = (fresh && res.data) || cache.get(url) || null
  const error = fresh && res.error && !data
  return { data, error, loading: !data && !error }
}

// Sir 261104: the American digital system everywhere: "," for thousands and "." for decimals (CLP 1,261.52).
const num2 = (n) => n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
export const usd = (n) => (n == null ? '—' : `US$ ${num2(n)}`)
const CUR = { '€': 'EUR', '£': 'GBP', '$': 'USD', 'US$': 'USD', '¥': 'JPY', '円': 'JPY', 'zł': 'PLN', zl: 'PLN', 'руб': 'RUB', '₽': 'RUB' }
/** A price written in any style ("125,80 €", "€1.261,52", "426,00 zł", "204.18 GBP") shown as "125.80 EUR" / "1,261.52 EUR". What cannot be read stays as it is. */
export const money = (s) => {
  const text = String(s ?? '').replace(/\u00a0/g, ' ')
  const cur = text.match(/US\$|€|\$|£|¥|円|CHF|PLN|EUR|USD|GBP|zł|zl|руб|₽|[A-Z]{3}/)
  const m = text.match(/\d[\d.,]*/)
  if (!cur || !m) return s || ''
  let n = m[0].replace(/[.,]+$/, '')
  if (n.includes('.') && n.includes(',')) {
    const dec = n.lastIndexOf('.') > n.lastIndexOf(',') ? '.' : ','
    n = n.replace(dec === '.' ? /,/g : /\./g, '').replace(dec, '.')
  } else if (n.includes(',') || n.includes('.')) {
    const sep = n.includes(',') ? ',' : '.'
    const at = n.lastIndexOf(sep), tail = n.slice(at + 1), head = n.slice(0, at)
    n = n.split(sep).length > 2 || (tail.length === 3 && head !== '' && head !== '0') ? n.split(sep).join('') : `${head}.${tail}`
  }
  const v = parseFloat(n)
  return Number.isFinite(v) ? `${num2(v)} ${CUR[cur[0]] ?? cur[0]}` : s
}

/** One place that knows every URL, so components and Breadcrumb never drift apart. */
export const paths = {
  start: (scale) => (scale ? `/?scale=${enc(scale)}` : '/'),
  marks: (s, b) => `/browse/${enc(s)}/${enc(b)}`,
  series: (s, b, m) => `${paths.marks(s, b)}/${enc(m)}`,
  subseries: (s, b, m, se) => `${paths.series(s, b, m)}/${enc(se)}`,
  models: (s, b, m, se, sub) => `/models/${enc(s)}/${enc(b)}/${enc(m)}/${enc(se)}${sub ? `/${enc(sub)}` : ''}`,
  product: (id) => `/product/${enc(id)}`,
  sellers: (id) => `/product/${enc(id)}/sellers`,
  seller: (id, sid) => `/product/${enc(id)}/seller/${enc(sid)}`, // SC7 · Seller selected
}

/* API urls, built in one place so prefetching hits exactly the cache key the page will use. */
export const marksApi = (s, b) => buildUrl('/marks', { scale: s, brand: b })
export const seriesApi = (s, b, m) => buildUrl('/series', { scale: s, brand: b, mark: m })
export const subseriesApi = (s, b, m, se) => buildUrl('/subseries', { scale: s, brand: b, mark: m, series: se })
export const modelsApi = (s, b, m, se, sub) =>
  buildUrl('/models', { scale: s, brand: b, mark: m, series: se, ...(sub ? { subseries: sub } : {}) })

/** "Get it": the API records which seller was selected (SC7) and redirects straight to the seller. */
export const goUrl = (listingId) => `/api/go/${enc(listingId)}`

/** API urls a product page needs, for prefetching. */
export const productApi = (id) => [
  buildUrl(`/products/${enc(id)}`),
  buildUrl(`/products/${enc(id)}/sellers`),
]

/* The home page is the 1:43 Matrix card (C5, marks); its pictures and Ferrari open C6. Other scales and brands are joined later. */
export const HOME = { scale: "1:43", brand: "Matrix", mark: "Ferrari" };

/* S1 QUERY page: shown in the demo (for Sir) and on the live site only when it is turned on (VITE_SHOW_S1 at build, S1_PUBLIC on the server). */
export const SHOW_S1 = STATIC || Boolean(import.meta.env.VITE_SHOW_S1);
/* No link to it from the cards: it is opened only with its direct address (#/s1/<product id>), unless VITE_SHOW_S1 is set. */
export const S1_LINK = Boolean(import.meta.env.VITE_SHOW_S1);