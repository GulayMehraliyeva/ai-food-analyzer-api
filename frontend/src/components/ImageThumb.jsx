import { useEffect, useState } from "react";
import { fetchMealImage } from "../api.js";

/** Photo of a stored meal. `local` is a preview URL available right after upload. */
export default function ImageThumb({ token, mealId, local, alt }) {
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

  if (url) return <img className="thumb" src={url} alt={alt} />;
  return (
    <div className="thumb placeholder-thumb" aria-label={missing ? "No photo stored" : "Loading photo"}>
      {missing ? "No photo" : "..."}
    </div>
  );
}
