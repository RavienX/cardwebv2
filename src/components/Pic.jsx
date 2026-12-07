/* A model picture, or the grey placeholder while the model has none.
   - Full link (ImageKit, from PROD_db B17.a to B17.d): the size is asked with the ImageKit transformation ?tr=w-<width>.
   - Local picture served by the API (/pics/MX40604-012_1.jpg): the size is asked with ?w=<width>. */
/* Raise PIC_V (2 -> 3 ...) every time you REPLACE pictures in R2 / ImageKit with the same file name: the link changes, so the ImageKit cache
   (it is separate for every ?tr=w-... size) and the browser cache ask for the new file. A link that already has its own v= (bump_pictures.py) keeps it. */
const PIC_V = 2;
const sized = (src, w) => (/^https?:\/\//i.test(src)
  ? `${src}${src.includes("?") ? "&" : "?"}tr=w-${w}${/[?&]v=/.test(src) ? "" : `&v=${PIC_V}`}`
  : `${src}?w=${w}`);

export default function Pic({ src, w = 320, alt = "", className = "ph", ...rest }) {
  return src
    ? <img className={`${className} has`} src={sized(src, w)} alt={alt} loading="lazy" decoding="async" {...rest} />
    : <div className={className} aria-hidden="true" />;
}