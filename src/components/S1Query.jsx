import { useParams } from "react-router-dom";
import { useApi, usd, money, paths } from "../api";
import Card from "./Card";
import S1Finder from "./S1Finder";
import S1Tools from "./S1Tools";
import { KEYS, QUERIES, keyValue, queryText, ebayUrl } from "../s1queries";

/* The development of the workbook 260917, for one model: S1 QUERY (the model, the query keys and what the search found)
   and S2 FILTER (the facts that validate each listing, the status of the valid ones and the price register). Without Trending Facts (Sir 261020).
   The run is a saved file: the real search needs the eBay keys and runs on the server. */
const Yn = ({ v }) => <td className={v ? "yes" : "no"}>{v ? "yes" : "no"}</td>;
const CLASS = { ACTIVE: "st-go", GO: "st-go", "PRE-ORDER": "st-pre", ENDED: "st-ended", "STOCK OUT": "st-out", "NOT AVAILABLE": "st-na" };
const Status = ({ s, label }) => <span className={`pill ${CLASS[s] ?? "st-end"}`}>{label ?? (s === "ACTIVE" || s === "GO" ? "GET" : s === "NOT SEEN" ? "NOT IN THIS SEARCH" : s)}</span>;
const ORDER = ["ACTIVE", "PRE-ORDER", "ENDED", "STOCK OUT"];  // the model shows the first status it has (Sir 261020)
const ymd = (d) => String(d).slice(2, 10).replaceAll("-", "");
const months = (d) => { const m = Math.max(0, Math.round((Date.now() - new Date(d)) / (30.44 * 864e5))); return `${m} MONTH${m === 1 ? "" : "S"} AGO`; };

export default function S1Query() {
  const { id } = useParams();
  const product = useApi(`/products/${encodeURIComponent(id)}`);
  const run = useApi(`/s1/${encodeURIComponent(id)}`);
  const p = product.data, r = run.data;
  const keys = Object.keys(KEYS);
  const model = r?.model ?? (p ? Object.fromEntries(keys.map((k) => [k, keyValue(p, k)])) : {});
  // the queries can be built for ANY model; if the search was run, its search text, link and results come from the run
  const rows = Object.entries(QUERIES).map(([letter, ks]) => {
    const rr = r?.runs.find((x) => x.query === letter);
    const text = rr?.text ?? (p ? queryText(p, ks) : "");
    return { query: letter, keys: ks, text, url: rr?.url ?? ebayUrl(text), run: rr?.run ?? false, results: rr?.results ?? 0 };
  });
  const valid = r ? r.candidates.filter((c) => c.checks.product_ok) : [];
  const invalid = r ? r.candidates.filter((c) => !c.checks.product_ok) : [];
  const SHOW_INVALID = 20;  // the best-matching listings that did not pass; the rest are counted, not listed
  // history: every search of the model (an old run without history: only the current valid listings)
  const history = r ? (r.history ?? [{
    searched_at: r.generated_at, listings: valid.map((c) => ({
      item: c.item, seller: c.seller, url: c.url,
      original: `${c.price} ${c.currency}`, usd: c.price_usd, status: c.status ?? "ACTIVE", located_in: c.location
    }))
  }]) : [];
  const latest = history.at(-1)?.listings ?? [];
  const modelStatus = ORDER.find((s) => latest.some((l) => l.status === s)) ?? "NOT AVAILABLE";
  return (
    <Card level="S1 Query" trail={p && { ...p.trail, id: p.id, sellers: "Sellers", seller: "S1 QUERY + S2 FILTER" }}
      back={p && { to: paths.sellers(id), label: "Sellers" }} title={p ? `S1 QUERY + S2 FILTER · ${p.title}` : ""}
      loading={product.loading || run.loading} error={product.error}>
      <div className="s1">
        <S1Finder />
        <S1Tools mpn={p?.mpn} />
        {!r && !run.loading && <p className="note">There is no run for this model yet.</p>}
        {!r && !run.loading && p && <p className="s1note">This model has no saved search yet. The queries below are built from its data; each SEARCH link opens the query in eBay.</p>}
        {r?.example && <p className="s1note"><b>EXAMPLE DATA.</b> The first listing is real (the link SELL_db had for this model). The other listings are examples
          to show how the rules work. The real search needs the eBay keys.</p>}
        {p && (<>
          <h2>S1 · QUERY</h2>
          <h3>Getting models from PROD_db</h3>
          <div className="tw"><table><thead><tr>{keys.map((k) => <th key={k}>{KEYS[k]}</th>)}</tr></thead>
            <tbody><tr>{keys.map((k) => <td key={k}>{model[k] || "—"}</td>)}</tr></tbody></table></div>
          <h3>QUERY keys for search</h3>
          <div className="tw"><table><thead><tr><th>Query</th>{keys.map((k) => <th key={k}>{KEYS[k]}</th>)}<th>Search text</th><th>Search</th><th>Run</th></tr></thead>
            <tbody>{rows.map((x) => (
              <tr key={x.query}><td><b>{x.query}</b></td>{keys.map((k) => <td key={k} className={x.keys.includes(k) ? "yes" : ""}>{x.keys.includes(k) ? "yes" : ""}</td>)}
                <td>{x.text}</td><td><a href={x.url} target="_blank" rel="noopener noreferrer nofollow">SEARCH</a></td>
                <td>{x.run ? `${x.results} result${x.results === 1 ? "" : "s"}` : "not run"}</td></tr>))}</tbody></table></div>
          <p className="srcnote">Sources: {(r?.sources ?? [{ name: "eBay API", used: true }, { name: "DataForSEO" }, { name: "TinyFish" }, { name: "Firecrawl" }])
            .map((x) => `${x.name} (${x.used ? "use" : "not"})`).join(" · ")}. The stores that are not in eBay are read from their own pages (see STORES below).
            All the queries are run: the more valid sellers, the more useful.{r?.exact && " The words were sent in quotes (exact words)."}</p>
        </>)}
        {r && (
          <>
            <h3>RESULTS of each query: the links, to check the same process</h3>
            <p className="exp">Open SEARCH to repeat the query in eBay, and the link of each result to see its page. A result that does not pass the filter is NA (not this model).</p>
            {r.runs.filter((x) => x.run).map((x) => {
              const list = r.candidates.filter((c) => c.query === x.query || c.also?.includes(x.query)).sort((a, b) => (a.ranks?.[x.query] ?? 9999) - (b.ranks?.[x.query] ?? 9999));
              const st = (c) => (c.checks.product_ok ? c.status : "NA");
              const n = (s) => list.filter((c) => st(c) === s).length;
              return (
                <details key={x.query} className="qres">
                  <summary><b>{x.query}</b> · {x.text} · {list.length} results · with stock: <b>{n("ACTIVE")}</b> · other status: <b>{list.filter((c) => st(c) !== "ACTIVE" && st(c) !== "NA").length}</b></summary>
                  <p className="srcnote"><a href={x.url} target="_blank" rel="noopener noreferrer nofollow">SEARCH</a> (the same query in eBay)</p>
                  <div className="tw"><table><thead><tr><th>Result</th><th>Status</th><th>Seller</th><th>Title</th></tr></thead>
                    <tbody>{list.map((c, i) => (
                      <tr key={c.item}><td>{/^https?:/.test(c.url || "") ? <a href={c.url} target="_blank" rel="noopener noreferrer nofollow">link {c.ranks?.[x.query] ?? i + 1}</a> : `link ${i + 1}`}</td>
                        <td>{st(c) === "NA" ? <span className="pill st-end">NA</span> : <Status s={st(c)} label={st(c) === "ACTIVE" ? "WITH STOCK" : undefined} />}</td>
                        <td>{c.seller}</td><td>{c.title}</td></tr>))}</tbody></table></div>
                </details>
              );
            })}

            <h2>S2 · FILTER</h2>
            <p className="exp">One search = one model through the different queries. Each listing is checked with the facts below; the valid ones are the sellers linked to the model (SELL_db).</p>
            <p className="srcnote">Results: <b>{r.stats?.results ?? r.candidates.length}</b> · different listings: <b>{r.candidates.length}</b> · valid: <b>{valid.length}</b>.
              Rules: at least 75% of the parameters found in the title · Brand is a must · the Code OR (Color AND Scale).</p>
            <div className="tw"><table><thead><tr><th>Title</th><th>Seller</th><th>Price</th><th>Query</th><th>Parameters total</th><th>Found</th><th>% match</th>
              <th>Brand?</th><th>Code?</th><th>Color?</th><th>Scale?</th><th>Logic OK?</th><th>Product OK?</th></tr></thead>
              <tbody>{[...valid, ...invalid.slice(0, SHOW_INVALID)].map((c) => (
                <tr key={c.item}><td>{r.example && (c.real ? <b>REAL · </b> : <i>EXAMPLE · </i>)}{/^https?:/.test(c.url || "") ? <a href={c.url} target="_blank" rel="noopener noreferrer nofollow">{c.title}</a> : c.title}</td>
                  <td>{c.seller}{c.checks.via_details && <><br /><small>(passed with the item specifics)</small></>}</td><td>{usd(c.price_usd)}</td>
                  <td title={c.also?.length ? `also found by ${c.also.join(", ")}` : undefined}>{c.query}{c.also?.length ? ` +${c.also.length}` : ""}</td>
                  <td>{c.checks.total}</td><td>{c.checks.found}</td><td className={c.checks.pct_ok ? "yes" : "no"}>{c.checks.pct}%</td>
                  <Yn v={c.checks.brand} /><Yn v={c.checks.code} /><Yn v={c.checks.color} /><Yn v={c.checks.scale} /><Yn v={c.checks.logic_ok} /><Yn v={c.checks.product_ok} /></tr>))}</tbody></table></div>
            {invalid.length > SHOW_INVALID && <p className="srcnote">{invalid.length - SHOW_INVALID} more listings did not pass and are not listed.</p>}

            <h3>The sellers can have different status</h3>
            <p className="exp"><Status s="ACTIVE" /> with stock = GET · <Status s="PRE-ORDER" /> · <Status s="ENDED" /> · <Status s="STOCK OUT" /> · <Status s="NOT AVAILABLE" /></p>
            <p className="exp">C20 shows one status per model, the first it has in this order: Get, Pre-order, Ended, Stock out, Not available.
              Status of this model in C20: <Status s={modelStatus} /></p>

            {r.stores?.rows?.length > 0 && (
              <>
                <h3>STORES read (not eBay)</h3>
                <p className="exp">The pages found by TinyFish and DataForSEO, read one by one (Firecrawl when the store blocks the reading); the eBay listings they found are read by their item number, which also tells the ones that are out of stock or ended. A page that is a store with this model
                  becomes a seller of the Sellers card with its status; the others are shown to see why they are not.{r.stores.date && ` Read: ${r.stores.date}.`}</p>
                <div className="tw"><table><thead><tr><th>Status</th><th>Store</th><th>Price</th><th>Read by</th><th>What decided it</th></tr></thead>
                  <tbody>{r.stores.rows.map((x) => (
                    <tr key={x.url}><td><Status s={x.status} label={x.status === "GO" ? "GET" : undefined} /></td>
                      <td><a href={x.url} target="_blank" rel="noopener noreferrer nofollow">{x.domain}</a>{x.seller ? ` · ${x.seller}` : x.item ? ` · item ${x.item}` : ""}</td><td>{money(x.price) || "—"}</td>
                      <td>{x.via === "ebay" ? "eBay API (item number)" : x.via === "firecrawl" ? "Firecrawl" : x.found_in === "google" ? "DataForSEO + TinyFish" : "TinyFish"}</td><td>{x.evidence || "—"}</td></tr>))}</tbody></table></div>
              </>
            )}

            <h3>PRICE register (one search after another)</h3>
            <div className="tw"><table><thead><tr><th>Time line</th><th>Search date</th><th>For sale status</th><th>Original price</th><th>Price in US$</th>
              <th>Seller</th><th>eBay item number</th><th>Located in</th><th>Ships to</th><th>Returns</th></tr></thead>
              <tbody>{[...history].reverse().map((h) => (h.listings.length ? h.listings : [null]).map((l, i) => (
                <tr key={`${h.searched_at}-${l?.item ?? "none"}`}>
                  {i === 0 && <td rowSpan={Math.max(1, h.listings.length)}>{months(h.searched_at)}</td>}
                  {i === 0 && <td rowSpan={Math.max(1, h.listings.length)}>search {ymd(h.searched_at)}</td>}
                  {l ? <><td><Status s={l.status} /></td><td>{money(l.original)}</td><td>{usd(l.usd)}</td>
                    <td>{/^https?:/.test(l.url || "") ? <a href={l.url} target="_blank" rel="noopener noreferrer nofollow">{l.seller}</a> : l.seller}</td>
                    <td>{l.item}</td><td>{l.located_in ?? "—"}</td><td>{l.coverage ?? "—"}</td><td>{l.returns ?? "—"}</td></>
                    : <td colSpan={8}><Status s="NOT AVAILABLE" /> no valid seller in this search</td>}
                </tr>)))}</tbody></table></div>
          </>
        )}
      </div>
    </Card>
  );
}