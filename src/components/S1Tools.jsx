import { useState } from "react";
import { STATIC, getJson, postJson } from "../api";

/* The two tools of the preliminary website (the server): run the search of a model, and check one eBay listing by its item number.
   The demo is a static page, so there they only explain where they work. */
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export default function S1Tools({ mpn = "" }) {
  const [log, setLog] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [model, setModel] = useState(mpn);
  const [item, setItem] = useState("");
  const [res, setRes] = useState(null);

  if (STATIC) return <p className="srcnote">The searches of all the Ferrari models were run in eBay on 2026-10-29 and saved here, so the cards open without delay. The results of each model are above.</p>;

  const run = async () => {
    setBusy(true); setErr(""); setLog([]);
    try {
      const { job } = await postJson("/s1/run", { mpn: mpn || model });
      for (; ;) {
        await wait(1500);
        const j = await getJson(`/s1/job/${job}`);
        setLog(j.log);
        if (j.status === "done") { window.location.reload(); return; }
        if (j.status === "error") { setErr("The search stopped with an error (see the lines above)."); break; }
      }
    } catch (e) { setErr(`Could not start the search: ${e.message}`); }
    setBusy(false);
  };
  const check = async (e) => {
    e.preventDefault(); setErr(""); setRes(null);
    try { setRes(await getJson("/s1/check", { mpn: mpn || model, item: item.trim() })); } catch (x) { setErr(`Could not check that listing: ${x.message}`); }
  };
  const c = res?.checks;
  return (
    <div className="s1tools">
      {mpn && <p><button type="button" className="btn sm" disabled={busy} onClick={run}>{busy ? "Searching… (about a minute)" : "Run the search now"}</button>
        {" "}<span className="srcnote">It runs the 12 queries in eBay for {mpn} and saves the result.</span></p>}
      {log.length > 0 && <pre className="s1log">{log.join("\n")}</pre>}
      <form className="s1find" onSubmit={check}>
        {!mpn && <label>Model (MPN)<input value={model} onChange={(e) => setModel(e.target.value)} placeholder="MX50604-151" /></label>}
        <label>Check a listing: eBay item number<input value={item} onChange={(e) => setItem(e.target.value)} placeholder="206635949047" inputMode="numeric" /></label>
        <button type="submit" className="btn sm">Check</button>
      </form>
      {err && <p className="note">{err}</p>}
      {res && (
        <div className="s1check">
          <p><b>{res.title}</b><br />Seller: {res.seller} · Price: {res.price} · Stock (eBay): {res.stock ?? "—"} · Ships to: {res.coverage ?? "—"} ·
            MPN / color in the details: {res.mpn_in_details ?? "—"} / {res.color_in_details ?? "—"}</p>
          <p>% match <b>{c.pct}%</b> · Brand: <b>{c.brand ? "yes" : "no"}</b> · Code: <b>{c.code ? "yes" : "no"}</b> · Color: <b>{c.color ? "yes" : "no"}</b> ·
            Scale: <b>{c.scale ? "yes" : "no"}</b> · Logic OK: <b>{c.logic_ok ? "yes" : "no"}</b> · Product OK: <b>{c.product_ok ? "yes" : "no"}</b> · Status: <b>{res.status}</b></p>
          <p>{res.in_saved_search === null ? "There is no saved search for this model." : res.in_saved_search
            ? `Our search found it (query ${res.in_saved_search.query}); valid: ${res.in_saved_search.valid ? "yes" : "no"}.` : "Our searches did NOT return this listing."}</p>
        </div>
      )}
    </div>
  );
}
