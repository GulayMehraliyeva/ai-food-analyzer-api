import { useEffect, useRef, useState } from "react";
import { fetchMealImage } from "../api.js";

/** Photo of a stored meal. `local` is a preview URL available right after upload. */
export default function ImageThumb({ token, mealId, local, alt }) {
  const dialog = useRef(null);
  const [url, setUrl] = useState(local || null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    if (local) {
      setUrl(local);
      return undefined;
    }
    const controller = new AbortController();
    let objectUrl = null;
    fetchMealImage(token, mealId, controller.signal)
      .then((u) => {
        objectUrl = u;
        setUrl(u);
      })
      .catch((e) => e.name !== "AbortError" && setMissing(true));
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, mealId, local]);

  if (url) return <>
    <button type="button" className="photo-open" aria-label={`Enlarge photo of ${alt}`} aria-haspopup="dialog" onClick={()=>dialog.current.showModal()}>
      <img className="thumb" src={url} alt="" />
      <svg viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M8 3H3v5m9-5h5v5M3 12v5h5m4 0h5v-5"/></svg>
    </button>
    <dialog ref={dialog} className="full-photo" aria-label={alt} onClick={e=>{if(e.target===e.currentTarget)dialog.current.close()}}>
      <div><img src={url} alt={alt}/><div className="line"><strong>{alt}</strong><button className="secondary" onClick={()=>dialog.current.close()}>Close</button></div></div>
    </dialog>
  </>;
  return (
    <div className="thumb placeholder-thumb" aria-label={missing ? "No photo stored" : "Loading photo"}>
      {missing ? "No photo" : "..."}
    </div>
  );
}
