import { Link } from "react-router-dom";

/* Black footer (Sir 261015, reference picture): the MODid text, the tagline, the copyright and only 4 references. */
const LINKS = [["Privacy Policy", "/privacy"], ["Disclaimer", "/disclaimer"], ["About us", "/about"], ["Contact us", "/contact"]];
export default function Footer() {
  return (
    <footer className="site-foot">
      <div className="ft-top">
        <div><b>MOD<span className="id-red">id</span></b>
          <p>MODid is a digital company<br />who helps collectors and<br />general people chase, find<br />and buy scale model cars<br />from a specific collection.</p></div>
        <em>Chase, Find and Buy your Scale Model Car Collection by MODid Catalog</em>
      </div>
      <p className="ft-copy">© Scalecar143.com and MODid. All rights reserved</p>
      <nav>{LINKS.map(([t, to]) => <Link key={to} to={to}>{t}</Link>)}</nav>
    </footer>
  );
}