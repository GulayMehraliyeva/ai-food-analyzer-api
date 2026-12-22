import { useEffect, useRef, useState } from "react";
import { analyzeMeal } from "../api.js";
import { validateImageFile } from "../utils.js";
import ErrorBanner from "./ErrorBanner.jsx";
import { Fruit } from "./Art.jsx";
import MealCard from "./MealCard.jsx";

const MEAL_TYPES = ["", "breakfast", "lunch", "dinner", "snack"];

export default function AnalyzePage({ token, onAnalyzed }) {
  const [plateDiameter,setPlateDiameter] = useState("");
  const [portionSize,setPortionSize] = useState("");
  const [knownIngredients,setKnownIngredients] = useState("");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mealType, setMealType] = useState("");
  const [title, setTitle] = useState("");
  const [totalWeight, setTotalWeight] = useState("");
  const [state, setState] = useState("idle"); // idle | loading | done
  const [error, setError] = useState(null);
  const [meal, setMeal] = useState(null);
  const [elapsed, setElapsed] = useState(0);
  const resultRef = useRef(null);
  useEffect(() => {
    if (state === "idle" && !error) return;
    const panel = resultRef.current;
    if (panel && (state==="done" || panel.getBoundingClientRect().top < 0 || window.matchMedia?.("(max-width:900px)").matches)) {
      (state==="done" ? panel.parentElement : panel).scrollIntoView({ block: "start" });
    }
  }, [state, error]);
  const cameraRef = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    if (!file) return undefined;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    if (state !== "loading") return undefined;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [state]);

  function choose(event) {
    const picked = event.target.files?.[0] || null;
    event.target.value = "";
    setMeal(null);
    setState("idle");
    const problem = picked ? validateImageFile(picked) : null; // FR-10: rejected with a clear message in the UI
    if (problem) {
      setFile(null);
      setPreview(null);
      setError({ message: problem });
      return;
    }
    setError(null);
    setFile(picked);
  }

  async function submit(event) {
    event.preventDefault();
    if (state === "loading") return;
    const problem = validateImageFile(file);
    if (problem) return setError({ message: problem });
    setError(null);
    setMeal(null);
    setState("loading");
    try {
      const result = await analyzeMeal(token, file, { title: title.trim(), mealType, totalWeight, plateDiameter, portionSize, knownIngredients });
      setMeal(result);
      setState("done");
      onAnalyzed?.();
    } catch (e) {
      setError(e);
      setState("idle");
    }
  }

  function reset() {
    setPlateDiameter(""); setPortionSize(""); setKnownIngredients("");
    setFile(null);
    setPreview(null);
    setMeal(null);
    setError(null);
    setTitle("");
    setTotalWeight("");
    setMealType("");
    setState("idle");
  }

  return (
    <section className={meal?"analyze complete":"analyze"}>
      {meal && <div className="line follow"><span className="muted">Saved to meal history</span><button type="button" className="secondary small" onClick={reset}>+ New analysis</button></div>}
      <form hidden={!!meal} className="card upload" onSubmit={submit}>
        <h2>Upload a meal photo</h2>
        <p className="muted">JPEG or PNG, up to 5 MB. On a phone you can take the photo directly.</p>

        <div className={`dropzone ${preview ? "has-preview" : ""}`}>
          {preview ? (
            <img src={preview} alt="Selected meal" />
          ) : (
            <button type="button" className="pick-first" onClick={() => fileRef.current?.click()}>
              <svg viewBox="0 0 32 32" width="34" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
                <rect x="3" y="4" width="26" height="24" rx="4"/><circle cx="12" cy="12" r="3"/><path d="m4 24 6-5 5 4 7-8 7 7"/>
              </svg>
              Choose a meal photo
            </button>
          )}
        </div>

        <div className="buttons">
          <button type="button" className="secondary" onClick={() => fileRef.current?.click()} disabled={state === "loading"}>
            Choose photo
          </button>
          <button type="button" className="secondary" onClick={() => cameraRef.current?.click()} disabled={state === "loading"}>
            Take photo
          </button>
          <input ref={fileRef} type="file" accept="image/jpeg,image/png" onChange={choose} hidden />
          <input ref={cameraRef} type="file" accept="image/jpeg,image/png" capture="environment" onChange={choose} hidden />
        </div>

        <div className="fields">
          <label>
            Title <small>(optional)</small>
            <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={100} placeholder="e.g. Lunch at work" />
          </label>
          <label>
            Meal type <small>(optional)</small>
            <select value={mealType} onChange={(e) => setMealType(e.target.value)}>
              {MEAL_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t ? t[0].toUpperCase() + t.slice(1) : "Let the app decide"}
                </option>
              ))}
            </select>
          </label>
        </div>

        <label className="weight-field">Measured total edible weight (optional, grams)
          <input type="number" min="1" max="10000" step="any" value={totalWeight} onChange={e => setTotalWeight(e.target.value)} placeholder="e.g. 450" />
        </label>
        <details className="optional-hints"><summary>Optional details for a better estimate</summary><div className="fields">
          <label>Plate diameter (cm)<input type="number" min="5" max="100" step="any" value={plateDiameter} onChange={e=>setPlateDiameter(e.target.value)}/></label>
          <label>Portion size<select value={portionSize} onChange={e=>setPortionSize(e.target.value)}><option value="">Unknown</option><option value="small">Small</option><option value="medium">Medium</option><option value="large">Large</option></select></label>
          <label>Known ingredients or cooking details<input maxLength={250} value={knownIngredients} onChange={e=>setKnownIngredients(e.target.value)} placeholder="e.g. 1 tsp olive oil, grilled chicken"/></label>
        </div></details>
        <p className="muted small">USDA nutrition is used whenever a suitable record is available. Other ingredients use clearly labelled AI estimates when possible.</p>
        <button type="submit" className="primary" disabled={!file || state === "loading"}>
          {state === "loading" ? "Analyzing..." : "Analyze meal"}
        </button>
        {(file || meal) && state !== "loading" && (
          <button type="button" className="link" onClick={reset}>
            Start over
          </button>
        )}
      </form>

      <div ref={resultRef} className="result">
        {state === "loading" && (
          <div className="card loading" role="status">
            <div className="photo-scan" aria-hidden="true">{preview && <img src={preview} alt="" />}<i /></div>
            <h2>Analyzing your meal...</h2>
            <p className="muted" aria-live="off">{elapsed}s elapsed</p>
            <p className="scan-tip">Hidden oils and sauces can affect the estimate. You can adjust the ingredients afterward.</p>
          </div>
        )}
        {error && <ErrorBanner error={error} onClose={() => setError(null)} />}
        {meal && state === "done" && (
          <MealCard key={meal.id} meal={meal} token={token} localPreview={preview} onChange={setMeal} />
        )}
        {!meal && !error && state !== "loading" && (
          <div className="card placeholder">
            <div className="still-preview"><Fruit /></div>
            <h2>{file ? "Ready to analyze" : "What’s on your plate?"}</h2>
            <p className="muted">{file
              ? "Add any ingredients hidden in the photo, then choose Analyze meal."
              : "Choose a photo to estimate calories, protein, carbs and fat. You can correct each portion afterward."}</p>
          </div>
        )}
      </div>
    </section>
  );
}
