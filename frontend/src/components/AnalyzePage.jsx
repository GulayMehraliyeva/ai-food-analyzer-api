import { useEffect, useRef, useState } from "react";
import { analyzeMeal } from "../api.js";
import { validateImageFile } from "../utils.js";
import ErrorBanner from "./ErrorBanner.jsx";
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
    <section className="analyze">
      <form className="card upload" onSubmit={submit}>
        <h2>Upload a meal photo</h2>
        <p className="muted">JPEG or PNG, up to 5 MB. On a phone you can take the photo directly.</p>

        <div className={`dropzone ${preview ? "has-preview" : ""}`}>
          {preview ? (
            <img src={preview} alt="Selected meal" />
          ) : (
            <span>No photo selected yet</span>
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

      <div className="result">
        {state === "loading" && (
          <div className="card loading" role="status" aria-live="polite">
            <div className="spinner" aria-hidden="true" />
            <h2>Analyzing your meal...</h2>
            <p className="muted">Recognising ingredients and looking up nutrition facts. Elapsed: {elapsed}s.</p>
          </div>
        )}
        {error && <ErrorBanner error={error} onClose={() => setError(null)} />}
        {meal && state === "done" && (
          <MealCard key={meal.id} meal={meal} token={token} localPreview={preview} onChange={setMeal} />
        )}
        {!meal && !error && state !== "loading" && (
          <div className="card placeholder">
            <h2>Your result appears here</h2>
            <p className="muted">Calories, protein, carbs and fat for every ingredient and for the whole meal.</p>
          </div>
        )}
      </div>
    </section>
  );
}
