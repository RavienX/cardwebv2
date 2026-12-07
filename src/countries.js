// LOCATED IN = the country of the website (not the hosting), complete word (Sir 261105).
// 1) STORE_COUNTRY: the country Sir confirmed for a store (needed for .com stores). 2) the country code of the domain (.it, .pl, .fr ...).
// 3) eBay sellers: the country code that eBay gives (IT, FR ...) written in full. Unknown: "—" (never a guess).
export const STORE_COUNTRY = {
    "carmodel.com": "Italy",
    "modelcarswholesale.com": "Italy",
    "baloccomodel.com": "Italy",
    "mondomodelcars.it": "Italy",
    "hypermodelcar.com": "Italy",
    "modelmarris.com": "Italy",          // from the country table already in s1_query.py (to confirm with Sir)
    "modelemetalowe.eu": "Poland",       // Sir 261105
    "touring-modelcars.com": "Germany",  // from s1_query.py (to confirm with Sir)
    "selectionrs.com": "France",         // from s1_query.py (to confirm with Sir)
    "empik.com": "Poland",
};
const NAMES = {
    AT: "Austria", AU: "Australia", BE: "Belgium", BR: "Brazil", CA: "Canada", CH: "Switzerland", CL: "Chile", CN: "China", CZ: "Czechia",
    DE: "Germany", DK: "Denmark", ES: "Spain", FI: "Finland", FR: "France", GB: "United Kingdom", UK: "United Kingdom", GR: "Greece",
    HK: "Hong Kong", HU: "Hungary", IE: "Ireland", IT: "Italy", JP: "Japan", LU: "Luxembourg", MY: "Malaysia", NL: "Netherlands",
    NO: "Norway", NZ: "New Zealand", PL: "Poland", PT: "Portugal", RO: "Romania", RU: "Russia", SE: "Sweden", SG: "Singapore",
    SK: "Slovakia", TH: "Thailand", TR: "Turkey", TW: "Taiwan", US: "United States", UA: "Ukraine",
};
const TLD = { co: null }; // ".co.jp", ".co.uk": the last label decides (jp, uk)
export const countryName = (code) => NAMES[String(code ?? "").toUpperCase()] ?? null;
export function locatedIn(x) {
    const name = String(x.name ?? "").toLowerCase().replace(/^www\./, "");
    if (STORE_COUNTRY[name]) return STORE_COUNTRY[name];
    if (x.channel && String(x.channel).toLowerCase() !== "ebay" && /\./.test(name)) {   // a web store: its name is its domain
        const tld = name.split(".").at(-1);
        return countryName(tld) ?? "—";
    }
    const c = x.located_in;
    if (!c) return "—";
    return countryName(c) ?? (String(c).length > 3 ? c : "—");  // already a full word, or unknown
}