import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { usd, money, goUrl, paths, STATIC } from "../api";
import { locatedIn } from "../countries";

// Only for us (Sir 261105): add ?internal=1 to the address to see the summary line and the source of each seller.
const INTERNAL = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("internal");

// Columns of SC3 in the Specific workbook: SELLER, LOCATED IN, SHIPPING, POINT OF SALE, CONDITION, PRICE (Original), Price (US$), then Get / Stock out / Pre-Order
const COLS = ["Seller", "Located in", "Shipping", "Point of sale", "Condition", "Price (original)", "Price (US$)", ""];
const STATUS = { "STOCK OUT": "Stock out", "PRE-ORDER": "Pre-Order", ENDED: "Ended", "NOT AVAILABLE": "Not available" };
const PILL = { "STOCK OUT": "st-out", "PRE-ORDER": "st-pre", ENDED: "st-ended", "NOT AVAILABLE": "st-na" };
const statusText = (x) => STATUS[String(x.status_label).toUpperCase()] ?? x.status_label ?? "Not available";

// The real address of the seller's page. eBay links come with long tracking parameters (_skw, hash, amdata): keep only /itm/<number>.
// Other stores: drop the Google/tracking parameters (srsltid, utm_*). Anything that is not http(s) is not a link.
const realUrl = (u) => {
  if (!/^https?:\/\//i.test(u || "")) return null;
  try {
    const a = new URL(u);
    if (/(^|\.)ebay\./i.test(a.hostname) && /^\/itm\/\d+/.test(a.pathname)) return a.origin + a.pathname.match(/^\/itm\/\d+/)[0];
    [...a.searchParams.keys()].forEach((k) => { if (/^(srsltid|utm_|gclid|fbclid)/i.test(k)) a.searchParams.delete(k); });
    return a.toString();
  } catch { return null; }
};

// "Shipping" can be a list of 100+ countries: show only the first lines and let the person open the rest.
const SHIP_MAX = 60;
function Ship({ text }) {
  const [open, setOpen] = useState(false);
  const t = String(text ?? "").trim();
  if (!t) return "—";
  if (t.length <= SHIP_MAX) return t;
  return (
    <>
      <span className={open ? "ship-full" : "ship-clamp"}>{t}</span>
      <button type="button" className="ship-more" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? "Show less" : "Show more"}
      </button>
    </>
  );
}

/* SC3 list: ONE list per model with every source (eBay API, and the stores read with TinyFish / Firecrawl / DataForSEO) and every status:
   Get / Pre-order / Ended / Stock out / Not available. A model without any seller shows one "Not available" row, never an empty page.
   SC3 list (SELL_db). Get (a seller with stock) does two things at once, as Sir asked: the seller's page opens in a NEW TAB and this page
   changes into SC7 (Seller selected). Without a direct link the API (/api/go) records the click and redirects to the seller. */
export default function SellersTable({ sellers, productId, final = false }) {
  const go = useNavigate();
  const none = !sellers.length;
  const rows = none ? [{ id: "none", name: "—", status: "unavailable", status_label: "NOT AVAILABLE" }] : sellers;
  const open = sellers.filter((x) => x.status === "available");
  const days = sellers.map((x) => String(x.checked_at ?? "").slice(0, 10)).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d));
  const checked = days.length ? days.sort().at(-1) : null;
  const from = Math.min(...open.map((x) => x.price_usd ?? Infinity));
  const others = {};  // the sellers without stock, counted by status (in the order of the list)
  sellers.filter((x) => x.status !== "available").forEach((x) => { const t = statusText(x); others[t] = (others[t] ?? 0) + 1; });
  return (
    <>
      {INTERNAL && !final && !none && <p className="summary">
        <b>{open.length}</b> available of {sellers.length} sellers
        {Number.isFinite(from) && <> · from <b>{usd(from)}</b></>}
        {Object.entries(others).map(([t, n]) => <span key={t}> · {n} {t.toLowerCase()}</span>)}
      </p>}
      <div className="table">
        <div className="tr th">{COLS.map((c, i) => <span key={i}>{c}</span>)}</div>
        {rows.map((x) => (
          <div className="tr" key={x.id}>
            <span data-l="Seller"><b>{x.name}</b>{INTERNAL && x.source && <small className="via"><br />via {x.source}</small>}</span>
            <span data-l="Located in">{locatedIn(x)}</span>
            <span data-l="Shipping"><Ship text={x.shipping} /></span>
            <span data-l="Point of sale">{x.channel ?? "—"}</span>
            <span data-l="Condition">{x.condition ?? "—"}</span>
            <span data-l="Price (original)">{x.price_label ? money(x.price_label) : "—"}</span>
            <span data-l="Price (US$)">{usd(x.price_usd)}</span>
            <span className="act">
              {x.status === "available"
                ? <a className="btn get" href={realUrl(x.url) ?? goUrl(x.id)} target="_blank" rel="noopener noreferrer sponsored"
                  onClick={final ? undefined : () => {
                    // Sir 261111: the click is saved EVERY time (before: only when the card had no direct link; then the href itself is /api/go and nothing more is needed). /api/go writes it (SC7); the redirect is not followed.
                    if (!STATIC && realUrl(x.url)) fetch(goUrl(x.id), { redirect: "manual", keepalive: true }).catch(() => { });
                    setTimeout(() => go(paths.seller(productId, x.id)), 0);
                  }}>Get</a>
                : realUrl(x.url)
                  ? <a className={`pill ${PILL[String(x.status_label).toUpperCase()] ?? "st-end"}`} href={realUrl(x.url)} target="_blank" rel="noopener noreferrer nofollow"
                    title={`Open the page that was read: ${realUrl(x.url)}`} style={{ textDecoration: "none" }}>{statusText(x)}</a>
                  : <span className={`pill ${PILL[String(x.status_label).toUpperCase()] ?? "st-end"}`}>{statusText(x)}</span>}
            </span>
          </div>
        ))}
      </div>
      <p className="srcnote">
        Prices come from the sellers' own pages (eBay and other stores) and can change.
        {checked && <> Last checked: {checked}.</>}
        {none && <> No seller was found for this model in the latest search (eBay API, DataForSEO, TinyFish, Firecrawl).</>}
      </p>
    </>
  );
}