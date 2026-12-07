import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useApi, getJson } from "../api";

/* "Enter a model": type the MPN of ANY model to see its S1 QUERY (the queries and their SEARCH links).
   If the search was already run for it, its results and S2 FILTER appear below. */
export default function S1Finder() {
  const list = useApi("/s1");
  const go = useNavigate();
  const [v, setV] = useState("");
  const [msg, setMsg] = useState("");
  const runs = list.data ?? [];
  const submit = async (e) => {
    e.preventDefault();
    const mpn = v.trim().toUpperCase();
    if (!mpn) return;
    try {
      const p = await getJson(`/products/by-mpn/${encodeURIComponent(mpn)}`);
      setMsg(""); go(`/s1/${encodeURIComponent(p.id)}`);
    } catch { setMsg(`The model "${v.trim()}" was not found.`); }
  };
  return (
    <form className="s1find" onSubmit={submit}>
      <label>Enter a model (MPN)
        <input list="s1mpns" value={v} onChange={(e) => { setV(e.target.value); setMsg(""); }} placeholder="MX50604-151" autoComplete="off" />
      </label>
      <datalist id="s1mpns">{runs.map((x) => <option key={x.mpn} value={x.mpn}>{x.label}</option>)}</datalist>
      <button type="submit" className="btn sm">See the queries</button>
      {msg && <p className="note">{msg}</p>}
      {runs.length > 0 && <p className="srcnote">Models with a saved search (results): {runs.map((x, i) => (
        <span key={x.mpn}>{i > 0 && " · "}<Link to={`/s1/${encodeURIComponent(x.pid)}`}>{x.mpn}</Link>{x.example ? " (example)" : ""}</span>))}</p>}
    </form>
  );
}
