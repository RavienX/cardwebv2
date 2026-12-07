/* The queries of the workbook "MODid S1 QUERY 260917" (same as QUERIES in backend/s1_query.py): they can be built for ANY model. */
export const KEYS = { mpn: "MPN", scale: "Scale", brand: "Brand", mark: "Mark", model: "Model", version: "Version", body_style: "Body style", year: "Year", color: "Color" }
export const QUERIES = {
  A: ["mpn", "scale"], B: ["mpn", "brand"], C: ["mpn", "scale", "brand"],
  D: ["mpn", "scale", "brand", "mark"], E: ["mpn", "scale", "brand", "mark", "model"],
  F: ["mpn", "scale", "brand", "mark", "model", "version"], G: ["mpn", "scale", "brand", "mark", "model", "version", "body_style"],
  H: ["mpn", "scale", "brand", "mark", "model", "version", "body_style", "year"],
  I: ["mpn", "scale", "brand", "mark", "model", "version", "body_style", "year", "color"],
  J: ["mark", "model", "version"], K: ["mark", "model", "version", "body_style"], L: ["scale", "mark", "model", "version"],
}
export const keyValue = (m, k) => String((k === 'year' ? m.year_label : m[k]) ?? '').trim()
export const queryText = (m, keys) => keys.map((k) => keyValue(m, k)).filter(Boolean).join(' ')
/** The search of the eBay website for a text (same address as backend/s1_query.py). */
export const ebayUrl = (text) => 'https://www.ebay.com/sch/i.html?_nkw=' + encodeURIComponent(text).replace(/%20/g, '+')
