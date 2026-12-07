import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { useApi, usd, paths, productApi, goUrl } from "../api";
import { productTitle } from "../seo";
import { heading } from "../labels";
import Card from "./Card";
import Pic from "./Pic";
import { SIDE, SpecTable } from "./ModelSpec";
import ShareBar from "./ShareBar";
import PLink from "./PLink";

/* Model card: fact sheet only. The sellers live in their own card (SC3). */
export default function ProductDetail() {
  const [sel, setSel] = useState(0);
  const [bad, setBad] = useState([]);  // pictures that failed to load: no grey box, they are just not shown
  const { id } = useParams();
  useEffect(() => { setSel(0); setBad([]); }, [id]);  // another model: start again from its first picture
  const { data: p, error, loading } = useApi(`/products/${encodeURIComponent(id)}`);
  const pics = (p?.pictures ?? []).slice(0, 3).map((src, i) => ({ src, i })).filter((x) => x.src && !bad.includes(x.i));
  const main = pics.find((x) => x.i === sel) ?? pics[0];
  const dropPic = (i) => setBad((b) => (b.includes(i) ? b : [...b, i]));
  const t = p?.trail;
  const back = t && { to: paths.models(t.scale, t.brand, t.mark, t.series, t.subseries), label: heading(t) };

  return (
    <Card level="Model" trail={t && { ...t, id: p.id }} side={p && SIDE(p)} back={back} title={p?.title ?? ""} seo={p && productTitle(p)} loading={loading} error={error}>
      {p && (
        <>
          <div className="infobar">
            <SpecTable p={p} />
            <div>
              <Pic src={main?.src} w={640} alt={p.title} className="ph big" onError={() => main && dropPic(main.i)} />
              <div className="thumbs">
                {pics.map(({ src, i }) => (
                  <button type="button" key={i} className={i === main?.i ? "on" : ""} onClick={() => setSel(i)} aria-label={`Picture ${i + 1}`}>
                    <Pic src={src} w={320} alt={`${p.title} - picture ${i + 1}`} className="ph" onError={() => dropPic(i)} /></button>
                ))}
              </div>
              <div className="forsale">
                <PLink to={paths.sellers(p.id)} warm={productApi(p.id)}>Find this model for sale easily here</PLink>
                <PLink className="box" to={paths.sellers(p.id)} warm={productApi(p.id)}>Check this out from Seller Stores !</PLink>
                <ShareBar title={p.title} />
                {p.best && <a className="btn get" href={goUrl(p.best.id)} target="_blank" rel="noopener noreferrer sponsored">
                  Get it · {usd(p.best.price_usd)} at {p.best.channel ?? p.best.name}</a>}
              </div>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}